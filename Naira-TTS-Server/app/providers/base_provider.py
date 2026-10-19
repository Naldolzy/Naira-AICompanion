"""
base_provider.py — Interface dasar untuk semua TTS provider di PC service.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from typing import TypedDict, Optional


class ProviderHealth(TypedDict, total=False):
    engine: str
    status: str          # "ready" | "loading" | "error" | "not_loaded"
    model_loaded: bool
    device: str
    error: Optional[str]


class TTSProvider(ABC):
    """Interface yang harus diimplementasikan oleh setiap TTS engine adapter."""

    ENGINE_NAME: str = "unknown"

    @abstractmethod
    def health(self) -> ProviderHealth:
        """Return status engine. Jangan expose path filesystem atau secrets."""
        ...

    @abstractmethod
    def list_voices(self) -> list[dict]:
        """
        Return daftar voice preset yang benar-benar tersedia.
        Jangan advertise suara yang tidak diimplementasikan.
        """
        ...

    @abstractmethod
    def synthesize(self, text: str, voice_id: str, style: str) -> bytes:
        """
        Synthesize teks ke bytes audio WAV.
        Raise RuntimeError dengan pesan deskriptif jika gagal.
        Jangan return bytes kosong tanpa exception.
        """
        ...
