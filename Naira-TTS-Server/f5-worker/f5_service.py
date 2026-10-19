"""
f5_service.py — F5-TTS Indonesian Fine-Tune Microservice (Port 8766)
NAIRA AI Companion Project (Fase 15d / Opsi A)

Dirancang untuk berjalan di lingkungan F5-TTS terpisah (misal: D:\\AI\\F5-TTS\\.venv)
untuk menghindari konflik dependency `omegaconf` antara RVC (fairseq 0.12.2 / omegaconf 2.0.6)
dan F5-TTS (omegaconf >= 2.3.0).

Fitur:
  - Model F5-TTS & Vocoder dimuat SEKALI ke VRAM RTX 5060 saat startup.
  - Injeksi otomatis path ffmpeg (D:\\Coding\\tools\\ffmpeg\\bin) agar pydub tidak error.
  - Zero-shot reference audio diproses sekali dan dicache di memori.
  - Endpoint REST super cepat:
      GET  /health      -> status, model, device, VRAM
      POST /synthesize  -> input JSON {"text", "style", "speed"} -> WAV audio bytes (~1.5s)
      POST /v1/audio/speech -> OpenAI-compatible TTS format
"""

from __future__ import annotations

import argparse
import io
import logging
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

# Setup Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [F5-Worker] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("f5-worker")

# ─────────────────────────────────────────────────────────────
# 1. Injeksi FFmpeg ke PATH Sebelum Import Apapun
# ─────────────────────────────────────────────────────────────
def inject_ffmpeg(ffmpeg_dir: Optional[str] = None) -> None:
    candidate_paths = [
        ffmpeg_dir,
        os.getenv("FFMPEG_PATH"),
        os.getenv("F5_TTS_FFMPEG_PATH"),
        r"D:\Coding\tools\ffmpeg\bin",
        r"C:\ffmpeg\bin",
        r"D:\ffmpeg\bin",
        r"C:\Program Files\ffmpeg\bin",
        r"C:\laragon\bin\ffmpeg",
    ]
    for p in candidate_paths:
        if p and os.path.isdir(p.strip()):
            p_clean = os.path.abspath(p.strip())
            curr = os.environ.get("PATH", "")
            if p_clean not in curr:
                os.environ["PATH"] = p_clean + os.pathsep + curr
                log.info(f"FFmpeg berhasil di-inject ke PATH: {p_clean}")
            # Patch pydub jika sudah terinstall
            try:
                import pydub.utils
                from pydub import AudioSegment
                conv = os.path.join(p_clean, "ffmpeg.exe")
                if os.path.isfile(conv):
                    AudioSegment.converter = conv
                    AudioSegment.ffmpeg = conv
            except Exception:
                pass
            return
    log.warning("FFmpeg folder tidak ditemukan di path umum. Pastikan ffmpeg.exe ada di PATH sistem Windows.")

inject_ffmpeg()

# ─────────────────────────────────────────────────────────────
# FastAPI & Dependencies
# ─────────────────────────────────────────────────────────────
try:
    from fastapi import FastAPI, HTTPException, Request, Response
    from fastapi.responses import JSONResponse
    from pydantic import BaseModel, Field
    import uvicorn
except ImportError as e:
    log.error(f"FastAPI / Uvicorn belum terinstall di environment ini! Jalankan: pip install fastapi uvicorn pydantic")
    sys.exit(1)

