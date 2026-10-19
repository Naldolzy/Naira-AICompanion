"""
chatterbox_provider.py — Adapter Chatterbox TTS untuk Naira PC Service.

PENTING — Status dukungan bahasa Indonesia:
  Chatterbox Multilingual V3 mendukung 23 bahasa, TETAPI bahasa Indonesia
  TIDAK tercantum dalam daftar resmi yang dipublikasikan di repo GitHub Chatterbox.
  Chatterbox Turbo terutama berorientasi bahasa Inggris.

  Gunakan provider ini HANYA setelah menjalankan benchmark manual dengan
  teks Indonesia dari test_tts.py dan menilai hasilnya sendiri.
  Jangan menganggap dukungan Indonesia berhasil hanya karena file audio dihasilkan.

Referensi resmi:
  https://github.com/resemble-ai/chatterbox
  Cek README di versi yang terinstall untuk API yang benar.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Optional

from .base_provider import TTSProvider, ProviderHealth


# ─────────────────────────────────────────────
# Style → exaggeration mapping
# Hanya berlaku jika engine mendukung parameter ini.
# Chatterbox standard (bukan Turbo/Multilingual) memakai
# parameter `exaggeration` pada ChatterboxTTS.generate().
# ─────────────────────────────────────────────
_STYLE_EXAGGERATION: dict[str, float] = {
    "neutral":      0.30,
    "cute":         0.45,
    "gentle":       0.35,
    "playful":      0.65,
    "mock_annoyed": 0.60,
    "sarcastic":    0.55,
    "surprised":    0.75,
    "excited":      0.85,
    "laughing":     0.80,
}

_STYLE_CFG_WEIGHT: dict[str, float] = {
    "neutral":      0.5,
    "cute":         0.5,
    "gentle":       0.4,
    "playful":      0.5,
    "mock_annoyed": 0.6,
    "sarcastic":    0.6,
    "surprised":    0.5,
    "excited":      0.6,
    "laughing":     0.5,
}


class ChatterboxProvider(TTSProvider):
    """
    Adapter untuk Chatterbox TTS (Resemble AI).

    Di PC dengan RTX 5060 8 GB, ini menjadi engine utama karena CUDA tersedia.
    Di laptop CPU-only, engine ini terlalu lambat dan TIDAK akan diaktifkan.

    Voice reference: taruh file WAV di folder `voices/` (misalnya naira_original.wav).
    Jika tidak ada, Chatterbox akan memakai suara default-nya.
    """

    ENGINE_NAME = "chatterbox"

    def __init__(
        self,
        device: str = "auto",
        voice_dir: Path = Path("voices"),
        output_dir: Path = Path("runtime/audio"),
        timeout_seconds: float = 90.0,
    ):
        self._device = device
        self._voice_dir = Path(voice_dir)
        self._output_dir = Path(output_dir)
        self._timeout = timeout_seconds
        self._model = None
        self._sr: Optional[int] = None
        self._loaded = False
        self._loading = False
        self._load_error: Optional[str] = None
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._voice_dir.mkdir(parents=True, exist_ok=True)

    # ──────────────────────────────────────────
    def load_model(self) -> None:
        """
        Load model Chatterbox secara sinkron.
        Panggil sekali saat startup (dari thread/executor).
        Cek API resmi di versi yang terinstal sebelum mengubah kode ini.
        """
        if self._loaded:
            return
        self._loading = True
        self._load_error = None

        try:
            import torch

            # Resolusi device
            if self._device == "auto":
                resolved = "cuda" if torch.cuda.is_available() else "cpu"
            else:
                resolved = self._device

            if resolved == "cpu":
                print("[Chatterbox] PERINGATAN: CPU-only — synthesis sangat lambat (>60s/kalimat).")
                print("[Chatterbox] Pertimbangkan Edge TTS sebagai fallback di CPU.")

            print(f"[Chatterbox] Loading model (device={resolved})...")

            # === VERIFIKASI API SEBELUM MENGUBAH BARIS INI ===
            # Periksa README di repo resmi: https://github.com/resemble-ai/chatterbox
            # API bisa berbeda antara chatterbox-tts, chatterbox.tts.ChatterboxTTS,
            # chatterbox.mtl_tts.ChatterboxMultilingualTTS, dsb.
            # Kode di bawah menggunakan ChatterboxTTS (varian standar/standard).
            # Jika versi yang diinstal berbeda, sesuaikan import dan from_pretrained().

            try:
                # Workaround untuk perth watermark jika diperlukan
                import perth as _perth
                if not callable(getattr(_perth, "PerthImplicitWatermarker", None)):
                    class _Noop:
                        def apply_watermark(self, wav, **kwargs): return wav
                    _perth.PerthImplicitWatermarker = _Noop
            except Exception:
                pass

            from chatterbox.tts import ChatterboxTTS  # standard variant
            self._model = ChatterboxTTS.from_pretrained(device=resolved)
            self._sr = getattr(self._model, "sr", 22050)
            self._loaded = True
            self._device = resolved
            print(f"[Chatterbox] Model SIAP (device={resolved}, sr={self._sr})")

        except ImportError as e:
            self._load_error = f"chatterbox-tts tidak terinstal: {e}"
            print(f"[Chatterbox] ERROR: {self._load_error}")
            print("[Chatterbox] Instal dengan: pip install chatterbox-tts")
        except Exception as e:
            self._load_error = str(e)
            print(f"[Chatterbox] Gagal load model: {e}")
        finally:
            self._loading = False

    # ──────────────────────────────────────────
    def health(self) -> ProviderHealth:
        if self._loading:
            status = "loading"
        elif self._loaded:
            status = "ready"
        elif self._load_error:
            status = "error"
        else:
            status = "not_loaded"

        return {
            "engine": self.ENGINE_NAME,
            "status": status,
            "model_loaded": self._loaded,
            "device": self._device,
            "error": self._load_error,
        }

    # ──────────────────────────────────────────
    def list_voices(self) -> list[dict]:
        """
        Daftar voice presets yang didukung.
        Hanya advertise voice yang benar-benar tersedia.
        """
        voices = [
            {
                "id": "naira_original",
                "label": "Original Naira",
                "description": (
                    "Suara Naira menggunakan Chatterbox standard. "
                    "Jika file voices/naira_original.wav ada, akan dipakai sebagai reference. "
                    "CATATAN: Dukungan Bahasa Indonesia belum diverifikasi resmi — "
                    "lakukan benchmark sebelum produksi."
                ),
                "available": self._loaded,
            }
        ]
        return voices

    # ──────────────────────────────────────────
    def synthesize(self, text: str, voice_id: str, style: str) -> bytes:
        """
        Generate audio WAV sebagai bytes.
        Raise RuntimeError jika model belum siap atau gagal.

        CATATAN tentang style:
          Chatterbox standard mendukung `exaggeration` dan `cfg_weight`.
          Tag [laugh], [whisper], dsb. hanya didukung di varian Turbo — JANGAN
          diasumsikan bekerja di sini tanpa mengecek versi yang terinstal.
        """
        if not self._loaded or self._model is None:
            raise RuntimeError(
                f"engine_not_ready: Chatterbox belum siap "
                f"(loaded={self._loaded}, error={self._load_error})"
            )

        import io
        import torch

        # Tentukan voice reference
        voice_ref_path = self._voice_dir / f"{voice_id}.wav"
        if not voice_ref_path.exists():
            voice_ref_path = self._voice_dir / "naira_original.wav"

        exaggeration = _STYLE_EXAGGERATION.get(style, 0.35)
        cfg_weight = _STYLE_CFG_WEIGHT.get(style, 0.5)

        kwargs: dict = {
            "exaggeration": exaggeration,
            "cfg_weight": cfg_weight,
        }
        if voice_ref_path.exists():
            kwargs["audio_prompt_path"] = str(voice_ref_path)
            print(f"[Chatterbox] Voice ref: {voice_ref_path.name} | style={style} exag={exaggeration}")
        else:
            print(f"[Chatterbox] Tidak ada voice ref — default voice | style={style} exag={exaggeration}")

        # Generate audio
        # API: model.generate(text, **kwargs) → (wav_tensor, sr) atau hanya wav_tensor
        # Cek README versi terinstal jika return value berubah
        result = self._model.generate(text, **kwargs)
        if isinstance(result, tuple):
            wav, sr = result
        else:
            wav = result
            sr = self._sr or 22050

        # Konversi ke WAV bytes menggunakan torchaudio
        try:
            import torchaudio
            buf = io.BytesIO()
            if wav.dim() == 1:
                wav = wav.unsqueeze(0)  # [samples] → [1, samples]
            wav_cpu = wav.cpu()
            torchaudio.save(buf, wav_cpu, sr, format="wav")
            return buf.getvalue()
        except Exception as e:
            raise RuntimeError(f"generation_failed: Gagal konversi audio ke WAV bytes: {e}") from e

    # ──────────────────────────────────────────
    def _output_filename(self) -> Path:
        ts = int(time.time() * 1000)
        return self._output_dir / f"naira_{ts}.wav"
