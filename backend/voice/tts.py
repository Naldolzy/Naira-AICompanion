"""
tts.py -- Text-to-Speech untuk NAIRA AI
Priority engine:
  0. 9Router TTS    (cloud via proxy lokal — ElevenLabs, Fish Audio, NVIDIA NIM, dll.)
  1. Chatterbox TTS  (GPU only — lokal, sangat ekspresif)
  2. F5-TTS          (CPU/GPU — lokal, neural ekspresif, Indonesian fine-tune)
  3. ElevenLabs      (cloud langsung — butuh paid plan)
  4. Edge TTS        (Microsoft Neural, gratis, online, fallback)
  5. gTTS            (Google, fallback)
  6. pyttsx3         (offline last resort)
"""

import asyncio
import math
import os
import time
from pathlib import Path
from typing import Optional

from backend.config import settings

# ============================================================
# Import checks — ordered by preference
# ============================================================

# 1. Chatterbox (Resemble AI — lokal, ekspresif, Indo support)
import importlib.util
CHATTERBOX_AVAILABLE = importlib.util.find_spec("chatterbox") is not None
_ChatterboxTTS = None
ta = None

# 2. F5-TTS (lokal, neural ekspresif, Indonesian fine-tune tersedia)
try:
    import importlib.util as _ilu
    F5TTS_AVAILABLE = _ilu.find_spec("f5_tts") is not None
except Exception:
    F5TTS_AVAILABLE = False

# 3. ElevenLabs (cloud, ekspresi sangat bagus, butuh paid plan)
try:
    import httpx as _httpx          # sudah ada dari backend
    ELEVENLABS_AVAILABLE = bool(settings.ELEVENLABS_API_KEY)
except Exception:
    ELEVENLABS_AVAILABLE = False

# 0. 9Router TTS (cloud proxy lokal — ElevenLabs/Fish Audio/NVIDIA NIM/dll.)
# Aktif jika NINEROUTER_API_KEY ada dan NINEROUTER_TTS_ENABLED=true
try:
    NINEROUTER_TTS_AVAILABLE = (
        bool(settings.NINEROUTER_API_KEY)
        and getattr(settings, 'NINEROUTER_TTS_ENABLED', True)
    )
except Exception:
    NINEROUTER_TTS_AVAILABLE = False

# PC TTS Service via LAN — aktif jika NAIRA_TTS_ENABLED=true dan BASE_URL diisi
try:
    NAIRA_PC_TTS_AVAILABLE = (
        getattr(settings, 'NAIRA_TTS_ENABLED', False)
        and bool(getattr(settings, 'NAIRA_TTS_BASE_URL', ''))
    )
except Exception:
    NAIRA_PC_TTS_AVAILABLE = False

# 3. Edge TTS (Microsoft Neural, gratis, online)
try:
    import edge_tts
    EDGE_TTS_AVAILABLE = True
except ImportError:
    EDGE_TTS_AVAILABLE = False

# 4. gTTS (Google, simple fallback)
try:
    from gtts import gTTS
    GTTS_AVAILABLE = True
except ImportError:
    GTTS_AVAILABLE = False

# 5. pyttsx3 (offline last resort)
try:
    import pyttsx3
    PYTTSX3_AVAILABLE = True
except ImportError:
    PYTTSX3_AVAILABLE = False

# 6. XTTS-v2 / Coqui (kualitas premium, ~2GB)
try:
    from TTS.api import TTS as COQUI_TTS
    XTTS_AVAILABLE = True
except ImportError:
    XTTS_AVAILABLE = False

# ============================================================
# Constants
# ============================================================

EDGE_TTS_VOICE = "id-ID-GadisNeural"

# Emotion → exaggeration level untuk Chatterbox (0.0 flat - 1.0 very expressive)
EMOTION_EXAGGERATION: dict[str, float] = {
    "neutral":   0.30,
    "caring":    0.40,
    "pouty":     0.50,
    "smug":      0.55,
    "playful":   0.70,
    "flustered": 0.65,
    "excited":   0.90,
}

# ElevenLabs model — eleven_flash_v2_5 support multilingual termasuk Indo
ELEVENLABS_MODEL   = "eleven_flash_v2_5"
ELEVENLABS_VOICE   = settings.ELEVENLABS_VOICE_ID

# F5-TTS — model Indonesian fine-tune dari HuggingFace
# Ref: https://huggingface.co/Eempostor/F5-TTS-INDO-FINETUNE
F5TTS_MODEL_REPO  = "Eempostor/F5-TTS-INDO-FINETUNE"
F5TTS_MODEL_NAME  = "f5_tts_ind.pt"   # nama file yang benar di repo
F5TTS_VOICE_REFS_DIR = Path("models/tts/voice_refs")

# Mapping emosi ke file referensi audio (opsional — jika file ada, pakai; jika tidak, skip)
# User bisa rekam suara per emosi dan taruh di folder voice_refs/
F5TTS_VOICE_REF: dict[str, str] = {
    "neutral":   "neutral.wav",
    "playful":   "playful.wav",
    "excited":   "excited.wav",
    "caring":    "caring.wav",
    "pouty":     "pouty.wav",
    "smug":      "smug.wav",
    "flustered": "flustered.wav",
}