# ─────────────────────────────────────────────────────────────
# Model State Global
# ─────────────────────────────────────────────────────────────
class F5ModelState:
    def __init__(self):
        self.model = None
        self.vocoder = None
        self.device: str = "cuda"
        self.model_type: str = "F5TTS_Base"
        self.checkpoint_path: Path = Path(r"D:\AI\F5-TTS\models\indo-v2\f5_tts_indo_v2.pt")
        self.vocab_path: Path = Path(r"D:\AI\F5-TTS\models\indo-v2\vocab.txt")
        self.ref_audio_path: Path = Path(r"D:\AI\F5-TTS\test-audio\ref_reporter.mp3")
        self.ref_text: str = (
            "Ini merupakan sebuah tes dari ef faif TTS Indonesia versi kedua. "
            "Rasanya lebih natural dari versi pertama bahkan bisa ee ucapkan filler. "
            "Lisensi model ini adalah Creative Commons Attribution four International License "
            "yang berarti model ini tidak ditujukan untuk tujuan komersil atau hal lainnya seperti impersonasi."
        )
        self.default_speed: float = 0.70
        self.ref_audio_processed = None
        self.ref_text_processed: str = ""
        self.is_loaded: bool = False
        self.load_error: Optional[str] = None
        self.startup_time: float = 0.0

state = F5ModelState()

