"""
Window Watcher — deteksi aplikasi/window aktif di Windows.
Menggunakan psutil + pywin32 (jika tersedia) atau fallback subprocess.
Source: 'window' / 'process' (spec 2.3).
"""
from __future__ import annotations
import asyncio
import logging
import subprocess
import time
from typing import Optional

logger = logging.getLogger(__name__)

# ── coba import pywin32 ────────────────────────────────────────────────────────
try:
    import win32gui
    import win32process
    import psutil
    _WIN32_AVAILABLE = True
    logger.info("[Perception] pywin32 + psutil tersedia — window watcher aktif")
except ImportError:
    _WIN32_AVAILABLE = False
    logger.warning("[Perception] pywin32/psutil tidak tersedia — pakai PowerShell fallback")


# ── dataclass hasil observasi ─────────────────────────────────────────────────
class WindowObservation:
    __slots__ = ("application", "window_title", "process", "timestamp", "source")

    def __init__(
        self,
        application: Optional[str] = None,
        window_title: Optional[str] = None,
        process: Optional[str] = None,
    ) -> None:
        self.application   = application
        self.window_title  = window_title
        self.process       = process
        self.timestamp     = time.time()
        self.source        = "window"


# ── implementasi pywin32 ──────────────────────────────────────────────────────
def _observe_win32() -> WindowObservation:
    try:
        hwnd  = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hwnd)
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        proc  = psutil.Process(pid)
        name  = proc.name()
        # Nama aplikasi = nama tanpa .exe, capitalised
        app   = name.replace(".exe", "").capitalize() if name else None
        return WindowObservation(application=app, window_title=title, process=name)
    except Exception as e:
        logger.debug(f"[WindowWatcher] win32 error: {e}")
        return WindowObservation()


# ── fallback PowerShell ───────────────────────────────────────────────────────
def _observe_powershell() -> WindowObservation:
    """
    Fallback tanpa pywin32 — query via PowerShell.
    Lebih lambat (~200ms) tapi tidak butuh library tambahan.
    """
    try:
        script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "[System.Windows.Forms.Screen]; "
            "$proc = Get-Process | Where-Object {$_.MainWindowHandle -eq "
            "([System.Diagnostics.Process]::GetCurrentProcess().MainWindowHandle)}; "
            "Write-Output ($proc.ProcessName + '|' + $proc.MainWindowTitle)"
        )
        # Cara lebih ringan — ambil foreground process via Get-Process filter
        result = subprocess.run(
            [
                "powershell", "-NoProfile", "-Command",
                "Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and "
                "$_.Responding -eq $true } | "
                "Sort-Object CPU -Descending | "
                "Select-Object -First 1 -ExpandProperty ProcessName"
            ],
            capture_output=True, text=True, timeout=3
        )
        name = result.stdout.strip() if result.returncode == 0 else None
        app  = name.replace(".exe", "").capitalize() if name else None
        return WindowObservation(application=app, process=name)
    except Exception as e:
        logger.debug(f"[WindowWatcher] powershell fallback error: {e}")
        return WindowObservation()


# ── public API ────────────────────────────────────────────────────────────────
def get_active_window() -> WindowObservation:
    """Ambil informasi window/proses aktif saat ini."""
    if _WIN32_AVAILABLE:
        return _observe_win32()
    return _observe_powershell()


async def get_active_window_async() -> WindowObservation:
    """Async wrapper — jalankan di thread pool agar tidak block event loop."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, get_active_window)
