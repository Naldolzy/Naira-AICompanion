"""
main.py — FastAPI TTS service untuk Naira PC.

Jalankan dari folder C:\\Naira-TTS-Server:
  .venv\\Scripts\\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8765 --workers 1

Port 8765 dipilih untuk menghindari konflik dengan Naira backend (8000).
Ubah via environment variable TTS_PORT.

KEAMANAN:
  - Bind ke 0.0.0.0 hanya untuk akses LAN dari laptop.
  - Buat Windows Firewall rule inbound khusus subnet/IP laptop (Private network).
  - Jangan port-forward ke internet.
  - TTS_API_TOKEN opsional: shared secret antara laptop dan PC.
    Simpan di .env masing-masing perangkat, jangan di source control.
"""
from __future__ import annotations

import asyncio
import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from .schemas import (
    ErrorDetail, ErrorResponse,
    HealthResponse, VoiceInfo, VoicesResponse,
    TTSRequest,
)
from .providers.base_provider import TTSProvider

# ─────────────────────────────────────────────
# Logging
# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("naira-tts")

# ─────────────────────────────────────────────
# Config dari environment
# ─────────────────────────────────────────────
TTS_PORT        = int(os.getenv("TTS_PORT", "8765"))
TTS_MAX_CHARS   = int(os.getenv("TTS_MAX_TEXT_CHARS", "1200"))
TTS_DEVICE      = os.getenv("TTS_DEVICE", "auto")       # auto | cuda | cpu
TTS_OUTPUT_DIR  = Path(os.getenv("TTS_OUTPUT_DIR", "runtime/audio"))
TTS_VOICE_DIR   = Path(os.getenv("TTS_VOICE_DIR", "voices"))
TTS_API_TOKEN   = os.getenv("TTS_API_TOKEN", "")        # Kosong = auth disabled
TTS_ENGINE      = os.getenv("TTS_ENGINE", "tts_rvc")   # Nama engine: tts_rvc (default) | chatterbox

# Maksimal 1 generasi sekaligus untuk menghindari VRAM spike
_GENERATION_LOCK = asyncio.Semaphore(1)

# Provider global
_provider: Optional[TTSProvider] = None

# ─────────────────────────────────────────────
# Startup: load model
# ─────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _provider
    log.info(f"Naira TTS PC Service — engine={TTS_ENGINE} device={TTS_DEVICE}")

    loop = asyncio.get_running_loop()

    if TTS_ENGINE == "tts_rvc":
        from .providers.rvc_provider import RvcTtsProvider
        prov = RvcTtsProvider(
            device=TTS_DEVICE,
            voice_dir=TTS_VOICE_DIR,
            output_dir=TTS_OUTPUT_DIR,
        )
        try:
            await loop.run_in_executor(None, prov.load_model)
        except Exception as e:
            log.error(f"Gagal load RVC model saat startup: {e}")
        _provider = prov

    elif TTS_ENGINE == "chatterbox":
        from .providers.chatterbox_provider import ChatterboxProvider
        prov = ChatterboxProvider(
            device=TTS_DEVICE,
            voice_dir=TTS_VOICE_DIR,
            output_dir=TTS_OUTPUT_DIR,
        )
        try:
            await loop.run_in_executor(None, prov.load_model)
        except Exception as e:
            log.error(f"Gagal load model saat startup: {e}")
        _provider = prov

    else:
        log.warning(f"Engine '{TTS_ENGINE}' tidak dikenal. Set TTS_ENGINE=tts_rvc atau chatterbox di .env")

    log.info(f"Service siap. Health: {_provider.health() if _provider else 'no provider'}")
    yield
    log.info("Naira TTS Service berhenti.")


# ─────────────────────────────────────────────
# App
# ─────────────────────────────────────────────

app = FastAPI(
    title="Naira TTS PC Service",
    version="1.0.0",
    docs_url=None,   # Matikan Swagger UI di produksi jika perlu
    redoc_url=None,
    lifespan=lifespan,
)


# ─────────────────────────────────────────────
# Auth middleware (opsional)
# ─────────────────────────────────────────────

def _check_token(request: Request) -> None:
    """Validasi bearer token jika TTS_API_TOKEN dikonfigurasi."""
    if not TTS_API_TOKEN:
        return   # Auth disabled
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail=_err("unauthorized", "Missing bearer token."))
    token = auth.removeprefix("Bearer ").strip()
    # Gunakan compare_digest untuk mencegah timing attack
    if not secrets.compare_digest(token.encode(), TTS_API_TOKEN.encode()):
        raise HTTPException(status_code=401, detail=_err("unauthorized", "Invalid token."))


