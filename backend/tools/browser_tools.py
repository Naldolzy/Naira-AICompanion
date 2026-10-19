"""
Browser Tools — tools untuk membuka browser, cari YouTube, Spotify, dll.
Menggunakan webbrowser (stdlib) + urllib untuk URL encoding.
Tidak butuh library tambahan.
"""
from __future__ import annotations
import webbrowser
import urllib.parse
import subprocess
import asyncio
import logging

from backend.tools import register_tool

logger = logging.getLogger(__name__)


def _open_url_sync(url: str) -> None:
    """Buka URL secara sync — dipanggil via run_in_executor."""
    webbrowser.open(url)


# ── open_url ──────────────────────────────────────────────────────────────────
@register_tool(
    name="open_url",
    description="Buka URL tertentu di browser default",
    parameters={"url": "URL lengkap yang mau dibuka (harus diawali https://)"},
    required=["url"],
)
def open_url(url: str) -> str:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    webbrowser.open(url)
    logger.info(f"[Tool] open_url: {url}")
    return f"Membuka {url}"


# ── search_youtube ────────────────────────────────────────────────────────────
@register_tool(
    name="search_youtube",
    description="Cari video/lagu di YouTube dan buka hasilnya di browser",
    parameters={"query": "Kata kunci pencarian YouTube (misalnya: 'lagu sad vibes' atau 'lofi beats')"},
    required=["query"],
)
def search_youtube(query: str) -> str:
    encoded = urllib.parse.quote_plus(query)
    url = f"https://www.youtube.com/results?search_query={encoded}"
    webbrowser.open(url)
    logger.info(f"[Tool] search_youtube: {query!r} → {url}")
    return f"Membuka YouTube dengan pencarian: {query}"


# ── open_spotify ──────────────────────────────────────────────────────────────
@register_tool(
    name="open_spotify",
    description="Buka Spotify app atau web player, bisa sekalian cari lagu/playlist",
    parameters={
        "query": "Kata kunci untuk dicari di Spotify (opsional)",
        "mode":  "web | app — pakai web player atau app Spotify (default: web)",
    },
    required=[],
)
def open_spotify(query: str = "", mode: str = "web") -> str:
    if mode == "app" and query:
        # Buka lewat Spotify URI (butuh app terinstall)
        encoded = urllib.parse.quote_plus(query)
        uri = f"spotify:search:{encoded}"
        try:
            subprocess.Popen(["start", uri], shell=True)
            return f"Membuka Spotify app dengan pencarian: {query}"
        except Exception:
            pass  # fallback ke web

    # Web player
    if query:
        encoded = urllib.parse.quote_plus(query)
        url = f"https://open.spotify.com/search/{encoded}"
    else:
        url = "https://open.spotify.com"
    webbrowser.open(url)
    logger.info(f"[Tool] open_spotify: query={query!r} mode={mode} → {url}")
    return f"Membuka Spotify Web Player" + (f" dengan pencarian: {query}" if query else "")


# ── search_web ────────────────────────────────────────────────────────────────
@register_tool(
    name="search_web",
    description="Cari sesuatu di Google dan buka hasilnya di browser",
    parameters={"query": "Kata kunci yang mau dicari di Google"},
    required=["query"],
)
def search_web(query: str) -> str:
    encoded = urllib.parse.quote_plus(query)
    url = f"https://www.google.com/search?q={encoded}"
    webbrowser.open(url)
    logger.info(f"[Tool] search_web: {query!r}")
    return f"Membuka Google dengan pencarian: {query}"


# ── open_app ──────────────────────────────────────────────────────────────────
@register_tool(
    name="open_app",
    description="Buka aplikasi yang sudah diizinkan (hanya dari daftar allowlist)",
    parameters={"app": "Nama aplikasi: spotify, discord, vscode, notepad, calculator"},
    required=["app"],
)
def open_app(app: str) -> str:
    # Allowlist ketat — tidak boleh jalankan sembarang executable (spec §12)
    ALLOWED_APPS = {
        "spotify":    "spotify",
        "discord":    "discord",
        "vscode":     "code",
        "notepad":    "notepad",
        "calculator": "calc",
        "explorer":   "explorer",
    }
    key = app.lower().strip()
    if key not in ALLOWED_APPS:
        return f"Aplikasi '{app}' tidak ada di daftar izin NAIRA."
    cmd = ALLOWED_APPS[key]
    subprocess.Popen([cmd], shell=True)
    logger.info(f"[Tool] open_app: {cmd}")
    return f"Membuka {app}"
