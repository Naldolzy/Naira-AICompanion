"""
main.py -- Entrypoint FastAPI + WebSocket server untuk NAIRA AI Backend
Jalankan: uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
"""

import sys
import asyncio
import concurrent.futures
from pathlib import Path

# Tambahkan root proyek ke Python path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from contextlib import asynccontextmanager

from backend.config import settings
from backend.database.db import init_db
from backend.perception import perception_loop as _perc

# Import VTS Bridge -- HARUS sebelum import chat router
# agar vts_bridge tersedia saat chat.py di-load
import sys as _sys
_vts_dir = ROOT_DIR / "frontend-live2d"
if str(_vts_dir) not in _sys.path:
    _sys.path.insert(0, str(_vts_dir))
from vts_bridge import get_vts_bridge

from backend.api.chat import router as chat_router
from backend.api.vision_camera import router as vision_camera_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifecycle events: startup dan shutdown.
    """
    # === STARTUP ===
    print("=" * 50)
    print("  NAIRA AI Backend -- Starting Up")
    print("=" * 50)

    # Set custom ThreadPoolExecutor agar shutdown bersih (tidak timeout 300s)
    _executor = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="naira")
    loop = asyncio.get_event_loop()
    loop.set_default_executor(_executor)

    # Inisialisasi database
    init_db()
    print(f"[Startup] LLM Provider: {settings.LLM_PROVIDER}")
    print(f"[Startup] LLM Model: {settings.LLM_MODEL}")
    print(f"[Startup] Debug mode: {settings.DEBUG}")
    print(f"[Startup] Server: http://{settings.HOST}:{settings.PORT}")

    # Sambungkan ke VTube Studio di background -- tidak blocking startup
    asyncio.create_task(_connect_vts_background())
    print("[Startup] VTube Studio: connecting di background (port 8001)...")

    # Jalankan Perception Loop di background (spec §7)
    asyncio.create_task(_perc.perception_loop(interval_seconds=3.0))
    print("[Startup] Perception Loop: aktif (window detection tiap 3s)")
    print("="*50)

    yield

    # === SHUTDOWN ===
    _perc.set_enabled(False)
    vts = get_vts_bridge()
    if vts.is_connected:
        await vts.disconnect()

    # Cancel semua task asyncio yang masih jalan (perception, screen capture, dll)
    current = asyncio.current_task()
    tasks = [t for t in asyncio.all_tasks() if t is not current and not t.done()]
    if tasks:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # Shutdown executor dengan timeout 5s (bukan 300s)
    _executor.shutdown(wait=False, cancel_futures=True)

    print("[Shutdown] NAIRA AI Backend berhenti.")


async def _connect_vts_background() -> None:
    """
    Background task: sambungkan ke VTube Studio setelah server startup.
    Tidak blocking -- jika gagal, server tetap jalan tanpa avatar.
    Saat connect: VTube Studio akan tampilkan popup approval -- user harus klik Allow.
    """
    import asyncio
    # Tunggu sebentar agar server benar-benar siap
    await asyncio.sleep(2)

    vts = get_vts_bridge()
    try:
        print("[VTS-Background] Mencoba konek ke VTube Studio ws://localhost:8001 ...")
        ok = await vts.connect()
        if ok:
            print("[VTS-Background] VTube Studio TERHUBUNG! Avatar NAIRA aktif.")
            # Mulai system-wide mouse tracker (baca cursor position dari Windows)
            from vts_bridge import start_system_mouse_tracker
            start_system_mouse_tracker(vts)
            # Daftarkan broadcast mouse ke browser via WS
            try:
                from backend.api.chat import _setup_mouse_broadcast
                _setup_mouse_broadcast()
            except Exception as _mbe:
                print(f"[SysMouse] Broadcast setup error: {_mbe}")
        else:
            print("[VTS-Background] Koneksi VTS gagal. Server tetap jalan tanpa avatar.")
            print("[VTS-Background] Pastikan VTube Studio buka dan Plugin API ON di Settings.")
    except Exception as e:
        print(f"[VTS-Background] Error: {e}")


# Buat instance FastAPI
app = FastAPI(
    title="NAIRA AI Backend",
    description="Backend API untuk NAIRA -- AI Companion / Virtual Assistant berbasis karakter",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS middleware -- izinkan frontend (Unity/web) akses API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Di production, ganti dengan domain spesifik
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount folder audio temp sebagai static files (untuk serve audio TTS)
audio_dir = Path(settings.AUDIO_OUTPUT_DIR)
audio_dir.mkdir(parents=True, exist_ok=True)
app.mount("/audio", StaticFiles(directory=str(audio_dir)), name="audio")

# Mount frontend-live2d sebagai static files
frontend_dir = ROOT_DIR / "frontend-live2d"
if frontend_dir.exists():
    app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="frontend")

# Mount Live2D model folder agar browser bisa load langsung
_LIVE2D_MODEL_DIR = Path(
    r"C:\Program Files (x86)\Steam\steamapps\common\VTube Studio"
    r"\VTube Studio_Data\StreamingAssets\Live2DModels\pachan 2.0"
)
if _LIVE2D_MODEL_DIR.exists():
    app.mount("/live2d-model", StaticFiles(directory=str(_LIVE2D_MODEL_DIR)), name="live2d-model")
    print(f"[Live2D] Model files served at /live2d-model")
else:
    print(f"[Live2D] Model dir tidak ditemukan: {_LIVE2D_MODEL_DIR}")


# === Health Check Endpoint ===

@app.get("/health", tags=["System"])
async def health_check():
    """
    GET /health -- Cek apakah server hidup dan berjalan normal.
    """
    vts = get_vts_bridge()
    ws = _perc.get_world_state()
    return {
        "status":           "ok",
        "service":          "NAIRA AI Backend",
        "version":          "0.1.0",
        "llm_provider":     settings.LLM_PROVIDER,
        "llm_model":        settings.LLM_MODEL,
        "debug":            settings.DEBUG,
        "vts_connected":    vts.is_connected,
        "perception": {
            "enabled":      _perc.is_enabled(),
            "active_app":   ws.active_application,
            "user_activity":ws.user_activity,
        },
    }


@app.get("/ui", tags=["System"], include_in_schema=False)
async def serve_chat_ui():
    """GET /ui -- Buka Web Chat UI NAIRA langsung di browser."""
    ui_path = ROOT_DIR / "frontend-live2d" / "chat_ui.html"
    return FileResponse(
        str(ui_path),
        media_type="text/html",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        }
    )


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    """Serve favicon — hilangkan 404 spam di log."""
    from fastapi.responses import Response
    # SVG emoji favicon sederhana (huruf N pink untuk NAIRA)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
        '<rect width="32" height="32" rx="8" fill="#ff6bba"/>'
        '<text x="50%" y="50%" dominant-baseline="central" text-anchor="middle" '
        'font-size="20" font-family="Arial" font-weight="bold" fill="white">N</text>'
        '</svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/", tags=["System"])
async def root():
    """Root endpoint -- info singkat."""
    return {
        "message": "Halo! Ini NAIRA AI Backend.",
        "web_ui":  "http://localhost:8000/ui",
        "docs_url": "/docs",
        "health_url": "/health",
        "chat_rest": "/api/chat",
        "chat_websocket": "ws://localhost:8000/ws/chat",
    }


# Daftarkan router chat
app.include_router(
    chat_router,
    prefix="/api",
    tags=["Chat"],
)

# Daftarkan router camera vision (Phase 11)
app.include_router(
    vision_camera_router,
    prefix="/api",
    tags=["Vision"],
)

# WebSocket route dari chat router sudah termasuk di atas
# (WebSocket /ws/chat ada di dalam chat_router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "backend.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
    )