# ─────────────────────────────────────────────────────────────
# Logika Load Model ke VRAM
# ─────────────────────────────────────────────────────────────
def load_f5_engine():
    global state
    t0 = time.perf_counter()
    log.info(f"Memuat F5-TTS Engine ({state.model_type}) ke {state.device}...")

    # Cek torch & CUDA
    try:
        import torch
        if state.device == "cuda" and not torch.cuda.is_available():
            log.warning("CUDA tidak tersedia di torch! Beralih ke CPU.")
            state.device = "cpu"
    except ImportError:
        state.load_error = "PyTorch tidak terinstall."
        log.error(state.load_error)
        return

    # Validasi path checkpoint & vocab
    # Jika path default tidak ada, cari di folder relatif CWD
    if not state.checkpoint_path.is_file():
        alt_ckpt = Path("models/indo-v2/f5_tts_indo_v2.pt")
        if alt_ckpt.is_file():
            state.checkpoint_path = alt_ckpt.resolve()
        else:
            state.load_error = f"Checkpoint file tidak ditemukan: {state.checkpoint_path}"
            log.error(state.load_error)
            return

    if not state.vocab_path.is_file():
        alt_vocab = Path("models/indo-v2/vocab.txt")
        if alt_vocab.is_file():
            state.vocab_path = alt_vocab.resolve()
        else:
            state.load_error = f"Vocab file tidak ditemukan: {state.vocab_path}"
            log.error(state.load_error)
            return

    log.info(f"Checkpoint: {state.checkpoint_path}")
    log.info(f"Vocab     : {state.vocab_path}")

    # Import f5-tts
    try:
        from f5_tts.infer.utils_infer import (
            load_model as f5_load_model,
            load_vocoder,
            preprocess_ref_audio_text,
        )
    except ImportError as e:
        state.load_error = f"f5-tts belum terinstall! Jalankan: pip install f5-tts. Detail: {e}"
        log.error(state.load_error)
        return

    # Load Model & Vocoder
    try:
        model_cls = None
        model_arc = None

        # 1. Coba load config yaml resmi dari package F5-TTS
        try:
            from importlib.resources import files
            from omegaconf import OmegaConf
            from hydra.utils import get_class

            cfg_file = str(files("f5_tts").joinpath(f"configs/{state.model_type}.yaml"))
            if os.path.isfile(cfg_file):
                model_cfg = OmegaConf.load(cfg_file)
                model_cls = get_class(f"f5_tts.model.{model_cfg.model.backbone}")
                model_arc = dict(model_cfg.model.arch)
                log.info(f"Loaded config dari {cfg_file}: backbone={model_cfg.model.backbone}")
        except Exception as ce:
            log.warning(f"Gagal baca config yaml via importlib ({ce}), menggunakan fallback direct class DiT.")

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

        log.info(f"Memuat model F5-TTS ({model_cls.__name__ if hasattr(model_cls, '__name__') else model_cls}) ...")
        model = f5_load_model(
            model_cls,
            model_arc,
            str(state.checkpoint_path),
            mel_spec_type="vocos",
            vocab_file=str(state.vocab_path),
            device=state.device,
        )

        log.info("Memuat vocoder (vocos)...")
        vocoder = load_vocoder(vocoder_name="vocos", is_local=False, device=state.device)
        state.model = model
        state.vocoder = vocoder
    except Exception as e:
        state.load_error = f"Gagal saat load_model / load_vocoder: {e}"
        log.exception(state.load_error)
        return

    # Preprocess Reference Audio (Zero-Shot Voice Cloning)
    ref_audio = state.ref_audio_path
    if not ref_audio.is_file():
        alt_audio = Path("test-audio/ref_reporter.mp3")
        if alt_audio.is_file():
            ref_audio = alt_audio.resolve()

    if ref_audio.is_file():
        try:
            log.info(f"Memproses reference audio: {ref_audio}")
            ref_proc, text_proc = preprocess_ref_audio_text(str(ref_audio), state.ref_text)
            state.ref_audio_processed = ref_proc
            state.ref_text_processed = text_proc
            log.info("Reference audio berhasil dicache di memori!")
        except Exception as e:
            log.warning(f"Gagal preprocess ref audio ({e}). Akan menggunakan default voice.")
            state.ref_audio_processed = None
            state.ref_text_processed = state.ref_text
    else:
        log.warning(f"File ref audio tidak ditemukan ({state.ref_audio_path}). Menggunakan default voice.")
        state.ref_audio_processed = None
        state.ref_text_processed = state.ref_text

    state.is_loaded = True
    state.startup_time = time.perf_counter() - t0
    log.info(f"F5-TTS Worker SIAP dalam {state.startup_time:.2f} detik! Siap menerima request di port 8766.")

    # ── GPU Warmup: satu kalimat dummy agar CUDA kernel siap ──────────────────
    # Tanpa warmup, request pertama bisa makan 50+ detik karena cold-start.
    if state.ref_audio_processed is not None:
        try:
            from f5_tts.infer.utils_infer import infer_process
            import torch
            nfe = int(os.getenv("F5_TTS_NFE_STEP", "16"))
            cfg = float(os.getenv("F5_TTS_CFG_STRENGTH", "2.0"))
            log.info("GPU warmup: menjalankan inferensi dummy...")
            t_warm = time.perf_counter()
            with torch.inference_mode():
                try:
                    infer_process(
                        ref_audio=state.ref_audio_processed,
                        ref_text=state.ref_text_processed,
                        gen_text="Halo, tes satu dua tiga.",
                        model_obj=state.model,
                        vocoder=state.vocoder,
                        cross_fade_duration=0.15,
                        speed=state.default_speed,
                        nfe_step=nfe,
                        cfg_strength=cfg,
                        show_info=lambda *a, **kw: None,
                        progress=None,
                    )
                except TypeError:
                    infer_process(
                        ref_audio=state.ref_audio_processed,
                        ref_text=state.ref_text_processed,
                        gen_text="Halo, tes satu dua tiga.",
                        model_obj=state.model,
                        vocoder=state.vocoder,
                        cross_fade_duration=0.15,
                        speed=state.default_speed,
                        show_info=lambda *a, **kw: None,
                        progress=None,
                    )
            log.info(f"GPU warmup selesai dalam {time.perf_counter() - t_warm:.2f}s. Inferensi berikutnya akan jauh lebih cepat!")
        except Exception as e:
            log.warning(f"GPU warmup gagal (tidak fatal): {e}")

# ─────────────────────────────────────────────────────────────
# Lifespan
# ─────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    load_f5_engine()
    yield
    log.info("F5-TTS Worker shutting down...")

app = FastAPI(
    title="NAIRA F5-TTS Worker Service",
    version="1.0.0",
    lifespan=lifespan,
)

# ─────────────────────────────────────────────────────────────
# Schemas
# ─────────────────────────────────────────────────────────────
class SynthesizeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000, description="Teks yang akan diucapkan")
    style: Optional[str] = Field("neutral", description="Emosi/style (caring, playful, excited, pouty, smug, neutral, dll)")
    speed: Optional[float] = Field(None, description="Kecepatan bicara (default disesuaikan emosi)")

