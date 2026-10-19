"""
test_pc_tts_client.py — Unit test untuk NairaPCTTSClient.

Test ini dapat dijalankan di laptop tanpa PC aktif.
Test yang membutuhkan PC nyata ditandai @pytest.mark.requires_pc
dan di-skip secara default.

Jalankan:
  pytest tests/test_pc_tts_client.py -v

Untuk test integrasi LAN (butuh PC TTS server aktif):
  NAIRA_TTS_BASE_URL=http://192.168.x.y:8765 pytest tests/test_pc_tts_client.py -v -m lan
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import tempfile

import pytest


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

def _make_settings(
    enabled=True,
    base_url="http://192.168.1.50:8765",
    timeout=30.0,
    connect_timeout=3.0,
    fmt="wav",
    voice_id="naira_original",
    token="",
):
    """Buat mock Settings untuk testing."""
    s = MagicMock()
    s.NAIRA_TTS_ENABLED = enabled
    s.NAIRA_TTS_BASE_URL = base_url
    s.NAIRA_TTS_TIMEOUT_SECONDS = timeout
    s.NAIRA_TTS_CONNECT_TIMEOUT_SECONDS = connect_timeout
    s.NAIRA_TTS_FORMAT = fmt
    s.NAIRA_TTS_VOICE_ID = voice_id
    s.NAIRA_TTS_API_TOKEN = token
    return s


# ─────────────────────────────────────────────
# Import guard
# ─────────────────────────────────────────────

def _import_client():
    from backend.voice.naira_pc_tts import NairaPCTTSClient
    return NairaPCTTSClient


# ─────────────────────────────────────────────
# Unit tests (tanpa jaringan nyata)
# ─────────────────────────────────────────────

class TestNairaPCTTSClientConfig:

    def test_client_configured_when_enabled_and_url_set(self):
        Client = _import_client()
        s = _make_settings(enabled=True, base_url="http://192.168.1.50:8765")
        client = Client(s)
        assert client.is_configured is True

    def test_client_not_configured_when_disabled(self):
        Client = _import_client()
        s = _make_settings(enabled=False, base_url="http://192.168.1.50:8765")
        client = Client(s)
        assert client.is_configured is False

    def test_client_not_configured_when_url_empty(self):
        Client = _import_client()
        s = _make_settings(enabled=True, base_url="")
        client = Client(s)
        # base_url kosong → not configured
        assert client.is_configured is False

    def test_client_disabled_after_auth_error(self):
        Client = _import_client()
        s = _make_settings()
        client = Client(s)
        client._disabled = True
        assert client.is_configured is False


class TestEmotionToStyleMapping:
    """Test mapping emosi Naira ke style PC service."""

    def test_all_naira_emotions_map(self):
        Client = _import_client()
        naira_emotions = ["neutral", "playful", "smug", "caring", "pouty", "excited", "flustered"]
        valid_styles = {"neutral", "cute", "playful", "excited", "laughing", "surprised", "mock_annoyed", "gentle", "sarcastic"}
        for emotion in naira_emotions:
            style = Client.emotion_to_style(emotion)
            assert style in valid_styles, f"Emotion '{emotion}' → style '{style}' tidak valid"

    def test_unknown_emotion_fallback_to_neutral(self):
        Client = _import_client()
        style = Client.emotion_to_style("unknown_emotion_xyz")
        assert style == "neutral"

    def test_specific_mappings(self):
        Client = _import_client()
        assert Client.emotion_to_style("smug")      == "sarcastic"
        assert Client.emotion_to_style("caring")    == "gentle"
        assert Client.emotion_to_style("pouty")     == "mock_annoyed"
        assert Client.emotion_to_style("flustered") == "surprised"
        assert Client.emotion_to_style("excited")   == "excited"
        assert Client.emotion_to_style("playful")   == "playful"
        assert Client.emotion_to_style("neutral")   == "neutral"


class TestSynthesizeOffline:
    """Test synthesize() saat PC tidak tersedia — harus return None, bukan exception."""

    @pytest.mark.asyncio
    async def test_returns_none_when_disabled(self):
        Client = _import_client()
        s = _make_settings()
        client = Client(s)
        client._disabled = True
        result = await client.synthesize("test", "neutral", "naira_original", Path(tempfile.gettempdir()))
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_none_on_connect_timeout(self):
        import httpx
        Client = _import_client()
        s = _make_settings(base_url="http://192.168.1.50:8765", connect_timeout=0.001)
        client = Client(s)

        with patch("httpx.AsyncClient.post", side_effect=httpx.ConnectTimeout("timeout")):
            result = await client.synthesize("test", "neutral", "naira_original", Path(tempfile.gettempdir()))
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_none_on_network_error(self):
        import httpx
        Client = _import_client()
        s = _make_settings()
        client = Client(s)

        with patch("httpx.AsyncClient.post", side_effect=httpx.NetworkError("connection refused")):
            result = await client.synthesize("test", "neutral", "naira_original", Path(tempfile.gettempdir()))
        assert result is None

    @pytest.mark.asyncio
    async def test_disables_on_401(self):
        import httpx
        Client = _import_client()
        s = _make_settings()
        client = Client(s)

        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_response.json.return_value = {"error": {"code": "unauthorized", "message": "bad token"}}
        mock_response.headers = {"content-type": "application/json"}

        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response):
            result = await client.synthesize("test", "neutral", "naira_original", Path(tempfile.gettempdir()))

        assert result is None
        assert client._disabled is True, "Client harus disable diri setelah 401"

    @pytest.mark.asyncio
    async def test_returns_wav_path_on_success(self):
        import httpx
        Client = _import_client()
        s = _make_settings()
        client = Client(s)

        # WAV header minimal (44 bytes)
        fake_wav = b"RIFF" + b"\x00" * 40

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = fake_wav
        mock_response.headers = {"content-type": "audio/wav", "x-request-id": "test-123"}

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response):
                result = await client.synthesize("hai Naira!", "neutral", "naira_original", Path(tmpdir))

        assert result is not None
        assert result.endswith(".wav")


class TestHealthCheck:

    @pytest.mark.asyncio
    async def test_health_returns_false_on_network_error(self):
        import httpx
        Client = _import_client()
        s = _make_settings()
        client = Client(s)

        with patch("httpx.AsyncClient.get", side_effect=httpx.NetworkError("refused")):
            result = await client.check_health()
        assert result is False

    @pytest.mark.asyncio
    async def test_health_returns_true_when_model_loaded(self):
        import httpx
        Client = _import_client()
        s = _make_settings()
        client = Client(s)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "status": "ok",
            "engine": "chatterbox",
            "model_loaded": True,
            "version": "1",
        }

        with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_response):
            result = await client.check_health()
        assert result is True

    @pytest.mark.asyncio
    async def test_health_cache_is_used(self):
        import httpx
        import time
        Client = _import_client()
        s = _make_settings()
        client = Client(s)

        # Pra-isi cache
        client._health_cache = {"model_loaded": True}
        client._health_cache_ts = time.monotonic()  # Baru saja

        # Panggil check_health — harus pakai cache, tidak hit network
        with patch("httpx.AsyncClient.get", side_effect=Exception("TIDAK BOLEH HIT NETWORK")):
            result = await client.check_health()
        assert result is True


# ─────────────────────────────────────────────
# Integration tests (membutuhkan PC aktif)
# Jalankan dengan: pytest -m lan
# ─────────────────────────────────────────────

@pytest.mark.lan
class TestLANIntegration:
    """
    Test integrasi LAN — hanya jalan jika NAIRA_TTS_BASE_URL di-set.
    Tidak auto-run di CI/CD.
    """

    @pytest.fixture
    def lan_url(self):
        url = os.getenv("NAIRA_TTS_BASE_URL", "")
        if not url:
            pytest.skip("NAIRA_TTS_BASE_URL tidak di-set. Export dulu: $env:NAIRA_TTS_BASE_URL='http://192.168.x.y:8765'")
        return url

    @pytest.mark.asyncio
    async def test_health_endpoint(self, lan_url):
        Client = _import_client()
        s = _make_settings(base_url=lan_url)
        client = Client(s)
        result = await client.check_health()
        assert result is True, f"PC TTS service di {lan_url} tidak ready atau tidak bisa dijangkau"

    @pytest.mark.asyncio
    async def test_synthesize_returns_wav(self, lan_url):
        Client = _import_client()
        s = _make_settings(base_url=lan_url)
        client = Client(s)

        with tempfile.TemporaryDirectory() as tmpdir:
            result = await client.synthesize(
                text="Hai, aku Naira. Test koneksi LAN berhasil!",
                style="neutral",
                voice_id="naira_original",
                output_dir=Path(tmpdir),
            )

        assert result is not None, "Synthesis gagal — cek log server PC"
        assert Path(result).exists(), f"File tidak ditemukan: {result}"
        size = Path(result).stat().st_size
        assert size > 1000, f"File terlalu kecil ({size} bytes) — mungkin audio kosong"
        print(f"\n✓ LAN synthesis OK: {size} bytes, path={result}")
