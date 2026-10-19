"""
naira_pc_tts.py — Client untuk Naira TTS PC Service (LAN).

Dipanggil oleh tts.py sebagai salah satu engine dalam priority chain.
Hanya mengirim teks final ke PC — tidak mengirim system prompt,
memory, percakapan, API key, atau data sensitif lainnya.

Perilaku gagal:
  - Jika PC mati / timeout / error, return None → tts.py fallback ke engine berikutnya.
  - Tidak mengirim teks ke cloud TTS sebagai fallback tersembunyi.
  - Log request ID, durasi, status — bukan isi percakapan.
"""

from __future__ import annotations

import asyncio
import logging
import os
import secrets
import time
from pathlib import Path
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from backend.config import Settings

log = logging.getLogger("naira.tts.pc")


class NairaPCTTSClient:
    """
    HTTP client untuk Naira TTS PC Service.

    Diinstansiasi sekali oleh TextToSpeech.__init__() jika NAIRA_TTS_ENABLED=true.
    Koneksi LAN — tidak ada dependency cloud.
    """

    def __init__(self, settings: "Settings"):
        self._base_url = settings.NAIRA_TTS_BASE_URL.rstrip("/")
        self._timeout = settings.NAIRA_TTS_TIMEOUT_SECONDS
        self._connect_timeout = settings.NAIRA_TTS_CONNECT_TIMEOUT_SECONDS
        self._token = settings.NAIRA_TTS_API_TOKEN  # Bisa kosong
        self._format = settings.NAIRA_TTS_FORMAT
        self._enabled = bool(settings.NAIRA_TTS_ENABLED)   # Simpan flag enabled
        self._disabled = False     # Set True jika service terus gagal (auth error)
        self._health_cache: Optional[dict] = None
        self._health_cache_ts: float = 0.0
        self._health_cache_ttl: float = 30.0  # Detik

    # ─────────────────────────────────────────────
    # Internal helpers
    # ─────────────────────────────────────────────

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self._token:
            h["Authorization"] = f"Bearer {self._token}"
        return h

    @property
    def is_configured(self) -> bool:
        return self._enabled and bool(self._base_url) and not self._disabled


    # ─────────────────────────────────────────────
    # Health check (cached)
    # ─────────────────────────────────────────────

    async def check_health(self) -> bool:
        """Return True jika PC service siap. Cache 30 detik."""
        now = time.monotonic()
        if self._health_cache and (now - self._health_cache_ts) < self._health_cache_ttl:
            return self._health_cache.get("model_loaded", False)

        try:
            import httpx
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(connect=self._connect_timeout, read=5.0, write=5.0, pool=5.0)
            ) as client:
                r = await client.get(f"{self._base_url}/health")
            if r.status_code == 200:
                data = r.json()
                self._health_cache = data
                self._health_cache_ts = now
                return data.get("model_loaded", False)
        except Exception as e:
            log.debug(f"[PC-TTS] Health check gagal: {e}")

        return False

    # ─────────────────────────────────────────────
    # Synthesize
    # ─────────────────────────────────────────────

    async def synthesize(
        self,
        text: str,
        style: str,
        voice_id: str,
        output_dir: Path,
    ) -> Optional[str]:
        """
        Request synthesis ke PC service.
        Return: path file WAV lokal jika berhasil, None jika gagal.

        Tidak pernah mengirim teks ke provider cloud lain sebagai fallback.
        """
        if self._disabled or not self._base_url:
            return None

        import httpx

        rid = f"laptop-{int(time.time()*1000)}"
        payload = {
            "text": text,
            "voice_id": voice_id,
            "style": style,
            "format": self._format,
            "request_id": rid,
        }

        t0 = time.perf_counter()
        log.info(f"[PC-TTS] [{rid}] Kirim | voice={voice_id} style={style} chars={len(text)}")

        try:
            timeout = httpx.Timeout(
                connect=self._connect_timeout,
                read=self._timeout,
                write=10.0,
                pool=5.0,
            )
            async with httpx.AsyncClient(timeout=timeout) as client:
                r = await client.post(
                    f"{self._base_url}/v1/tts",
                    headers=self._headers(),
                    json=payload,
                )

            elapsed = time.perf_counter() - t0

            if r.status_code == 200:
                # Validasi content-type
                ct = r.headers.get("content-type", "")
                if "audio" not in ct:
                    log.warning(f"[PC-TTS] [{rid}] Response bukan audio (content-type={ct})")
                    return None

                # Simpan ke file sementara
                out_path = output_dir / f"pc_tts_{rid}.wav"
                out_path.write_bytes(r.content)
                log.info(f"[PC-TTS] [{rid}] OK | {len(r.content)} bytes | {elapsed:.2f}s")
                return str(out_path)

            else:
                log.warning(f"[PC-TTS] [{rid}] HTTP {r.status_code} | {elapsed:.2f}s")
                try:
                    err = r.json().get("error", {})
                    log.warning(f"[PC-TTS] Error code={err.get('code')} msg={err.get('message','')[:80]}")
                except Exception:
                    pass

                # Auth error → disable permanen sampai restart
                if r.status_code in (401, 403):
                    log.error("[PC-TTS] Auth error — menonaktifkan PC TTS client. Cek TTS_API_TOKEN.")
                    self._disabled = True

                return None

        except httpx.ConnectTimeout:
            elapsed = time.perf_counter() - t0
            log.warning(f"[PC-TTS] [{rid}] Connect timeout ({self._connect_timeout}s) — PC mungkin mati")
            return None
        except httpx.ReadTimeout:
            elapsed = time.perf_counter() - t0
            log.warning(f"[PC-TTS] [{rid}] Read timeout ({self._timeout}s) — synthesis terlalu lambat")
            return None
        except httpx.NetworkError as e:
            log.warning(f"[PC-TTS] [{rid}] Network error: {e}")
            return None
        except Exception as e:
            log.error(f"[PC-TTS] [{rid}] Unexpected error: {e}")
            return None

    # ─────────────────────────────────────────────
    # Emotion → style mapping
    # ─────────────────────────────────────────────

    @staticmethod
    def emotion_to_style(emotion: str) -> str:
        """
        Map Naira emotion ke style yang dipahami PC service.

        Emotion system Naira: neutral, playful, smug, caring, pouty, excited, flustered.
        RvcTtsProvider mendukung semua emotion Naira secara langsung —
        termasuk smug, caring, pouty, flustered dengan pitch/index_rate yang sudah dioptimasi.
        """
        mapping = {
            "neutral":   "neutral",
            "playful":   "playful",
            "smug":      "smug",        # Langsung didukung RVC provider
            "caring":    "caring",      # Langsung didukung RVC provider
            "pouty":     "pouty",       # Langsung didukung RVC provider
            "excited":   "excited",
            "flustered": "flustered",   # Langsung didukung RVC provider
        }
        return mapping.get(emotion, "neutral")

    @staticmethod
    def default_voice_id() -> str:
        """Voice ID default untuk engine tts_rvc."""
        return "naira"
