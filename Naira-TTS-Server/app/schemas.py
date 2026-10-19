"""
schemas.py — Request/response models untuk Naira TTS PC Service.
"""

from __future__ import annotations
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


# ─────────────────────────────────────────────
# Enums / Literals
# ─────────────────────────────────────────────

StyleEnum = Literal[
    # 7 emosi resmi Naira (Personality Bible)
    "neutral", "playful", "smug", "caring",
    "pouty", "excited", "flustered",
    # Alias tambahan
    "cute", "laughing", "surprised", "mock_annoyed", "gentle", "sarcastic",
]

FormatEnum = Literal["wav"]   # MP3 bisa ditambah nanti


# ─────────────────────────────────────────────
# Request
# ─────────────────────────────────────────────

class TTSRequest(BaseModel):
    text: str = Field(..., description="Teks yang akan di-synthesize")
    voice_id: str = Field("naira", description="ID suara dari /v1/voices")
    style: StyleEnum = Field("neutral", description="Gaya bicara / emosi Naira")
    format: FormatEnum = Field("wav", description="Format output audio")
    request_id: Optional[str] = Field(None, description="Correlation ID opsional dari client")

    @field_validator("text")
    @classmethod
    def text_must_not_be_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Text must not be empty.")
        return v.strip()

    @field_validator("request_id")
    @classmethod
    def sanitize_request_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        # Batasi panjang dan hapus karakter berbahaya
        safe = "".join(c for c in v if c.isalnum() or c in "-_.")
        return safe[:64] or None


# ─────────────────────────────────────────────
# Response
# ─────────────────────────────────────────────

class HealthResponse(BaseModel):
    status: Literal["ok", "loading", "error"]
    engine: str
    model_loaded: bool
    version: str = "1"


class VoiceInfo(BaseModel):
    id: str
    label: str
    description: str
    available: bool


class VoicesResponse(BaseModel):
    voices: list[VoiceInfo]


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