# ============================================================
# TTS Class
# ============================================================

class TextToSpeech:
    """
    Wrapper TTS ekspresif untuk NAIRA.
    Otomatis pilih engine terbaik yang tersedia.
    Priority: Chatterbox (GPU) → F5-TTS → ElevenLabs → Edge TTS → gTTS → pyttsx3
    """

    def __init__(self):
        self._engine_name: str       = "none"
        self._chatterbox_model       = None      # Lazy-loaded
        self._chatterbox_ready       = False     # True setelah model loaded
        self._chatterbox_loading     = False     # True saat sedang load/download
        self._elevenlabs_disabled    = False     # Disable otomatis jika 401/402
        self._f5tts_pipe             = None      # F5-TTS pipeline (lazy-loaded)
        self._f5tts_ready            = False     # True setelah model di-download
        self._f5tts_loading          = False     # True saat sedang download
        self._ninerouter_tts_model   = ""        # Diisi saat auto-detect berhasil
        self._ninerouter_tts_disabled = False    # Disable otomatis jika gagal terus
        self._output_dir             = Path(settings.AUDIO_OUTPUT_DIR)
        self._output_dir.mkdir(parents=True, exist_ok=True)
        F5TTS_VOICE_REFS_DIR.mkdir(parents=True, exist_ok=True)

        # PC TTS LAN client — inisialisasi jika dikonfigurasi
        self._pc_tts_client = None
        if NAIRA_PC_TTS_AVAILABLE:
            from backend.voice.naira_pc_tts import NairaPCTTSClient
            self._pc_tts_client = NairaPCTTSClient(settings)
            print(f"[TTS] PC TTS LAN client aktif → {settings.NAIRA_TTS_BASE_URL}")

        self._detect_engine()

        # Preload model di background thread saat startup
        if self._engine_name == "chatterbox":
            self._start_chatterbox_preload()
        elif self._engine_name == "f5tts":
            self._start_f5tts_preload()
        # Note: F5-TTS di CPU tidak di-preload karena hanya jadi fallback,
        # bukan primary engine saat CPU-only.

    # ----------------------------------------------------------
    def _start_chatterbox_preload(self) -> None:
        """Mulai preload Chatterbox model di background thread."""
        import threading

        def _preload():
            global _ChatterboxTTS
            self._chatterbox_loading = True
            print("[TTS-Chatterbox] 🔄 Preloading model di background...")
            try:
                import torch
                try:
                    import perth as _perth
                    if not callable(getattr(_perth, 'PerthImplicitWatermarker', None)):
                        class _NoopWatermarker:
                            def apply_watermark(self, wav, **kwargs): return wav
                        _perth.PerthImplicitWatermarker = _NoopWatermarker
                except Exception:
                    pass
                from chatterbox.tts import ChatterboxTTS
                _ChatterboxTTS = ChatterboxTTS
                device = "cuda" if torch.cuda.is_available() else "cpu"
                self._chatterbox_model = _ChatterboxTTS.from_pretrained(device=device)
                self._chatterbox_ready = True
                print(f"[TTS-Chatterbox] ✅ Model SIAP! (device={device}) — Ekspresi aktif")
            except Exception as e:
                print(f"[TTS-Chatterbox] ❌ Preload gagal: {e}")
                self._chatterbox_ready = False
            finally:
                self._chatterbox_loading = False

        t = threading.Thread(target=_preload, daemon=True, name="chatterbox-preload")
        t.start()

    # ----------------------------------------------------------
    def _start_f5tts_preload(self) -> None:
        """Preload F5-TTS model (download dari HuggingFace jika belum ada) di background."""
        import threading

        def _preload():
            self._f5tts_loading = True
            print("[TTS-F5] Loading F5-TTS model (download HF jika belum ada)...")
            try:
                from f5_tts.api import F5TTS
                import torch
                device = "cuda" if torch.cuda.is_available() else "cpu"

                # Step 1: Load model base dulu (F5TTS_v1_Base)
                print("[TTS-F5] Step 1: Load base model F5TTS_v1_Base...")
                self._f5tts_pipe = F5TTS(
                    model="F5TTS_v1_Base",
                    ckpt_file="",       # Auto-download dari SWivid/F5-TTS
                    vocab_file="",
                    ode_method="euler",
                    use_ema=True,
                    device=device,
                )
                print("[TTS-F5] Base model loaded!")

                # Step 2: Download Indonesian fine-tune checkpoint
                print(f"[TTS-F5] Step 2: Download Indo fine-tune dari {F5TTS_MODEL_REPO}...")
                try:
                    from huggingface_hub import hf_hub_download
                    ckpt_path = hf_hub_download(
                        repo_id=F5TTS_MODEL_REPO,
                        filename=F5TTS_MODEL_NAME,
                        cache_dir=str(Path("models/tts/f5tts_cache").resolve()),
                    )
                    print(f"[TTS-F5] Indo checkpoint downloaded: {Path(ckpt_path).name}")

                    # Step 3: Reload dengan checkpoint Indo fine-tune
                    # .pt format: load manual lewat torch.load
                    import torch
                    import warnings
                    with warnings.catch_warnings():
                        warnings.simplefilter('ignore')
                        self._f5tts_pipe = F5TTS(
                            model="F5TTS_v1_Base",
                            ckpt_file=str(ckpt_path),
                            vocab_file="",
                            use_ema=False,   # .pt Indo fine-tune bukan EMA
                            device=device,
                        )
                    print("[TTS-F5] Indo fine-tune loaded! Bahasa Indonesia aktif.")
                except Exception as ckpt_err:
                    print(f"[TTS-F5] Indo checkpoint gagal ({ckpt_err}) — pakai base model F5-TTS")
                    # Tetap pakai base model yang sudah diload di Step 1

                self._f5tts_ready = True
                print(f"[TTS-F5] SIAP! device={device}")
            except Exception as e:
                print(f"[TTS-F5] Gagal load model: {e}")
                import traceback; traceback.print_exc()
                self._f5tts_ready = False
            finally:
                self._f5tts_loading = False

        t = threading.Thread(target=_preload, daemon=True, name="f5tts-preload")
        t.start()

    # ----------------------------------------------------------
    def _detect_engine(self) -> None:
        """Pilih engine terbaik yang tersedia."""
        # Cek CUDA — Chatterbox/F5-TTS di CPU terlalu lambat untuk realtime chat
        _has_cuda = False
        if CHATTERBOX_AVAILABLE and importlib.util.find_spec("torch"):
            try:
                import torch
                _has_cuda = torch.cuda.is_available()
            except Exception:
                _has_cuda = False

        if XTTS_AVAILABLE:
            self._engine_name = "xtts"
            print("[TTS] Engine: XTTS-v2 (kualitas terbaik, perlu load model)")
        elif CHATTERBOX_AVAILABLE and _has_cuda:
            self._engine_name = "chatterbox"
            print("[TTS] Engine: Chatterbox TTS (GPU lokal, ekspresif)")
        elif F5TTS_AVAILABLE and _has_cuda:
            # F5-TTS hanya jadi primary saat CUDA tersedia — di CPU terlalu lambat (>60s/kalimat)
            self._engine_name = "f5tts"
            print("[TTS] Engine: F5-TTS GPU (neural ekspresif, Indonesian fine-tune)")
        elif NAIRA_PC_TTS_AVAILABLE and self._pc_tts_client and not getattr(self._pc_tts_client, '_disabled', False):
            # PC TTS LAN — GPU PC remote lebih cepat dari CPU laptop
            self._engine_name = "naira_pc_tts"
            print(f"[TTS] Engine: Naira PC TTS LAN → {settings.NAIRA_TTS_BASE_URL}")
        elif NINEROUTER_TTS_AVAILABLE and not self._ninerouter_tts_disabled:
            # 9Router TTS — aktif di urutan setelah GPU engines, sebelum Edge TTS
            # Ini jadi primary di CPU-only mode jika 9Router tersedia
            self._engine_name = "9router_tts"
            model_hint = settings.NINEROUTER_TTS_MODEL or "(auto-detect)"
            print(f"[TTS] Engine: 9Router TTS ({model_hint} — cloud proxy via localhost:20128)")
        elif EDGE_TTS_AVAILABLE:
            self._engine_name = "edge_tts"
            print(f"[TTS] Engine: Edge TTS (Microsoft Neural - {EDGE_TTS_VOICE})")
            if F5TTS_AVAILABLE and not _has_cuda:
                print("[TTS] Info: F5-TTS tersedia tapi CPU-only (terlalu lambat untuk realtime)")
                print("[TTS] Info: F5-TTS akan aktif otomatis di RTX 5060 nanti!")
        elif ELEVENLABS_AVAILABLE and not getattr(self, "_elevenlabs_disabled", False):
            self._engine_name = "elevenlabs"
            print(f"[TTS] Engine: ElevenLabs (cloud, voice={ELEVENLABS_VOICE})")
        elif GTTS_AVAILABLE:
            self._engine_name = "gtts"
            print("[TTS] Engine: gTTS (Google TTS)")
        elif PYTTSX3_AVAILABLE:
            self._engine_name = "pyttsx3"
            print("[TTS] Engine: pyttsx3 (offline)")
        else:
            self._engine_name = "none"
            print("[TTS] WARNING: Tidak ada TTS engine tersedia!")

    # ----------------------------------------------------------
    def _generate_filename(self, ext: str = "mp3") -> str:
        ts = int(time.time() * 1000)
        return str(self._output_dir / f"response_{ts}.{ext}")

    # ----------------------------------------------------------
    async def synthesize(self, text: str, emotion: str = "neutral") -> Optional[str]:
        """
        Konversi teks ke file audio.
        Return: path file audio, atau None jika gagal.
        """
        if not text.strip():
            return None

        engine = self._engine_name
        print(f"[TTS] Synthesize via {engine} | emotion={emotion} | len={len(text)}")

        if engine == "naira_pc_tts":
            result = await self._synthesize_naira_pc_tts(text, emotion)
            if result:
                return result
            # PC mati / timeout — fallback ke 9Router/Edge tanpa cloud TTS tersembunyi
            print("[TTS] PC TTS gagal/offline — fallback ke 9Router/Edge TTS")
            engine = "9router_tts" if (NINEROUTER_TTS_AVAILABLE and not self._ninerouter_tts_disabled) else "edge_tts"

        if engine == "chatterbox":
            # Cek apakah model sudah siap; jika tidak, fallback F5-TTS atau 9Router/Edge
            if not self._chatterbox_ready:
                if self._chatterbox_loading:
                    print("[TTS] Chatterbox masih loading — fallback 9Router/Edge sementara")
                fallback = await self._synthesize_f5tts(text, emotion) if self._f5tts_ready else None
                if fallback:
                    return fallback
                # Coba 9Router sebelum Edge TTS
                if NINEROUTER_TTS_AVAILABLE and not self._ninerouter_tts_disabled:
                    r9 = await self._synthesize_ninerouter_tts(text, emotion)
                    if r9:
                        return r9
                return await self._synthesize_edge_tts(text, emotion)

            result = await self._synthesize_chatterbox(text, emotion)
            if result:
                return result
            print("[TTS] Chatterbox gagal, fallback ke F5-TTS...")
            engine = "f5tts"

        if engine == "f5tts":
            # Jika masih loading (preload di background), fallback ke 9Router/Edge TTS sementara
            if not self._f5tts_ready:
                if self._f5tts_loading:
                    print("[TTS-F5] Model masih download — pakai 9Router/Edge TTS sementara")
                else:
                    print("[TTS-F5] Model belum siap — pakai 9Router/Edge TTS")
                # Coba 9Router sebelum Edge TTS
                if NINEROUTER_TTS_AVAILABLE and not self._ninerouter_tts_disabled:
                    r9 = await self._synthesize_ninerouter_tts(text, emotion)
                    if r9:
                        return r9
                return await self._synthesize_edge_tts(text, emotion)

            result = await self._synthesize_f5tts(text, emotion)
            if result:
                return result
            print("[TTS-F5] Gagal, fallback ke 9Router/ElevenLabs/Edge TTS...")
            engine = "9router_tts" if (NINEROUTER_TTS_AVAILABLE and not self._ninerouter_tts_disabled) else (
                "elevenlabs" if (ELEVENLABS_AVAILABLE and not self._elevenlabs_disabled) else "edge_tts"
            )

        if engine == "9router_tts":
            result = await self._synthesize_ninerouter_tts(text, emotion)
            if result:
                return result
            print("[TTS-9Router] Gagal, fallback ke ElevenLabs/Edge TTS...")
            engine = "elevenlabs" if (ELEVENLABS_AVAILABLE and not self._elevenlabs_disabled) else "edge_tts"

        if engine == "elevenlabs":
            result = await self._synthesize_elevenlabs(text, emotion)
            if result:
                return result
            print("[TTS] ElevenLabs gagal, fallback ke Edge TTS...")
            engine = "edge_tts"

        if engine == "edge_tts":
            result = await self._synthesize_edge_tts(text, emotion)
            if result:
                return result
            print("[TTS] Edge TTS gagal, fallback ke gTTS...")
            engine = "gtts"

        if engine == "gtts":
            return await self._synthesize_gtts(text, self._generate_filename())

        if engine == "pyttsx3":
            return await self._synthesize_pyttsx3(text, self._generate_filename())

        if engine == "xtts":
            return await self._synthesize_xtts(text, self._generate_filename(), emotion)

        return None

    # ----------------------------------------------------------
    # ENGINE: 9Router TTS
    # ----------------------------------------------------------

    async def _auto_detect_ninerouter_tts_model(self) -> str:
        """
        Auto-detect model TTS terbaik yang tersedia di 9Router.
        Urutan preferensi:
          1. Konfigurasi dari .env (NINEROUTER_TTS_MODEL)
          2. xiaomi-mimo  (Xiaomi MiMo — GRATIS, terbukti jalan, WAV output)
          3. fish/...     (Fish Audio — paling ekspresif, VTuber-style)
          4. elevenlabs/  (ElevenLabs — kualitas premium)
          5. nvidia/...   (NVIDIA NIM)
          6. openai/...   (OpenAI via 9Router)
        """
        # Kalau sudah pernah di-detect dan disimpan, langsung pakai
        if self._ninerouter_tts_model:
            return self._ninerouter_tts_model

        # Kalau ada di config, langsung pakai
        if settings.NINEROUTER_TTS_MODEL:
            self._ninerouter_tts_model = settings.NINEROUTER_TTS_MODEL
            return self._ninerouter_tts_model

        # Auto-detect: ambil list model dari 9Router
        try:
            import httpx
            api_key  = settings.NINEROUTER_API_KEY
            base_url = settings.NINEROUTER_BASE_URL.rstrip("/v1").rstrip("/")
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(
                    f"{base_url}/v1/models/tts",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
            if r.status_code == 200:
                models = [m["id"] for m in r.json().get("data", [])]
                print(f"[TTS-9Router] Available models: {models}")

                # Preferensi provider (urutan terbaik untuk NAIRA)
                # xiaomi-mimo duluan karena GRATIS dan terbukti jalan!
                priority_prefixes = ["xiaomi-mimo", "fish", "elevenlabs", "nvidia", "openai", "openrouter"]
                for prefix in priority_prefixes:
                    for m in models:
                        if m.startswith(prefix):
                            self._ninerouter_tts_model = m
                            print(f"[TTS-9Router] Auto-select model: {m}")
                            return m

                # Fallback ke model pertama jika tidak ada yang cocok
                if models:
                    self._ninerouter_tts_model = models[0]
                    print(f"[TTS-9Router] Pakai model pertama: {models[0]}")
                    return models[0]
        except Exception as e:
            print(f"[TTS-9Router] Auto-detect gagal: {e}")

        return ""

    # ----------------------------------------------------------
    # ENGINE: Naira PC TTS (LAN)
    # ----------------------------------------------------------
    async def _synthesize_naira_pc_tts(self, text: str, emotion: str) -> Optional[str]:
        """
        Kirim request TTS ke PC desktop via HTTP LAN.
        PC menjalankan tts-pc-service/ dengan GPU RTX 5060.
        Hanya teks final yang dikirim — bukan prompt, memori, atau API key.
        Return: path file WAV lokal jika berhasil, None jika PC offline/error.
        """
        if not self._pc_tts_client or not self._pc_tts_client.is_configured:
            return None

        from backend.voice.naira_pc_tts import NairaPCTTSClient
        style = NairaPCTTSClient.emotion_to_style(emotion)
        voice_id = settings.NAIRA_TTS_VOICE_ID

        result = await self._pc_tts_client.synthesize(
            text=text,
            style=style,
            voice_id=voice_id,
            output_dir=self._output_dir,
        )
        return result

    async def _synthesize_ninerouter_tts(self, text: str, emotion: str) -> Optional[str]:
        """
        TTS via 9Router /v1/audio/speech (OpenAI-compatible).
        Mendukung: Xiaomi MiMo, ElevenLabs, Fish Audio, NVIDIA NIM, OpenAI (tergantung koneksi di 9Router).
        Fallback graceful ke Edge TTS jika 9Router down atau gagal.
        """
        if self._ninerouter_tts_disabled:
            return None

        try:
            import httpx

            # Pastikan ada API key
            api_key = settings.NINEROUTER_API_KEY
            if not api_key:
                return None

            # Auto-detect model jika belum ditentukan
            model = await self._auto_detect_ninerouter_tts_model()
            if not model:
                print("[TTS-9Router] Tidak ada model TTS yang tersedia")
                return None

            # Sesuaikan speed berdasarkan emosi (parameter OpenAI: 0.25-4.0)
            emotion_speed = {
                "excited":   1.15,
                "playful":   1.10,
                "flustered": 1.12,
                "smug":      0.95,
                "caring":    0.88,
                "pouty":     0.85,
                "neutral":   1.00,
            }
            speed = emotion_speed.get(emotion, 1.0)

            timeout = getattr(settings, 'NINEROUTER_TTS_TIMEOUT', 25.0)

            # Deteksi format output berdasarkan provider
            # xiaomi-mimo selalu return WAV, provider lain return MP3
            is_wav_provider = model.startswith("xiaomi-mimo") or model.startswith("gemini")
            audio_ext    = "wav" if is_wav_provider else "mp3"
            audio_format = "wav" if is_wav_provider else "mp3"
            out          = self._generate_filename(audio_ext)

            # Ambil voice dari config (boleh kosong untuk xiaomi-mimo)
            voice = getattr(settings, 'NINEROUTER_TTS_VOICE', '') or ''

            print(f"[TTS-9Router] Synthesize | model={model} format={audio_format} speed={speed} emotion={emotion}")

            # Susun payload — jangan kirim voice jika kosong (xiaomi-mimo tidak butuh)
            payload: dict = {
                "model": model,
                "input": text,
                "speed": speed,
                "response_format": audio_format,
            }
            if voice:
                payload["voice"] = voice

            async with httpx.AsyncClient(timeout=timeout) as client:
                r = await client.post(
                    f"{settings.NINEROUTER_BASE_URL}/audio/speech",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type":  "application/json",
                    },
                    json=payload,
                )

            if r.status_code == 200:
                Path(out).write_bytes(r.content)
                print(f"[TTS-9Router] OK Audio disimpan: {out} ({len(r.content)} bytes)")
                return out
            else:
                err_text = r.text[:200]
                print(f"[TTS-9Router] GAGAL HTTP {r.status_code}: {err_text}")

                # Jika 401/403: API key salah — disable
                if r.status_code in (401, 403):
                    print("[TTS-9Router] API key tidak valid — disable 9Router TTS")
                    self._ninerouter_tts_disabled = True
                    self._detect_engine()

                # Jika model tidak ditemukan (404/400): reset model agar re-detect
                elif r.status_code in (400, 404):
                    print(f"[TTS-9Router] Model '{model}' tidak ditemukan — reset auto-detect")
                    self._ninerouter_tts_model = ""

                return None

        except httpx.TimeoutException:
            print(f"[TTS-9Router] Timeout ({getattr(settings, 'NINEROUTER_TTS_TIMEOUT', 25)}s) — fallback Edge TTS")
            return None
        except Exception as e:
            print(f"[TTS-9Router] Error: {e}")
            return None

    # ----------------------------------------------------------
    # ENGINE: Chatterbox TTS
    # ----------------------------------------------------------
    async def _synthesize_chatterbox(self, text: str, emotion: str) -> Optional[str]:
        """
        Chatterbox TTS (Resemble AI) — lokal, ekspresif, Bahasa Indonesia.
        exaggeration param mengontrol ekspresi: 0.3 = flat, 0.9 = sangat ekspresif.
        Timeout 25s: jika CPU terlalu lambat → fallback Edge TTS.
        """
        try:
            loop = asyncio.get_event_loop()

            def _generate():
                exaggeration = EMOTION_EXAGGERATION.get(emotion, 0.35)
                model = self._chatterbox_model

                voice_ref_path = Path("models/tts/naira_voice.wav")
                kwargs = {
                    "exaggeration": exaggeration,
                    "cfg_weight":   0.5,
                }
                if voice_ref_path.exists():
                    kwargs["audio_prompt_path"] = str(voice_ref_path)
                    print(f"[TTS-Chatterbox] Pakai voice reference: {voice_ref_path}")

                return model.generate(text, **kwargs), model.sr

            # Timeout 25 detik — jika CPU terlalu lambat fallback Edge TTS
            CHATTERBOX_TIMEOUT = 25
            try:
                wav, sr = await asyncio.wait_for(
                    loop.run_in_executor(None, _generate),
                    timeout=CHATTERBOX_TIMEOUT
                )
            except asyncio.TimeoutError:
                print(f"[TTS-Chatterbox] ⏱ Timeout {CHATTERBOX_TIMEOUT}s (CPU terlalu lambat) → Edge TTS")
                return await self._synthesize_edge_tts(text, emotion)

            # Simpan sebagai WAV
            out_wav = self._generate_filename("wav")
            await loop.run_in_executor(
                None,
                lambda: ta.save(out_wav, wav.cpu(), sr)
            )
            print(f"[TTS-Chatterbox] Audio disimpan: {out_wav} | exaggeration={EMOTION_EXAGGERATION.get(emotion, 0.35)}")
            return out_wav

        except asyncio.TimeoutError:
            pass  # Sudah di-handle di atas
        except Exception as e:
            print(f"[TTS-Chatterbox] Error: {e}")
            import traceback; traceback.print_exc()
        return None

    # ----------------------------------------------------------
    # ENGINE: F5-TTS (Indonesian Fine-tune)
    # ----------------------------------------------------------
    async def _synthesize_f5tts(self, text: str, emotion: str) -> Optional[str]:
        """
        F5-TTS dengan Indonesian fine-tune model.
        Zero-shot voice cloning — pakai reference audio per emosi jika tersedia.
        Fallback ke synthesize tanpa reference jika file tidak ada.
        F5-TTS selalu butuh ref_file — pakai bundled example jika tidak ada voice ref user.
        """
        if not self._f5tts_ready or self._f5tts_pipe is None:
            return None

        try:
            loop = asyncio.get_event_loop()
            out_wav = self._generate_filename("wav")

            # Di CPU: batasi panjang teks supaya synthesis < 30 detik
            # Kalimat NAIRA biasanya pendek, tapi kalau panjang, potong di 2 kalimat pertama
            import torch as _torch
            _is_cpu = not _torch.cuda.is_available()
            synth_text = text
            if _is_cpu:
                # Potong di titik/tanda tanya/seru, maksimal 2 kalimat
                import re
                sentences = re.split(r'(?<=[.!?])\s+', text.strip())
                if len(sentences) > 2:
                    synth_text = ' '.join(sentences[:2])
                    print(f"[TTS-F5] CPU mode: teks dipotong {len(text)} -> {len(synth_text)} char (2 kalimat)")

            # Cek apakah ada voice reference untuk emosi ini
            ref_filename = F5TTS_VOICE_REF.get(emotion, "neutral.wav")
            ref_path = F5TTS_VOICE_REFS_DIR / ref_filename

            # Fallback ke neutral jika file emosi spesifik tidak ada
            if not ref_path.exists():
                ref_path = F5TTS_VOICE_REFS_DIR / "neutral.wav"

            if ref_path.exists():
                ref_audio = str(ref_path)
                ref_text  = ""   # Kosong → F5-TTS auto-transcribe
                print(f"[TTS-F5] Voice ref: {ref_path.name} untuk emosi={emotion}")
            else:
                # Fallback ke bundled example audio dari package f5_tts
                from importlib.resources import files as _pkg_files
                _bundled = _pkg_files("f5_tts").joinpath("infer/examples/basic/basic_ref_en.wav")
                ref_audio = str(_bundled)
                ref_text  = "Some call me nature, others call me mother nature."
                print(f"[TTS-F5] Pakai bundled ref (belum ada voice_refs/) untuk emosi={emotion}")

            def _generate():
                wav, sr, _ = self._f5tts_pipe.infer(
                    ref_file=ref_audio,
                    ref_text=ref_text,
                    gen_text=synth_text,
                    target_rms=0.1,
                    cross_fade_duration=0.15,
                    speed=1.0,
                    show_info=print,
                    progress=None,
                )
                import soundfile as sf
                sf.write(out_wav, wav, sr)
                return out_wav

            # Timeout dinamis berdasarkan panjang teks yang di-synthesize
            # CPU overhead sangat besar (mel spectrogram, flow matching) — min 120s
            import torch
            _has_cuda = torch.cuda.is_available()
            word_count = len(synth_text.split())
            if _has_cuda:
                _timeout = max(15.0, word_count * 1.5)
            else:
                # CPU: overhead besar, min 120 detik
                _timeout = max(120.0, min(240.0, word_count * 6.0))
            print(f"[TTS-F5] Synthesizing {word_count} kata, timeout={_timeout:.0f}s")

            result = await asyncio.wait_for(
                loop.run_in_executor(None, _generate),
                timeout=_timeout
            )
            print(f"[TTS-F5] Audio disimpan: {result}")
            return result

        except asyncio.TimeoutError:
            word_count = len(text.split())
            print(f"[TTS-F5] Timeout! Teks {word_count} kata terlalu panjang untuk CPU saat ini — fallback Edge TTS")
            print("[TTS-F5] Tip: Coba persingkat respons, atau tunggu RTX 5060 untuk speed real-time")
            return None
        except Exception as e:
            print(f"[TTS-F5] Error: {e}")
            import traceback; traceback.print_exc()
            return None

    # ----------------------------------------------------------
    # ENGINE: ElevenLabs
    # ----------------------------------------------------------
    async def _synthesize_elevenlabs(self, text: str, emotion: str) -> Optional[str]:
        """
        ElevenLabs TTS — ekspresif, multilingual, butuh paid API key.
        Pakai model eleven_flash_v2_5 (support Bahasa Indonesia).
        """
        if self._elevenlabs_disabled:
            return None

        try:
            import httpx

            # Sesuaikan stability/style berdasarkan emosi
            emotion_settings = {
                "neutral":   {"stability": 0.55, "style": 0.10, "similarity_boost": 0.75},
                "playful":   {"stability": 0.40, "style": 0.45, "similarity_boost": 0.70},
                "excited":   {"stability": 0.30, "style": 0.70, "similarity_boost": 0.65},
                "caring":    {"stability": 0.65, "style": 0.20, "similarity_boost": 0.80},
                "pouty":     {"stability": 0.50, "style": 0.35, "similarity_boost": 0.75},
                "smug":      {"stability": 0.50, "style": 0.40, "similarity_boost": 0.70},
                "flustered": {"stability": 0.45, "style": 0.50, "similarity_boost": 0.70},
            }
            vs = emotion_settings.get(emotion, emotion_settings["neutral"])
            vs["use_speaker_boost"] = True

            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.post(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE}",
                    headers={
                        "xi-api-key":   settings.ELEVENLABS_API_KEY,
                        "Content-Type": "application/json",
                    },
                    json={
                        "text":          text,
                        "model_id":      ELEVENLABS_MODEL,
                        "voice_settings": vs,
                    },
                )

            if r.status_code == 200:
                out = self._generate_filename("mp3")
                Path(out).write_bytes(r.content)
                print(f"[TTS-ElevenLabs] Audio disimpan: {out}")
                return out
            else:
                err = r.json().get("detail", {}) if "application/json" in r.headers.get("content-type", "") else {}
                msg = err.get('message', r.text[:120]) if isinstance(err, dict) else r.text[:120]
                print(f"[TTS-ElevenLabs] Error {r.status_code}: {msg}")
                if r.status_code in (401, 402, 403):
                    self._elevenlabs_disabled = True
                    self._detect_engine()
                    print("[TTS-ElevenLabs] [!] ElevenLabs API Free tier dibatasi (402). Otomatis switch ke Edge TTS ekspresif!")
                return None

        except Exception as e:
            print(f"[TTS-ElevenLabs] Exception: {e}")
            return None

    # ----------------------------------------------------------
    # ENGINE: Edge TTS
    # ----------------------------------------------------------

    # Prosody settings per emosi — biar NAIRA lebih ekspresif
    _EDGE_PROSODY = {
        "excited":   {"rate": "+28%", "pitch": "+18Hz", "volume": "+8%"},
        "playful":   {"rate": "+14%", "pitch": "+10Hz", "volume": "+5%"},
        "flustered": {"rate": "+20%", "pitch": "+12Hz", "volume": "+3%"},
        "smug":      {"rate": "+5%",  "pitch": "+6Hz",  "volume": "+0%"},
        "caring":    {"rate": "-12%", "pitch": "-6Hz",  "volume": "-3%"},
        "pouty":     {"rate": "-18%", "pitch": "-10Hz", "volume": "-2%"},
        "neutral":   {"rate": "+0%",  "pitch": "+0Hz",  "volume": "+0%"},
    }

    async def _synthesize_edge_tts(self, text: str, emotion: str = "neutral") -> Optional[str]:
        """Microsoft Edge TTS — id-ID-GadisNeural, gratis, online.
        Pakai SSML prosody per emosi supaya lebih ekspresif."""
        try:
            prosody = self._EDGE_PROSODY.get(emotion, self._EDGE_PROSODY["neutral"])
            out = self._generate_filename("mp3")
            communicate = edge_tts.Communicate(
                text,
                EDGE_TTS_VOICE,
                rate=prosody["rate"],
                pitch=prosody["pitch"],
                volume=prosody["volume"],
            )
            # Timeout 8 detik — jika Microsoft server tidak respond, langsung fallback
            await asyncio.wait_for(communicate.save(out), timeout=8.0)
            print(f"[TTS-Edge] Audio disimpan: {out} | rate={prosody['rate']} pitch={prosody['pitch']}")
            return out
        except asyncio.TimeoutError:
            print("[TTS-Edge] Timeout (8s) — fallback ke gTTS")
            return None
        except Exception as e:
            err = str(e)
            # edge-tts native "Connection timeout" / "getaddrinfo failed" → treat as timeout
            if "timeout" in err.lower() or "getaddrinfo" in err.lower() or "connect" in err.lower():
                print(f"[TTS-Edge] Network error (→ fallback ke gTTS): {err[:60]}")
            else:
                print(f"[TTS-Edge] Error: {e}")
            return None

    # ----------------------------------------------------------
    # ENGINE: gTTS
    # ----------------------------------------------------------
    async def _synthesize_gtts(self, text: str, output_path: str) -> Optional[str]:
        """Google TTS — fallback, butuh internet."""
        import time as _time

        def _run():
            tts = gTTS(text=text, lang="id", slow=False)
            tts.save(output_path)

        loop = asyncio.get_event_loop()
        for attempt in range(1, 4):
            try:
                await loop.run_in_executor(None, _run)
                print(f"[TTS-gTTS] Audio disimpan: {output_path}")
                return output_path
            except Exception as e:
                wait = 2 ** (attempt - 1)
                print(f"[TTS-gTTS] Gagal attempt {attempt}: {e}")
                if attempt < 3:
                    await asyncio.sleep(wait)

        # Fallback pyttsx3
        if PYTTSX3_AVAILABLE:
            return await self._synthesize_pyttsx3(text, output_path.replace(".mp3", "_fb.mp3"))
        return None

    # ----------------------------------------------------------
    # ENGINE: pyttsx3
    # ----------------------------------------------------------
    async def _synthesize_pyttsx3(self, text: str, output_path: str) -> Optional[str]:
        """pyttsx3 — offline last resort."""
        try:
            def _run():
                engine = pyttsx3.init()
                engine.setProperty("rate", 155)
                engine.save_to_file(text, output_path)
                engine.runAndWait()

            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, _run)
            print(f"[TTS-pyttsx3] Audio disimpan: {output_path}")
            return output_path
        except Exception as e:
            print(f"[TTS-pyttsx3] Error: {e}")
            return None

    # ----------------------------------------------------------
    # ENGINE: XTTS-v2
    # ----------------------------------------------------------
    async def _synthesize_xtts(self, text: str, output_path: str, emotion: str = "neutral") -> Optional[str]:
        """Coqui XTTS-v2 — premium quality, ~2GB download."""
        try:
            if not hasattr(self, '_xtts_model_obj'):
                self._xtts_model_obj = None
            if self._xtts_model_obj is None:
                print("[TTS-XTTS] Loading model...")
                def _load():
                    self._xtts_model_obj = COQUI_TTS("tts_models/multilingual/multi-dataset/xtts_v2", gpu=False)
                await asyncio.get_event_loop().run_in_executor(None, _load)

            def _run():
                self._xtts_model_obj.tts_to_file(
                    text=text, language="id",
                    speaker_wav=None, file_path=output_path
                )
            await asyncio.get_event_loop().run_in_executor(None, _run)
            print(f"[TTS-XTTS] Audio disimpan: {output_path}")
            return output_path
        except Exception as e:
            print(f"[TTS-XTTS] Error: {e}")
            return None

    # ----------------------------------------------------------
    # Utilities
    # ----------------------------------------------------------
    def get_audio_url(self, file_path: str) -> str:
        """Convert abs path ke URL untuk frontend."""
        filename = Path(file_path).name
        # Support WAV dan MP3
        ext = Path(file_path).suffix.lower()
        return f"/audio/{filename}"

    def get_amplitude_curve(self, audio_path: str, fps: int = 30) -> list[float]:
        """
        Analisis RMS amplitudo audio per frame untuk lip-sync.
        Return list 0.0–1.0 per frame (30fps). Support WAV dan MP3.
        """
        try:
            from pydub import AudioSegment

            audio = AudioSegment.from_file(audio_path)
            audio = audio.set_channels(1)   # Mono
            samples = [abs(s) for s in audio.get_array_of_samples()]

            if not samples or max(samples) == 0:
                return []

            max_val = max(samples)
            norm    = [s / max_val for s in samples]

            frame_size = int(audio.frame_rate / fps)
            n_frames   = max(1, len(norm) // frame_size)
            curve      = []

            for i in range(n_frames):
                chunk = norm[i * frame_size : (i + 1) * frame_size]
                if chunk:
                    rms = math.sqrt(sum(x * x for x in chunk) / len(chunk))
                    curve.append(min(1.0, round(rms * 2.5, 3)))

            print(f"[TTS] Amplitude curve: {len(curve)} frames @ {fps}fps")
            return curve
        except Exception as e:
            print(f"[TTS] Amplitude analysis gagal: {e}")
            return []

    @property
    def is_available(self) -> bool:
        return self._engine_name != "none"

    @property
    def engine_name(self) -> str:
        return self._engine_name

    def __repr__(self) -> str:
        return f"<TTS engine={self._engine_name} available={self.is_available}>"


# ============================================================
# Singleton
# ============================================================
_tts = TextToSpeech()


def get_tts() -> TextToSpeech:
    """Ambil instance TTS global."""
    return _tts
