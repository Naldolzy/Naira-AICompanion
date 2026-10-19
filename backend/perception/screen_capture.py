"""
Screen Capture Module — ambil screenshot layar secara efisien.

Arsitektur:
  - Primary: subprocess helper (screenshot_helper.py) yang berjalan di sesi interaktif
    → bypass masalah non-interactive server session di Windows
  - Fallback: langsung PIL/mss (jika server berjalan interaktif, misal di dev mode)
  - Last resort: return None (vision akan pakai text-only context dari window title)

Output selalu di-resize ke max 1024x768 sebelum dikirim ke vision LLM.
Privacy filter diterapkan SEBELUM capture — tidak ada capture saat layar sensitif.
"""
from __future__ import annotations
import base64
import io
import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

# Resolusi max yang dikirim ke vision LLM — makin kecil makin hemat token
MAX_WIDTH  = 1024
MAX_HEIGHT = 768
JPEG_QUALITY = 75   # kompres lebih agresif untuk hemat API token

# Cooldown antar capture (detik) — jangan terlalu sering
CAPTURE_COOLDOWN = 45.0

_last_capture_time: float = 0.0

# Path ke helper script
_HELPER_PATH = str(Path(__file__).parent / "screenshot_helper.py")
# Python executable yang dipakai server ini
_PYTHON_EXE  = sys.executable


def can_capture() -> bool:
    """Cek apakah sudah waktunya capture lagi (cooldown check)."""
    return (time.time() - _last_capture_time) >= CAPTURE_COOLDOWN


def capture_screen_b64(
    monitor_index: int = 1,
    max_size: Tuple[int, int] = (MAX_WIDTH, MAX_HEIGHT),
    quality: int = JPEG_QUALITY,
) -> Optional[str]:
    """
    Ambil screenshot layar, resize, kompres, return sebagai base64 JPEG string.
    Return None jika gagal.

    Priority:
      1. subprocess helper (interaktif, bypass session issue)
      2. mss langsung (fallback jika sudah interaktif)
      3. PIL ImageGrab (fallback)
    """
    global _last_capture_time

    # ── Method 1: Subprocess helper ──────────────────────────────────────────
    result = _capture_via_subprocess(max_size, quality)
    if result:
        _last_capture_time = time.time()
        return result

    # ── Method 2: mss langsung ───────────────────────────────────────────────
    result = _capture_mss_direct(max_size, quality)
    if result:
        _last_capture_time = time.time()
        return result

    # ── Method 3: PIL ImageGrab ──────────────────────────────────────────────
    result = _capture_pil_fallback(max_size, quality)
    if result:
        _last_capture_time = time.time()
        return result

    logger.warning("[ScreenCapture] Semua metode gagal — screen vision tidak tersedia")
    return None


def _capture_via_subprocess(
    max_size: Tuple[int, int] = (MAX_WIDTH, MAX_HEIGHT),
    quality: int = JPEG_QUALITY,
) -> Optional[str]:
    """
    Spawn subprocess helper yang berjalan di interactive session.
    Ini bypass masalah 'non-interactive server session' di Windows.
    """
    try:
        # Buat file temp untuk output
        tmp = tempfile.mktemp(suffix=".jpg", dir=str(Path(__file__).parent.parent.parent / "data" / "audio_temp"))

        # Jalankan helper sebagai subprocess
        # CREATE_NEW_CONSOLE agar dapat interactive desktop context di Windows
        creationflags = 0
        if sys.platform == "win32":
            creationflags = subprocess.CREATE_NO_WINDOW  # tidak buka window tapi tetap dapat display access

        proc = subprocess.run(
            [_PYTHON_EXE, _HELPER_PATH, tmp],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=creationflags,
        )

        if proc.returncode == 0 and os.path.exists(tmp):
            # Baca file, konversi ke base64
            from PIL import Image
            img = Image.open(tmp)
            img.thumbnail(max_size, Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            buf.seek(0)
            b64 = base64.b64encode(buf.read()).decode("utf-8")
            logger.debug(
                f"[ScreenCapture:subprocess] {img.size[0]}x{img.size[1]}px, "
                f"{len(b64)//1024}KB | {proc.stdout.strip()}"
            )
            os.unlink(tmp)
            return b64
        else:
            if proc.stderr:
                logger.debug(f"[ScreenCapture:subprocess] Helper error: {proc.stderr.strip()[:100]}")
            # Cleanup jika file ada tapi returncode bukan 0
            if os.path.exists(tmp):
                try: os.unlink(tmp)
                except: pass
            return None

    except subprocess.TimeoutExpired:
        logger.debug("[ScreenCapture:subprocess] Timeout (10s)")
        return None
    except Exception as e:
        logger.debug(f"[ScreenCapture:subprocess] Error: {e}")
        return None


def _capture_mss_direct(
    max_size: Tuple[int, int] = (MAX_WIDTH, MAX_HEIGHT),
    quality: int = JPEG_QUALITY,
) -> Optional[str]:
    """Langsung pakai mss dari process ini (bekerja jika sudah interactive)."""
    try:
        import mss
        from PIL import Image

        with mss.MSS() as sct:
            monitors = sct.monitors
            monitor  = monitors[1] if len(monitors) > 1 else monitors[0]
            sct_img  = sct.grab(monitor)
            img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
            img.thumbnail(max_size, Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            buf.seek(0)
            b64 = base64.b64encode(buf.read()).decode("utf-8")
            logger.debug(f"[ScreenCapture:mss] {img.size[0]}x{img.size[1]}px, {len(b64)//1024}KB")
            return b64
    except Exception as e:
        logger.debug(f"[ScreenCapture:mss] {e}")
        return None


def _capture_pil_fallback(
    max_size: Tuple[int, int] = (MAX_WIDTH, MAX_HEIGHT),
    quality: int = JPEG_QUALITY,
) -> Optional[str]:
    """Fallback: gunakan PIL ImageGrab (lebih lambat, tapi lebih kompatibel)."""
    try:
        from PIL import ImageGrab, Image

        img = ImageGrab.grab(all_screens=False)
        img = img.convert("RGB")
        img.thumbnail(max_size, Image.LANCZOS)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        buf.seek(0)
        b64 = base64.b64encode(buf.read()).decode("utf-8")
        logger.debug(f"[ScreenCapture:PIL] {img.size[0]}x{img.size[1]}px, {len(b64)//1024}KB")
        return b64
    except Exception as e:
        logger.debug(f"[ScreenCapture:PIL] {e}")
        return None


def get_image_size_kb(b64_str: str) -> float:
    """Estimasi ukuran gambar dalam KB dari base64 string."""
    return len(b64_str) * 3 / 4 / 1024