class OpenAISpeechRequest(BaseModel):
    model: Optional[str] = "f5-tts-indo"
    input: str
    voice: Optional[str] = "naira"
    response_format: Optional[str] = "wav"
    speed: Optional[float] = 1.0

# ─────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    import torch
    vram_mb = 0
    if state.device == "cuda" and torch.cuda.is_available():
        vram_mb = round(torch.cuda.memory_allocated(0) / 1024 / 1024, 1)

    return {
        "status": "ready" if state.is_loaded else "error",
        "service": "f5-tts-worker",
        "model_loaded": state.is_loaded,
        "model_type": state.model_type,
        "device": state.device,
        "vram_used_mb": vram_mb,
        "startup_time_sec": round(state.startup_time, 2),
        "error": state.load_error,
    }

@app.post("/synthesize")
def synthesize(req: SynthesizeRequest):
    if not state.is_loaded or state.model is None:
        raise HTTPException(status_code=503, detail=f"F5-TTS model belum siap. Error: {state.load_error}")

    t0 = time.perf_counter()
    style_speed_offsets: dict[str, float] = {
        "playful": -0.03, "smug": 0.0, "caring": 0.08, "pouty": 0.08,
        "excited": -0.08, "flustered": -0.03, "cute": -0.02,
        "mock_annoyed": 0.02, "surprised": -0.06, "laughing": -0.04,
        "gentle": 0.08, "sarcastic": 0.0, "neutral": 0.0,
    }

    base_speed = req.speed if req.speed is not None else state.default_speed
    style_offset = style_speed_offsets.get((req.style or "neutral").strip().lower(), 0.0)
    final_speed = max(0.4, min(2.0, base_speed + style_offset))

    log.info(f"Synthesizing: '{req.text[:60]}...' | style={req.style} speed={final_speed:.2f}")

    # NFE steps: 16 untuk speed (vs default 32), masih natural untuk kalimat pendek-menengah.
    # Naikkan ke 32 jika kualitas kurang memuaskan.
    nfe_step = int(os.getenv("F5_TTS_NFE_STEP", "16"))
    cfg_strength = float(os.getenv("F5_TTS_CFG_STRENGTH", "2.0"))

    try:
        from f5_tts.infer.utils_infer import infer_process
        import torch
        import torchaudio

        # torch.inference_mode: disable gradient computation → ~10-15% lebih cepat
        with torch.inference_mode():
            # infer_process() di f5-tts >= 1.1.22 return (wav, sr, spectrogram)
            # Gunakan indexing agar forward-compatible
            result = infer_process(
                ref_audio=state.ref_audio_processed,
                ref_text=state.ref_text_processed,
                gen_text=req.text,
                model_obj=state.model,
                vocoder=state.vocoder,
                cross_fade_duration=0.15,
                speed=final_speed,
                nfe_step=nfe_step,
                cfg_strength=cfg_strength,
                show_info=lambda *a, **kw: None,
                progress=None,
            )
        # Unpack: (wav_np, sr) or (wav_np, sr, spectrogram) — ambil 2 pertama
        wav_np, sr = result[0], result[1]

        if isinstance(wav_np, torch.Tensor):
            waveform = wav_np if wav_np.dim() == 2 else wav_np.unsqueeze(0)
        else:
            waveform = torch.from_numpy(wav_np)
            if waveform.dim() == 1:
                waveform = waveform.unsqueeze(0)

        buf = io.BytesIO()
        torchaudio.save(buf, waveform.cpu(), sr, format="wav")
        wav_bytes = buf.getvalue()

        dur = time.perf_counter() - t0
        log.info(f"Synthesize selesai dalam {dur:.2f}s ({len(wav_bytes)} bytes)")
        return Response(content=wav_bytes, media_type="audio/wav")

    except TypeError as te:
        # Beberapa versi f5-tts tidak support nfe_step/cfg_strength sebagai parameter
        # Coba ulang tanpa parameter tersebut
        log.warning(f"Retry tanpa nfe_step/cfg_strength: {te}")
        try:
            from f5_tts.infer.utils_infer import infer_process
            import torch, torchaudio
            with torch.inference_mode():
                result = infer_process(
                    ref_audio=state.ref_audio_processed,
                    ref_text=state.ref_text_processed,
                    gen_text=req.text,
                    model_obj=state.model,
                    vocoder=state.vocoder,
                    cross_fade_duration=0.15,
                    speed=final_speed,
                    show_info=lambda *a, **kw: None,
                    progress=None,
                )
            wav_np, sr = result[0], result[1]
            if isinstance(wav_np, torch.Tensor):
                waveform = wav_np if wav_np.dim() == 2 else wav_np.unsqueeze(0)
            else:
                waveform = torch.from_numpy(wav_np)
                if waveform.dim() == 1:
                    waveform = waveform.unsqueeze(0)
            buf = io.BytesIO()
            torchaudio.save(buf, waveform.cpu(), sr, format="wav")
            wav_bytes = buf.getvalue()
            dur = time.perf_counter() - t0
            log.info(f"Synthesize (compat mode) selesai dalam {dur:.2f}s ({len(wav_bytes)} bytes)")
            return Response(content=wav_bytes, media_type="audio/wav")
        except Exception as e2:
            log.exception(f"Inference compat mode gagal: {e2}")
            raise HTTPException(status_code=500, detail=f"Inference error: {e2}")

    except Exception as e:
        log.exception(f"Inference gagal: {e}")
        raise HTTPException(status_code=500, detail=f"Inference error: {e}")

