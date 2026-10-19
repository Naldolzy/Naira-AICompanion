"""
rvc_provider.py — Pipeline TTS + RVC v2 untuk Naira PC Service.

Pipeline:
  Tahap 1 (Base TTS):
    F5-TTS Indonesia V2 — dimuat IN-PROCESS ke VRAM saat startup (bukan subprocess CLI).
    Inference real-time ~2-4 detik di RTX 5060. Edge-TTS sebagai fallback.
  Tahap 2 (RVC v2):
    Audio base TTS dikonversi oleh model RVC Naira.
    Pitch dasar berasal dari RVC_PITCH_SHIFT, lalu disesuaikan oleh style emosi.

F5-TTS In-Process (Fase 15c):
  Model F5-TTS diload SEKALI ke VRAM saat startup via Python API langsung:
    from f5_tts.infer.utils_infer import load_model, infer_process
  Tidak ada subprocess spawn per kalimat — latency turun dari 130s → 2-4s.
  FFmpeg di-inject ke PATH secara otomatis dari F5_TTS_FFMPEG_PATH (.env).

Graceful Fallback:
  - F5 gagal load (library tidak ada, VRAM kurang) → fallback ke Edge-TTS otomatis.
  - Jika file model .pth belum dimasukkan user → kembalikan audio Base TTS
    tanpa crash. Server tetap berjalan dengan log warning.
  - Jika RVC inference gagal → kembalikan audio Base TTS + log error.

Dependencies (install di PC venv, sama dengan RVC — SATU venv):
  edge-tts>=6.1.9
  f5-tts>=1.1.22          # pip install f5-tts
  numpy
  scipy
  soundfile
  torch (dengan CUDA)
  torchaudio

RVC core (pilih salah satu):
  Opsi A (Rekomendasi): rvc-python
    pip install rvc-python
  Opsi B (Manual): rvc-infer minimal dari repo
    https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI

Bobot pendukung (taruh di folder yang sama dengan model .pth):
  - hubert_base.pt  : https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/hubert_base.pt
  - rmvpe.pt        : https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/rmvpe.pt
".env Variables Baru (Fase 15c):
  F5_TTS_FFMPEG_PATH   : Path folder berisi ffmpeg.exe (misal D:\Coding\tools\ffmpeg\bin)
                         Kosongkan jika ffmpeg sudah ada di PATH sistem.
  F5_TTS_MODEL_TYPE    : 'F5TTS_Base' (default) atau 'E2TTS_Base'
  F5_TTS_INPROCESS     : 'true' (default) = in-process | 'false' = subprocess CLI lama
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

from .base_provider import TTSProvider, ProviderHealth

log = logging.getLogger("naira.tts.rvc")

# ─────────────────────────────────────────────
# Mapping style emosi → pitch shift & index rate
#
# f0_up_key   : Pitch shift dalam semitone (integer, + = naik / lebih imut)
# index_rate  : Seberapa kuat warna suara karakter (0.0–1.0)
#               Lebih tinggi = lebih mirip karakter, tapi bisa kurangi kejelasan
# ─────────────────────────────────────────────
# Prosody Edge-TTS + pitch/index RVC per emosi.
# Rate/pitch di sini sengaja moderat karena RVC juga menggeser F0.
# Ini titik awal untuk A/B test, bukan nilai universal untuk semua model suara.
_STYLE_PARAMS: dict[str, dict] = {
    "neutral":      {"rate": "+0%",  "pitch": "+0Hz",  "volume": "+0%", "f0_up_key": 6, "index_rate": 0.72},
    "playful":      {"rate": "+8%",  "pitch": "+5Hz",  "volume": "+1%", "f0_up_key": 6, "index_rate": 0.74},
    "smug":         {"rate": "+2%",  "pitch": "+3Hz",  "volume": "+0%", "f0_up_key": 6, "index_rate": 0.72},
    "caring":       {"rate": "-8%",  "pitch": "-3Hz",  "volume": "-2%", "f0_up_key": 5, "index_rate": 0.70},
    "pouty":        {"rate": "-8%",  "pitch": "-5Hz",  "volume": "-1%", "f0_up_key": 5, "index_rate": 0.72},
    "excited":      {"rate": "+14%", "pitch": "+8Hz",  "volume": "+2%", "f0_up_key": 7, "index_rate": 0.74},
    "flustered":    {"rate": "+7%",  "pitch": "+6Hz",  "volume": "+1%", "f0_up_key": 7, "index_rate": 0.75},
    # Alias / fallback
    "cute":         {"rate": "+5%",  "pitch": "+4Hz",  "volume": "+1%", "f0_up_key": 6, "index_rate": 0.74},
    "mock_annoyed": {"rate": "-3%",  "pitch": "-2Hz",  "volume": "+0%", "f0_up_key": 6, "index_rate": 0.72},
    "surprised":    {"rate": "+10%", "pitch": "+7Hz",  "volume": "+2%", "f0_up_key": 7, "index_rate": 0.74},
    "laughing":     {"rate": "+8%",  "pitch": "+5Hz",  "volume": "+2%", "f0_up_key": 6, "index_rate": 0.75},
    "gentle":       {"rate": "-8%",  "pitch": "-3Hz",  "volume": "-2%", "f0_up_key": 5, "index_rate": 0.69},
    "sarcastic":    {"rate": "+1%",  "pitch": "+2Hz",  "volume": "+0%", "f0_up_key": 6, "index_rate": 0.72},
}
_DEFAULT_STYLE_PARAMS = _STYLE_PARAMS["neutral"]


class RvcTtsProvider(TTSProvider):
    """
    Pipeline: Edge-TTS (id-ID-GadisNeural) → RVC v2 CUDA (suara Naira imut).

    - Base TTS menggunakan edge-tts untuk pelafalan & intonasi bahasa Indonesia.
    - RVC v2 mengubah timbre vokal ke karakter imut via model .pth pengguna.
    - Jika model .pth tidak ditemukan, fallback ke output Base TTS langsung.

    Konfigurasi via .env (lihat .env.example):
      RVC_MODEL_PATH   : Path ke file model .pth (wajib untuk RVC aktif)
      RVC_INDEX_PATH   : Path ke file .index (opsional, tingkatkan kualitas)
      RVC_PITCH_SHIFT  : Pitch shift default semitone (override oleh style)
      RVC_F0_METHOD    : Metode ekstraksi pitch: rmvpe (default) | pm | harvest | crepe
      BASE_TTS_VOICE   : Suara edge-tts (default: id-ID-GadisNeural)
      BASE_TTS_RATE    : Kecepatan baca edge-tts, misal +0%, -5%, +10%
    """

    ENGINE_NAME = "tts_rvc"

    def __init__(
        self,
        device: str = "auto",
        voice_dir: Path = Path("voices"),
        output_dir: Path = Path("runtime/audio"),
    ):
        self._device_pref = device
        self._voice_dir = Path(voice_dir)
        self._output_dir = Path(output_dir)

        # Baca konfigurasi RVC dari environment
        self._model_path: Optional[Path] = self._resolve_path(
            os.getenv("RVC_MODEL_PATH", ""), voice_dir
        )
        self._index_path: Optional[Path] = self._resolve_path(
            os.getenv("RVC_INDEX_PATH", ""), voice_dir
        )
        self._f0_method: str = os.getenv("RVC_F0_METHOD", "rmvpe")
        self._default_pitch: int = int(os.getenv("RVC_PITCH_SHIFT", "8"))
        self._base_voice: str = os.getenv("BASE_TTS_VOICE", "id-ID-GadisNeural")
        self._base_rate: str = os.getenv("BASE_TTS_RATE", "+0%")

        # ── Konfigurasi Base TTS Engine ────────────────────────────────────
        self._base_engine: str = os.getenv("BASE_TTS_ENGINE", "f5").strip().lower()

        # ── Konfigurasi F5-TTS In-Process (Fase 15c) ──────────────────────
        # Model dimuat sekali ke VRAM saat startup; inference real-time ~2-4s.
        self._f5_inprocess: bool = os.getenv("F5_TTS_INPROCESS", "true").strip().lower() != "false"
        self._f5_checkpoint: str = os.getenv(
            "F5_TTS_CHECKPOINT",
            r"D:\AI\F5-TTS\models\indo-v2\f5_tts_indo_v2.pt",
        )
        self._f5_vocab: str = os.getenv(
            "F5_TTS_VOCAB",
            r"D:\AI\F5-TTS\models\indo-v2\vocab.txt",
        )
        self._f5_ref_audio: str = os.getenv(
            "F5_TTS_REF_AUDIO",
            r"D:\AI\F5-TTS\test-audio\ref_reporter.mp3",
        )
        self._f5_ref_text: str = os.getenv("F5_TTS_REF_TEXT", "").strip()
        self._f5_speed: float = float(os.getenv("F5_TTS_SPEED", "0.7"))
        self._f5_device: str = os.getenv("F5_TTS_DEVICE", "cuda").strip()
        self._f5_model_type: str = os.getenv("F5_TTS_MODEL_TYPE", "F5TTS_Base").strip()
        # Path folder berisi ffmpeg.exe (pydub butuh ini untuk baca ref audio .mp3)
        self._f5_ffmpeg_path: str = os.getenv(
            "F5_TTS_FFMPEG_PATH",
            r"D:\Coding\tools\ffmpeg\bin",
        ).strip()
        # CLI fallback (dipakai hanya jika F5_TTS_INPROCESS=false)
        self._f5_cli: str = os.getenv(
            "F5_TTS_CLI",
            r"D:\AI\F5-TTS\.venv\Scripts\f5-tts_infer-cli.exe",
        )

        # ── F5-TTS Worker Microservice (Fase 15d / Opsi A) ─────────────────
        # Worker berjalan di port 8766 (venv F5-TTS terpisah untuk menghindari konflik omegaconf)
        self._f5_worker_url: str = os.getenv("F5_WORKER_URL", "http://127.0.0.1:8766").rstrip("/")
        # Timeout default 120s: inferensi F5-TTS di GPU RTX 5060 butuh ~3-7s per kalimat pendek,
        # tapi bisa 50-70s jika model baru selesai warm-up atau teks panjang.
        self._f5_worker_timeout: float = float(os.getenv("F5_WORKER_TIMEOUT_SECONDS", "120.0"))
        self._f5_worker_active: bool = False

        # ── State F5 in-process ────────────────────────────────────────────
        self._f5_loaded: bool = False       # True setelah model berhasil dimuat
        self._f5_model = None               # Model F5-TTS (dimuat sekali)
        self._f5_vocoder = None             # Vocoder (dimuat sekali)
        self._f5_load_error: Optional[str] = None

        # ── State internal RVC ─────────────────────────────────────────────
        self._rvc_loaded: bool = False
        self._rvc_infer = None          # Instance RVC infer (lazy load)
        self._load_error: Optional[str] = None
        self._device: str = device

        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._voice_dir.mkdir(parents=True, exist_ok=True)

        log.info(f"[RVC] Provider init — base_engine={self._base_engine} base_voice={self._base_voice} f0={self._f0_method}")
        if self._model_path:
            log.info(f"[RVC] Model path: {self._model_path}")
        else:
            log.warning("[RVC] RVC_MODEL_PATH tidak diset. Hanya Base TTS aktif (fallback mode).")

    # ──────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────

    @staticmethod
    def _resolve_path(raw: str, voice_dir: Path) -> Optional[Path]:
        """Resolve path model: coba absolute dulu, lalu relatif terhadap voice_dir."""
        if not raw or not raw.strip():
            return None
        p = Path(raw.strip())
        if p.is_absolute():
            return p if p.exists() else None
        # Coba relatif ke voice_dir
        candidate = Path(voice_dir) / p
        if candidate.exists():
            return candidate
        # Coba relatif ke CWD
        if p.exists():
            return p
        return None

    def _resolve_device(self) -> str:
        """Resolve device string ke 'cuda' atau 'cpu'."""
        if self._device_pref == "auto":
            try:
                import torch
                return "cuda" if torch.cuda.is_available() else "cpu"
            except ImportError:
                return "cpu"
        return self._device_pref

    # ──────────────────────────────────────────
    # Load model (dipanggil sekali saat startup)
    # ──────────────────────────────────────────

    def load_model(self) -> None:
        """
        Muat model RVC v2 ke GPU, dan (jika BASE_TTS_ENGINE=f5) muat F5-TTS in-process.
        Jika model .pth tidak ada → server tetap jalan dalam Base TTS-only mode.
        """
        self._load_error = None
        self._device = self._resolve_device()

        log.info(f"[RVC] Load model — device={self._device}")

        # ── Inject ffmpeg ke PATH agar pydub bisa baca .mp3 referensi ───────
        self._inject_ffmpeg_path(self._f5_ffmpeg_path)

        # ── Validasi edge-tts tersedia (fallback utama) ──────────────────────
        try:
            import edge_tts  # noqa: F401
            log.info("[RVC] edge-tts: OK")
        except ImportError:
            self._load_error = "edge-tts tidak terinstall. Jalankan: pip install edge-tts"
            log.error(f"[RVC] {self._load_error}")
            return   # Tanpa base TTS, provider tidak bisa berfungsi sama sekali

        # ── Cek F5-TTS Worker Microservice (Port 8766) / In-Process ────────
        if self._base_engine in ("f5", "f5_worker", "f5-worker", "f5-tts", "f5_tts"):
            # Cek apakah F5 Worker Microservice (Opsi A) sedang aktif
            try:
                import urllib.request
                import json
                req = urllib.request.Request(f"{self._f5_worker_url}/health", method="GET")
                with urllib.request.urlopen(req, timeout=1.5) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode())
                        if data.get("model_loaded"):
                            self._f5_worker_active = True
                            self._f5_loaded = True
                            log.info(f"[F5-Worker] Worker AKTIF & SIAP di {self._f5_worker_url}! (Device: {data.get('device')})")
                        else:
                            log.warning(f"[F5-Worker] Worker online tapi model belum siap: {data}")
            except Exception as e:
                log.info(f"[F5-Worker] Worker belum aktif di {self._f5_worker_url} (jalankan start-f5-worker.bat atau start-all-services.bat). Fallback Edge-TTS siap.")

            # Jika worker belum aktif dan F5_TTS_INPROCESS=true diminta di venv ini, coba load in-process
            if not self._f5_worker_active and self._f5_inprocess:
                try:
                    self._load_f5_model()
                except Exception as e:
                    log.info("[F5] In-process tidak aktif di venv ini (%s) → siap pakai F5 Worker atau Edge-TTS fallback.", e)
                    self._f5_load_error = str(e)
            elif not self._f5_worker_active and not self._f5_inprocess:
                log.info("[F5] Mode subprocess CLI diset di .env.")

        # ── Muat RVC (opsional — fallback aman jika gagal) ──────────────────
        if not self._model_path:
            log.warning("[RVC] Tidak ada model .pth → Berjalan dalam Base TTS-only mode.")
            self._rvc_loaded = False
            return

        if not self._model_path.exists():
            log.warning(f"[RVC] File model tidak ditemukan: {self._model_path}")
            log.warning("[RVC] Berjalan dalam Base TTS-only mode hingga file .pth dimasukkan.")
            self._rvc_loaded = False
            return

        try:
            self._load_rvc_engine()
            # ── GPU warmup RVC: fairseq HuBERT + rmvpe cold-start ~83s ──────
            # Jalankan di background thread agar server tetap langsung ready.
            # Warmup selesai sebelum request pertama masuk (~90s setelah startup).
            import threading
            t = threading.Thread(
                target=self._warmup_rvc,
                daemon=True,
                name="rvc-warmup",
            )
            t.start()
        except Exception as e:
            log.error(f"[RVC] Gagal muat engine RVC: {e}")
            log.warning("[RVC] Fallback ke Base TTS-only mode.")
            self._rvc_loaded = False
            self._load_error = str(e)

    def _load_rvc_engine(self) -> None:
        """
        Coba load RVC infer. Mendukung dua cara:
          1. rvc-python (pip install rvc-python) — paling mudah
          2. Modul infer manual dari RVC WebUI repo (jika user clone manual)
        """
        # ── Cara 1: rvc-python package ───────────────────────────────────────
        try:
            from rvc_python.infer import RVCInference  # type: ignore
            infer = RVCInference(device=self._device)
            infer.load_model(
                str(self._model_path),
                version="v2",
                index_path=str(self._index_path) if self._index_path else "",
            )
            self._rvc_infer = infer
            self._rvc_loaded = True
            log.info(f"[RVC] rvc-python loaded — model={self._model_path.name} device={self._device}")
            return
        except ImportError:
            log.info("[RVC] rvc-python tidak ditemukan, coba cara alternatif...")
        except Exception as e:
            log.warning(f"[RVC] rvc-python gagal: {e}")

        # ── Cara 2: rvclib (pip install rvclib) ──────────────────────────────
        try:
            import rvclib  # type: ignore
            self._rvc_infer = rvclib
            self._rvc_model_path = str(self._model_path)
            self._rvc_index_path = str(self._index_path) if self._index_path else ""
            self._rvc_loaded = True
            log.info(f"[RVC] rvclib loaded — model={self._model_path.name}")
            return
        except ImportError:
            pass

        # ── Tidak ada library RVC yang tersedia ──────────────────────────────
        raise ImportError(
            "Tidak ada library RVC yang terinstall.\n"
            "Pilih salah satu:\n"
            "  pip install rvc-python\n"
            "atau:\n"
            "  pip install rvclib"
        )

    def _warmup_rvc(self) -> None:
        """
        Jalankan inferensi RVC dummy sekali setelah model loaded.
        Tujuan: pre-load fairseq HuBERT + rmvpe ke GPU agar request
        pertama user tidak kena cold-start 83 detik.

        Warmup menggunakan silent WAV 1 detik agar tidak ada suara yang keluar.
        Dipanggil di background thread oleh load_model().
        """
        if not self._rvc_loaded:
            return

        log.info("[RVC] Warmup: memuat fairseq HuBERT + rmvpe ke GPU (cold-start)...")
        t0 = time.perf_counter()
        try:
            import numpy as np
            import io

            # Buat silent WAV 16kHz 1 detik (format yang diterima RVC)
            sample_rate = 16000
            silent = np.zeros(sample_rate, dtype=np.int16)

            # Bungkus jadi WAV bytes
            import wave
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)  # 16-bit
                wf.setframerate(sample_rate)
                wf.writeframes(silent.tobytes())
            wav_bytes = buf.getvalue()

            # Jalankan konversi dummy — ini yang memuat HuBERT & rmvpe ke VRAM
            self._run_rvc(wav_bytes, pitch_shift=0, index_rate=0.0)
            elapsed = time.perf_counter() - t0
            log.info(f"[RVC] Warmup selesai dalam {elapsed:.1f}s. Request pertama akan real-time!")
        except Exception as e:
            elapsed = time.perf_counter() - t0
            log.warning(f"[RVC] Warmup gagal dalam {elapsed:.1f}s: {e} — cold-start mungkin terjadi di request pertama")



    def health(self) -> ProviderHealth:
        if self._load_error and not self._rvc_loaded:
            # Ada error load tapi base TTS masih bisa berfungsi → degraded, bukan error total
            if "edge-tts tidak terinstall" in self._load_error:
                status = "error"
                loaded = False
            else:
                status = "degraded"   # Base TTS OK, RVC gagal → masih bisa jalan
                loaded = True
        else:
            status = "ready"
            loaded = True

        return {
            "engine": self.ENGINE_NAME,
            "status": status,
            "model_loaded": loaded,
            "device": self._device,
            "rvc_active": self._rvc_loaded,
            "base_engine": self._base_engine,
            "f5_worker_url": self._f5_worker_url,
            "f5_worker_active": self._f5_worker_active,
            "f5_loaded": self._f5_loaded,
            "f5_error": self._f5_load_error,
            "base_voice": self._base_voice,
            "error": self._load_error if status == "error" else None,
        }

    def list_voices(self) -> list[dict]:
        rvc_label = (
            f"Naira ({self._model_path.stem})"
            if (self._model_path and self._model_path.exists())
            else "Naira (Base TTS only — letakkan file .pth di folder voices/)"
        )
        return [
            {
                "id": "naira",
                "label": rvc_label,
                "description": (
                    f"Pipeline: {self._base_voice} (Base TTS) → RVC v2 CUDA (Naira Voice). "
                    f"RVC aktif: {self._rvc_loaded}. "
                    f"F0 method: {self._f0_method}."
                ),
                "available": True,  # Selalu tersedia (minimal Base TTS)
                "rvc_active": self._rvc_loaded,
            }
        ]

    def synthesize(self, text: str, voice_id: str, style: str) -> bytes:
        """
        Main pipeline: Base TTS (Edge-TTS) → RVC v2 Conversion.
        Return: WAV bytes.
        """
        t0 = time.perf_counter()

        # ── Tahap 1: Base TTS ────────────────────────────────────────────────
        log.info(f"[RVC] Tahap 1 — Base TTS: voice={self._base_voice} style={style}")
        base_wav_bytes = self._run_base_tts(text, style)
        t1 = time.perf_counter()
        log.info(f"[RVC] Base TTS selesai dalam {t1-t0:.2f}s ({len(base_wav_bytes)} bytes)")

        # ── Tahap 2: RVC Voice Conversion ───────────────────────────────────
        if not self._rvc_loaded:
            log.warning("[RVC] RVC tidak aktif → kembalikan output Base TTS langsung.")
            return base_wav_bytes

        style_params = _STYLE_PARAMS.get((style or "neutral").strip().lower(), _DEFAULT_STYLE_PARAMS)

        # RVC_PITCH_SHIFT menjadi pitch dasar yang benar-benar digunakan.
        # Nilai f0_up_key di mapping lama diperlakukan sebagai target absolut;
        # ubah menjadi offset relatif agar .env tetap menjadi sumber utama.
        legacy_neutral_pitch = _DEFAULT_STYLE_PARAMS["f0_up_key"]
        style_pitch_offset = int(style_params["f0_up_key"]) - int(legacy_neutral_pitch)
        pitch_shift = int(self._default_pitch) + style_pitch_offset
        index_rate = float(style_params["index_rate"])

        log.info(
            f"[RVC] Tahap 2 — RVC convert: base_pitch={self._default_pitch}st "
            f"style_offset={style_pitch_offset:+d} pitch={pitch_shift:+d}st "
            f"index_rate={index_rate}"
        )
        try:
            rvc_wav_bytes = self._run_rvc(base_wav_bytes, pitch_shift, index_rate)
            t2 = time.perf_counter()
            log.info(
                f"[RVC] RVC selesai dalam {t2-t1:.2f}s | total {t2-t0:.2f}s "
                f"({len(rvc_wav_bytes)} bytes)"
            )
            return rvc_wav_bytes
        except Exception as e:
            log.error(f"[RVC] RVC gagal, fallback ke Base TTS: {e}")
            return base_wav_bytes

    # ──────────────────────────────────────────
    # Implementasi internal
    # ──────────────────────────────────────────

    @staticmethod
    def _inject_ffmpeg_path(ffmpeg_dir: str) -> None:
        """
        Tambahkan folder ffmpeg.exe ke os.environ PATH agar pydub bisa menemukannya.
        Dipanggil sekali saat startup. Aman dipanggil berulang (idempoten).
        """
        if not ffmpeg_dir or not ffmpeg_dir.strip():
            return
        ffmpeg_dir = ffmpeg_dir.strip()
        # Normalisasi ke format Path tanpa trailing slash
        p = Path(ffmpeg_dir)
        if not p.is_dir():
            log.warning("[F5] F5_TTS_FFMPEG_PATH tidak ditemukan: %s (pydub mungkin gagal baca .mp3)", ffmpeg_dir)
            return
        current_path = os.environ.get("PATH", "")
        if str(p) not in current_path:
            os.environ["PATH"] = str(p) + os.pathsep + current_path
            log.info("[F5] ffmpeg injected ke PATH: %s", p)
        else:
            log.debug("[F5] ffmpeg sudah ada di PATH: %s", p)

    def _load_f5_model(self) -> None:
        """
        Muat model F5-TTS Indonesia Fine-tune sekali ke VRAM.
        Dipanggil oleh load_model() saat startup.
        Setelah berhasil, self._f5_loaded = True dan inference bisa langsung dipanggil.
        """
        checkpoint = Path(self._f5_checkpoint)
        vocab = Path(self._f5_vocab)

        # ── Validasi file model ada ──────────────────────────────────────────
        missing = [str(p) for p in (checkpoint, vocab) if not p.is_file()]
        if missing:
            raise FileNotFoundError(
                f"File F5-TTS tidak ditemukan: {', '.join(missing)}\n"
                "Pastikan F5_TTS_CHECKPOINT dan F5_TTS_VOCAB di .env sudah benar."
            )

        if not self._f5_ref_text:
            raise RuntimeError(
                "F5_TTS_REF_TEXT masih kosong di .env. Isi dengan transkrip persis "
                "dari audio referensi F5_TTS_REF_AUDIO."
            )

        log.info("[F5] Memuat model F5-TTS in-process ke %s...", self._f5_device)
        log.info("[F5] Checkpoint: %s", checkpoint)
        log.info("[F5] Vocab    : %s", vocab)

        # ── Import F5-TTS Python API ─────────────────────────────────────────
        # f5-tts harus terinstall di venv yang SAMA dengan Naira-TTS-Server:
        #   pip install f5-tts>=1.1.22
        try:
            from f5_tts.infer.utils_infer import (  # type: ignore
                load_model as f5_load_model,
                load_vocoder,
                preprocess_ref_audio_text,
            )
        except ImportError as ie:
            raise ImportError(
                "f5-tts tidak terinstall di venv ini. Jalankan:\n"
                "  pip install f5-tts>=1.1.22\n"
                f"Detail: {ie}"
            ) from ie

        import torch  # sudah pasti ada (CUDA)

        device = self._f5_device

        # ── Load model & vocoder ─────────────────────────────────────────────
        model_cls = None
        model_arc = None

        # 1. Coba load config yaml resmi dari package F5-TTS
        try:
            from importlib.resources import files
            from omegaconf import OmegaConf
            from hydra.utils import get_class

            cfg_file = str(files("f5_tts").joinpath(f"configs/{self._f5_model_type}.yaml"))
            if os.path.isfile(cfg_file):
                model_cfg = OmegaConf.load(cfg_file)
                model_cls = get_class(f"f5_tts.model.{model_cfg.model.backbone}")
                model_arc = dict(model_cfg.model.arch)
        except Exception:
            pass

        # 2. Fallback direct class DiT jika yaml gagal
        if model_cls is None or model_arc is None:
            try:
                from f5_tts.model.backbones.dit import DiT
                model_cls = DiT
            except ImportError:
                from f5_tts.model import DiT
                model_cls = DiT
            model_arc = {
                "dim": 1024,
                "depth": 22,
                "heads": 16,
                "ff_mult": 2,
                "text_dim": 512,
                "text_mask_padding": False,
                "conv_layers": 4,
                "pe_attn_head": 1,
                "attn_backend": "torch",
                "attn_mask_enabled": False,
                "checkpoint_activations": False,
            }

        model = f5_load_model(
            model_cls,
            model_arc,
            str(checkpoint),
            mel_spec_type="vocos",
            vocab_file=str(vocab),
            device=device,
        )

        vocoder = load_vocoder(is_local=False, device=device)

        # ── Pre-process audio referensi (dilakukan sekali, cache hasilnya) ───
        ref_audio_path = Path(self._f5_ref_audio)
        if not ref_audio_path.is_file():
            log.warning("[F5] REF AUDIO tidak ditemukan: %s — zero-shot cloning nonaktif, pakai suara default.", ref_audio_path)
            # Bisa tetap berjalan tanpa ref audio pada beberapa versi F5
            self._f5_ref_audio_processed = None
            self._f5_ref_text_processed = self._f5_ref_text
        else:
            ref_audio_processed, ref_text_processed = preprocess_ref_audio_text(
                str(ref_audio_path), self._f5_ref_text
            )
            self._f5_ref_audio_processed = ref_audio_processed
            self._f5_ref_text_processed = ref_text_processed
            log.info("[F5] Ref audio diproses OK: %s", ref_audio_path.name)

        self._f5_model = model
        self._f5_vocoder = vocoder
        self._f5_loaded = True
        log.info("[F5] Model F5-TTS berhasil dimuat in-process! Siap inference real-time.")

    def _run_base_tts(self, text: str, style: str = "neutral") -> bytes:
        """
        Base TTS: F5-TTS Worker Microservice (primary/rekomendasi), F5 in-process, atau Edge-TTS (fallback).
        Diatur via BASE_TTS_ENGINE di .env: 'f5' (default) atau 'edge'.
        Output selalu WAV bytes agar dapat diteruskan ke RVC.
        """
        if self._base_engine in ("f5", "f5_worker", "f5-worker", "f5-tts", "f5_tts"):
            # ── 1. Coba F5-TTS Worker Microservice (Port 8766 - Opsi A) ─────
            try:
                log.info(f"[F5-Worker] Request synthesize ke {self._f5_worker_url} (style={style})...")
                wav_bytes = self._run_f5_worker(text, style)
                self._f5_worker_active = True
                return wav_bytes
            except Exception as w_exc:
                log.warning(f"[F5-Worker] Gagal/offline ({w_exc})")

            # ── 2. Coba F5 in-process jika diaktifkan & terload ───────────────
            if self._f5_loaded and self._f5_inprocess:
                try:
                    return self._run_f5_inprocess(text, style)
                except Exception as exc:
                    log.exception("[F5] Inference in-process gagal; fallback ke Edge-TTS: %s", exc)
            elif not self._f5_inprocess and self._f5_cli:
                # ── 3. Path lama: subprocess CLI (lambat, fallback mode) ────
                try:
                    return self._run_f5_cli_subprocess(text, style)
                except Exception as exc:
                    log.exception("[F5] CLI subprocess gagal; fallback ke Edge-TTS: %s", exc)
            else:
                log.warning("[F5] Model F5 belum ready → otomatis pakai Edge-TTS fallback.")

        # ── Fallback 1: Edge-TTS ─────────────────────────────────────────────
        import asyncio
        edge_err = None
        try:
            return asyncio.run(self._edge_tts_async(text, style))
        except RuntimeError:
            import concurrent.futures
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                    return ex.submit(asyncio.run, self._edge_tts_async(text, style)).result()
            except Exception as e:
                edge_err = e
        except Exception as e:
            edge_err = e

        log.warning(f"[RVC] Edge-TTS gagal ({edge_err}). Mencoba fallback gTTS...")

        # ── Fallback 2: gTTS (Google Translate TTS) ──────────────────────────
        try:
            return self._gtts_fallback(text)
        except Exception as gtts_err:
            log.error(f"[RVC] gTTS juga gagal ({gtts_err}).")
            raise RuntimeError(f"Semua base TTS gagal: Edge-TTS ({edge_err}), gTTS ({gtts_err})")

    def _gtts_fallback(self, text: str) -> bytes:
        """Fallback alternatif menggunakan gTTS jika Edge-TTS 403 atau offline."""
        from gtts import gTTS
        import io
        tts = gTTS(text=text, lang="id")
        mp3_buf = io.BytesIO()
        tts.write_to_fp(mp3_buf)
        return self._mp3_to_wav(mp3_buf.getvalue())

    def _run_f5_worker(self, text: str, style: str = "neutral") -> bytes:
        """
        Kirim teks ke F5-TTS Worker Microservice (Port 8766).
        Worker ini berjalan di venv F5-TTS terpisah dengan model sudah terload di VRAM CUDA.
        Return: WAV bytes.
        """
        import json
        import urllib.request
        import urllib.error

        url = f"{self._f5_worker_url}/synthesize"
        payload = json.dumps({
            "text": text,
            "style": style or "neutral",
            "speed": self._f5_speed,
        }).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        t0 = time.perf_counter()
        with urllib.request.urlopen(req, timeout=self._f5_worker_timeout) as resp:
            if resp.status != 200:
                raise RuntimeError(f"HTTP status {resp.status} dari worker")
            wav_bytes = resp.read()

        dur = time.perf_counter() - t0
        log.info(f"[F5-Worker] Selesai dalam {dur:.2f}s ({len(wav_bytes)} bytes)")

        if not wav_bytes or not wav_bytes.startswith(b"RIFF"):
            raise RuntimeError(f"Response worker bukan file WAV valid (ukuran: {len(wav_bytes)} bytes)")

        return self._ensure_wav_16k(wav_bytes)

    def _run_f5_inprocess(self, text: str, style: str = "neutral") -> bytes:
        """
        F5-TTS inference IN-PROCESS — model sudah ada di VRAM, langsung generate.
        Target latency: ~2-4 detik di RTX 5060.
        """
        import io
        import torch

        if not self._f5_loaded or self._f5_model is None:
            raise RuntimeError("F5 model belum dimuat. Panggil load_model() dulu.")

        normalized_style = (style or "neutral").strip().lower()
        style_speed_offsets: dict[str, float] = {
            "playful": -0.03, "smug": 0.0, "caring": 0.08, "pouty": 0.08,
            "excited": -0.08, "flustered": -0.03, "cute": -0.02,
            "mock_annoyed": 0.02, "surprised": -0.06, "laughing": -0.04,
            "gentle": 0.08, "sarcastic": 0.0, "neutral": 0.0,
        }
        speed = max(0.5, min(2.0, self._f5_speed + style_speed_offsets.get(normalized_style, 0.0)))

        log.info("[F5] In-process inference — style=%s speed=%.2f device=%s", normalized_style, speed, self._f5_device)
        t0 = time.perf_counter()

        try:
            from f5_tts.infer.utils_infer import infer_process  # type: ignore
        except ImportError as ie:
            raise RuntimeError(f"f5_tts.infer.utils_infer tidak ditemukan: {ie}") from ie

        # infer_process() signature (f5-tts>=1.1.x):
        #   ref_audio, ref_text, gen_text, model_obj, vocoder,
        #   cross_fade_duration, speed, show_info, progress
        # Return: (audio_waveform_numpy, sample_rate)
        # infer_process() di f5-tts >= 1.1.22 return (wav, sr, spectrogram)
        # Gunakan indexing agar forward-compatible
        result = infer_process(
            ref_audio=self._f5_ref_audio_processed,
            ref_text=self._f5_ref_text_processed,
            gen_text=text,
            model_obj=self._f5_model,
            vocoder=self._f5_vocoder,
            cross_fade_duration=0.15,
            speed=speed,
            show_info=lambda *a, **kw: None,   # suppress progress prints
            progress=None,
        )
        wav_np, sr = result[0], result[1]

        t1 = time.perf_counter()
        log.info("[F5] In-process selesai dalam %.2fs", t1 - t0)

        # Konversi numpy array → WAV bytes
        import numpy as np
        import torchaudio

        if isinstance(wav_np, torch.Tensor):
            waveform = wav_np if wav_np.dim() == 2 else wav_np.unsqueeze(0)
        else:
            waveform = torch.from_numpy(wav_np)
            if waveform.dim() == 1:
                waveform = waveform.unsqueeze(0)

        buf = io.BytesIO()
        torchaudio.save(buf, waveform.cpu(), sr, format="wav")
        wav_bytes = buf.getvalue()
        return self._ensure_wav_16k(wav_bytes)

    def _run_f5_cli_subprocess(self, text: str, style: str = "neutral") -> bytes:
        """[LEGACY] Jalankan F5-TTS melalui CLI subprocess (lambat, ~130s). Hanya dipakai jika F5_TTS_INPROCESS=false."""
        cli = Path(self._f5_cli)
        checkpoint = Path(self._f5_checkpoint)
        vocab = Path(self._f5_vocab)
        ref_audio = Path(self._f5_ref_audio)

        missing = [
            str(path) for path in (cli, checkpoint, vocab, ref_audio)
            if not path.is_file()
        ]
        if missing:
            raise FileNotFoundError("File F5-TTS tidak ditemukan: " + ", ".join(missing))
        if not self._f5_ref_text:
            raise RuntimeError(
                "F5_TTS_REF_TEXT masih kosong di .env. Isi dengan transkrip persis "
                "dari audio referensi F5_TTS_REF_AUDIO."
            )

        normalized_style = (style or "neutral").strip().lower()
        style_speed_offsets: dict[str, float] = {
            "playful": -0.03, "smug": 0.0, "caring": 0.08, "pouty": 0.08,
            "excited": -0.08, "flustered": -0.03, "cute": -0.02,
            "mock_annoyed": 0.02, "surprised": -0.06, "laughing": -0.04,
            "gentle": 0.08, "sarcastic": 0.0, "neutral": 0.0,
        }
        speed = max(0.5, min(2.0, self._f5_speed + style_speed_offsets.get(normalized_style, 0.0)))

        output_dir = self._output_dir / "f5"
        output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            prefix="naira_f5_", suffix=".wav", dir=str(output_dir), delete=False
        ) as temp:
            output_path = Path(temp.name)
        output_path.unlink(missing_ok=True)

        command = [
            str(cli),
            "--model", self._f5_model_type,
            "--ckpt_file", str(checkpoint),
            "--vocab_file", str(vocab),
            "--ref_audio", str(ref_audio),
            "--ref_text", self._f5_ref_text,
            "--gen_text", text,
            "--output_dir", str(output_dir),
            "--output_file", output_path.name,  # nama lengkap dengan .wav extension
            "--device", self._f5_device,
            "--speed", str(round(speed, 3)),
        ]

        try:
            log.info(
                "[F5-CLI] Inference subprocess — style=%s speed=%.2f device=%s",
                normalized_style, speed, self._f5_device,
            )
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=int(os.getenv("F5_TTS_TIMEOUT_SECONDS", "180")),
                check=False,
                cwd=str(cli.parent),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if completed.returncode != 0:
                detail = (completed.stderr or completed.stdout or "tidak ada detail error")[-4000:]
                raise RuntimeError(f"F5-TTS CLI exit code {completed.returncode}: {detail}")

            candidates = [
                output_path,
                output_path.with_suffix(".wav"),
                output_dir / f"{output_path.stem}.wav",
            ]
            actual_output = next((p for p in candidates if p.is_file() and p.stat().st_size > 100), None)
            if actual_output is None:
                produced = sorted(
                    output_dir.glob(f"{output_path.stem}*"),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                )
                actual_output = next((p for p in produced if p.is_file() and p.stat().st_size > 100), None)
            if actual_output is None:
                detail = (completed.stdout or completed.stderr or "")[-2000:]
                raise RuntimeError(f"F5-TTS CLI selesai tetapi WAV output tidak ditemukan. {detail}")

            audio_bytes = actual_output.read_bytes()
            return self._ensure_wav_16k(audio_bytes)
        finally:
            for candidate in (output_path, output_path.with_suffix(".wav")):
                try:
                    candidate.unlink(missing_ok=True)
                except OSError:
                    pass

    @staticmethod
    def _ensure_wav_16k(wav_bytes: bytes) -> bytes:
        """Normalize WAV ke 16 kHz untuk input RVC; jika gagal, gunakan bytes asli."""
        import io
        try:
            import torchaudio
            waveform, sr = torchaudio.load(io.BytesIO(wav_bytes), format="wav")
            if sr != 16000:
                waveform = torchaudio.transforms.Resample(orig_freq=sr, new_freq=16000)(waveform)
                sr = 16000
            buf = io.BytesIO()
            torchaudio.save(buf, waveform, sr, format="wav")
            return buf.getvalue()
        except Exception as exc:
            log.warning("[TTS] Normalisasi F5 WAV ke 16 kHz gagal; pakai WAV asli: %s", exc)
            return wav_bytes

    async def _edge_tts_async(self, text: str, style: str = "neutral") -> bytes:
        """Edge-TTS → WAV, dengan rate/pitch/volume sesuai style emosi."""
        import edge_tts
        import io

        normalized_style = (style or "neutral").strip().lower()
        prosody = _STYLE_PARAMS.get(normalized_style, _DEFAULT_STYLE_PARAMS)

        # BASE_TTS_RATE tetap menjadi baseline bila dikonfigurasi di .env.
        # Mapping rate emosi dipakai jika baseline default; jika .env memakai nilai
        # khusus, rate khusus itu dipertahankan agar tidak terjadi penumpukan rate.
        rate = prosody["rate"] if self._base_rate in ("+0%", "0%", "") else self._base_rate

        communicate = edge_tts.Communicate(
            text=text,
            voice=self._base_voice,
            rate=rate,
            pitch=prosody["pitch"],
            volume=prosody["volume"],
        )

        # Kumpulkan chunks audio mentah (format MP3 dari edge-tts)
        mp3_buf = io.BytesIO()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                mp3_buf.write(chunk["data"])

        mp3_bytes = mp3_buf.getvalue()
        if not mp3_bytes:
            raise RuntimeError("edge-tts menghasilkan audio kosong. Cek koneksi internet atau nama suara.")

        # Konversi MP3 → WAV (dibutuhkan oleh RVC)
        return self._mp3_to_wav(mp3_bytes)

    def _mp3_to_wav(self, mp3_bytes: bytes) -> bytes:
        """Konversi MP3 bytes → WAV bytes menggunakan torchaudio atau scipy."""
        import io

        # ── Coba torchaudio ──────────────────────────────────────────────────
        try:
            import torch
            import torchaudio

            buf_in = io.BytesIO(mp3_bytes)
            waveform, sr = torchaudio.load(buf_in, format="mp3")

            # Resample ke 16kHz (optimal untuk RMVPE pitch extraction)
            if sr != 16000:
                resampler = torchaudio.transforms.Resample(orig_freq=sr, new_freq=16000)
                waveform = resampler(waveform)
                sr = 16000

            buf_out = io.BytesIO()
            torchaudio.save(buf_out, waveform, sr, format="wav")
            return buf_out.getvalue()

        except Exception as e:
            log.debug(f"[RVC] torchaudio MP3→WAV gagal ({e}), coba soundfile...")

        # ── Fallback: soundfile + scipy ──────────────────────────────────────
        try:
            import soundfile as sf
            import numpy as np
            from scipy.signal import resample_poly

            # soundfile tidak bisa baca MP3 langsung — tulis ke tempfile
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                f.write(mp3_bytes)
                tmp_mp3 = f.name

            try:
                data, sr = sf.read(tmp_mp3, dtype="float32")
            finally:
                Path(tmp_mp3).unlink(missing_ok=True)

            # Resample ke 16kHz jika perlu
            if sr != 16000:
                ratio_num, ratio_den = 16000, sr
                from math import gcd
                g = gcd(ratio_num, ratio_den)
                data = resample_poly(data, ratio_num // g, ratio_den // g)
                sr = 16000

            buf_out = io.BytesIO()
            sf.write(buf_out, data, sr, format="WAV", subtype="PCM_16")
            return buf_out.getvalue()

        except Exception as e:
            raise RuntimeError(f"Gagal konversi MP3 ke WAV: {e}") from e

    def _run_rvc(self, wav_bytes: bytes, pitch_shift: int, index_rate: float) -> bytes:
        """
        Jalankan RVC v2 inference pada WAV bytes input.
        Return: WAV bytes hasil konversi suara.
        """
        import io
        import torch
        from fairseq.data.dictionary import Dictionary

        torch.serialization.add_safe_globals([Dictionary])

        # ── Tulis input ke tempfile (RVC butuh path file) ────────────────────
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f_in:
            f_in.write(wav_bytes)
            tmp_in = f_in.name

        tmp_out = tmp_in.replace(".wav", "_rvc.wav")

        try:
            # rvc-python: parameter inference disetel via set_params(),
            # sedangkan infer_file() hanya menerima input_path dan output_path.
            if hasattr(self._rvc_infer, "infer_file"):
                self._rvc_infer.set_params(
                    f0up_key=int(pitch_shift),
                    f0method=self._f0_method,
                    index_rate=float(index_rate),
                    filter_radius=3,
                    rms_mix_rate=0.25,
                    protect=0.40,
                )
                self._rvc_infer.infer_file(
                    input_path=tmp_in,
                    output_path=tmp_out,
                )

            # Fallback alternatif jika objek memang menyediakan rvclib API.
            elif hasattr(self._rvc_infer, "infer"):
                self._rvc_infer.infer(
                    input_path=tmp_in,
                    output_path=tmp_out,
                    model_path=self._rvc_model_path,
                    index_path=getattr(self, "_rvc_index_path", ""),
                    f0_up_key=pitch_shift,
                    f0_method=self._f0_method,
                    index_rate=index_rate,
                )

            else:
                raise RuntimeError("Interface RVC tidak dikenali. Periksa versi library.")

            # Baca output WAV
            output_path = Path(tmp_out)
            if not output_path.exists():
                raise RuntimeError(f"File output RVC tidak ditemukan: {tmp_out}")

            result_bytes = output_path.read_bytes()
            if len(result_bytes) < 100:
                raise RuntimeError(f"Output RVC terlalu kecil ({len(result_bytes)} bytes) — kemungkinan gagal.")

            return result_bytes

        finally:
            # Bersihkan tempfiles
            Path(tmp_in).unlink(missing_ok=True)
            Path(tmp_out).unlink(missing_ok=True)

    # ──────────────────────────────────────────

    def _output_filename(self) -> Path:
        ts = int(time.time() * 1000)
        return self._output_dir / f"naira_{ts}.wav"