# ─────────────────────────────────────────────
# Error helper
# ─────────────────────────────────────────────

def _err(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def _err_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content=_err(code, message))


# ─────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────

@app.get("/health", response_model=HealthResponse)
async def health():
    """Cek status service. Tidak memerlukan auth."""
    if _provider is None:
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "engine": TTS_ENGINE,
                "model_loaded": False,
                "version": "1",
            },
        )
    h = _provider.health()
    model_loaded = h.get("model_loaded", False)
    status_code = 200 if model_loaded else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ok" if model_loaded else h.get("status", "loading"),
            "engine": h.get("engine", TTS_ENGINE),
            "model_loaded": model_loaded,
            "version": "1",
        },
    )


@app.get("/v1/voices", response_model=VoicesResponse)
async def list_voices(request: Request):
    """Daftar voice presets yang tersedia. Memerlukan auth jika dikonfigurasi."""
    _check_token(request)
    if _provider is None:
        return _err_response(503, "engine_not_ready", "TTS provider belum siap.")
    voices = _provider.list_voices()
    return {"voices": voices}


@app.post("/v1/tts")
async def synthesize_tts(req: TTSRequest, request: Request):
    """
    Synthesize teks ke audio WAV.
    Return: audio/wav bytes.

    Error codes: invalid_text, unknown_voice, unsupported_format,
                 text_too_long, engine_not_ready, generation_failed, unauthorized.
    """
    _check_token(request)

    # Validasi panjang teks
    if len(req.text) > TTS_MAX_CHARS:
        return _err_response(
            400, "text_too_long",
            f"Teks terlalu panjang ({len(req.text)} chars). Maks {TTS_MAX_CHARS} chars."
        )

    # Validasi format
    if req.format != "wav":
        return _err_response(400, "unsupported_format", f"Format '{req.format}' tidak didukung. Pakai 'wav'.")

    # Cek provider siap
    if _provider is None:
        return _err_response(503, "engine_not_ready", "TTS engine belum dimuat.")

    h = _provider.health()
    if not h.get("model_loaded"):
        return _err_response(503, "engine_not_ready", f"Model belum siap (status={h.get('status')}).")

    # Validasi voice_id — jika kosong, pakai default sesuai engine
    if not req.voice_id:
        req = req.model_copy(update={"voice_id": "naira" if TTS_ENGINE == "tts_rvc" else "naira_original"})

    available_ids = {v["id"] for v in _provider.list_voices()}
    if req.voice_id not in available_ids:
        return _err_response(
            400, "unknown_voice",
            f"Voice '{req.voice_id}' tidak dikenal. Tersedia: {sorted(available_ids)}"
        )

    # Limit ke 1 generasi sekaligus
    rid = req.request_id or f"auto-{int(time.time()*1000)}"
    log.info(f"[{rid}] TTS request | voice={req.voice_id} style={req.style} chars={len(req.text)}")

    t0 = time.perf_counter()
    async with _GENERATION_LOCK:
        try:
            loop = asyncio.get_running_loop()
            audio_bytes: bytes = await loop.run_in_executor(
                None,
                lambda: _provider.synthesize(req.text, req.voice_id, req.style),
            )
        except RuntimeError as e:
            msg = str(e)
            # Ekstrak error code dari pesan RuntimeError
            code = "generation_failed"
            for known in ("engine_not_ready", "generation_failed", "unknown_voice"):
                if msg.startswith(known + ":"):
                    code = known
                    msg = msg[len(code)+1:].strip()
                    break
            log.error(f"[{rid}] Generation error: {code} — {msg[:120]}")
            return _err_response(500, code, "Gagal menghasilkan audio. Lihat log server.")
        except Exception as e:
            log.error(f"[{rid}] Unexpected error: {e}")
            return _err_response(500, "generation_failed", "Internal error. Lihat log server.")

    elapsed = time.perf_counter() - t0
    log.info(f"[{rid}] OK | {len(audio_bytes)} bytes | {elapsed:.2f}s")

    return Response(
        content=audio_bytes,
        media_type="audio/wav",
        headers={
            "Content-Disposition": 'attachment; filename="naira.wav"',
            "X-Request-Id": rid,
            "X-Generation-Time": f"{elapsed:.3f}",
        },
    )