@app.post("/v1/audio/speech")
def openai_speech(req: OpenAISpeechRequest):
    """OpenAI-compatible TTS endpoint."""
    return synthesize(SynthesizeRequest(text=req.input, style="neutral", speed=req.speed or 1.0))

# ─────────────────────────────────────────────────────────────
# CLI Runner
# ─────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="NAIRA F5-TTS Worker Microservice")
    parser.add_argument("--host", default="127.0.0.1", help="Host binding (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8766, help="Port binding (default: 8766)")
    parser.add_argument("--device", default=os.getenv("F5_TTS_DEVICE", "cuda"), help="Device: cuda / cpu")
    parser.add_argument("--checkpoint", default=os.getenv("F5_TTS_CHECKPOINT", r"D:\AI\F5-TTS\models\indo-v2\f5_tts_indo_v2.pt"))
    parser.add_argument("--vocab", default=os.getenv("F5_TTS_VOCAB", r"D:\AI\F5-TTS\models\indo-v2\vocab.txt"))
    parser.add_argument("--ref-audio", default=os.getenv("F5_TTS_REF_AUDIO", r"D:\AI\F5-TTS\test-audio\ref_reporter.mp3"))
    parser.add_argument("--ref-text", default=os.getenv("F5_TTS_REF_TEXT", state.ref_text))
    parser.add_argument("--speed", type=float, default=float(os.getenv("F5_TTS_SPEED", "0.7")))
    parser.add_argument("--ffmpeg-path", default=os.getenv("F5_TTS_FFMPEG_PATH", r"D:\Coding\tools\ffmpeg\bin"))

    args = parser.parse_args()

    state.device = args.device
    state.checkpoint_path = Path(args.checkpoint)
    state.vocab_path = Path(args.vocab)
    state.ref_audio_path = Path(args.ref_audio)
    state.ref_text = args.ref_text
    state.default_speed = args.speed

    inject_ffmpeg(args.ffmpeg_path)

    log.info("==================================================")
    log.info(" NAIRA F5-TTS Worker Service (Port %d)", args.port)
    log.info("==================================================")

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")

if __name__ == "__main__":
    main()
