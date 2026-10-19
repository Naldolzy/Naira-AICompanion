"""
test_chat.py — Test sederhana untuk endpoint chat NAIRA AI
Jalankan: pytest tests/test_chat.py -v
"""

import pytest
import asyncio
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch
import sys
from pathlib import Path

# Tambah root ke path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.main import app

client = TestClient(app)


def test_health_check():
    """Test endpoint /health harus return 200."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "service" in data
    print(f"✅ Health check OK: {data}")


def test_root_endpoint():
    """Test endpoint root /."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "message" in data
    print(f"✅ Root endpoint OK")


def test_memory_summary_empty():
    """Test memory summary saat awal (belum ada percakapan)."""
    response = client.get("/api/memory/summary")
    assert response.status_code == 200
    data = response.json()
    assert "short_term" in data
    assert "long_term" in data
    print(f"✅ Memory summary OK: {data['short_term']['message_count']} pesan")


def test_memory_reset():
    """Test reset memory."""
    response = client.post("/api/memory/reset")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    print(f"✅ Memory reset OK")


@pytest.mark.asyncio
async def test_chat_rest_with_mock_llm():
    """Test POST /api/chat dengan LLM di-mock (tidak butuh API key asli)."""
    mock_response = {"reply": "halo! gw NAIRA. ada yang bisa gw bantu?", "emotion": "playful"}

    # Patch di modul yang menggunakannya (backend.api.chat mengimport generate_response)
    with patch("backend.api.chat.generate_response", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = mock_response

        response = client.post("/api/chat", json={"text": "halo NAIRA!"})

        assert response.status_code == 200
        data = response.json()
        assert "reply" in data
        assert "emotion" in data
        assert data["emotion"] in {"neutral", "playful", "smug", "caring", "pouty", "excited", "flustered"}
        print(f"✅ Chat REST OK: '{data['reply'][:50]}' (emotion: {data['emotion']})")


def test_chat_rest_empty_text():
    """Test POST /api/chat dengan teks kosong harus return error 400."""
    response = client.post("/api/chat", json={"text": ""})
    assert response.status_code == 400
    print(f"✅ Empty text validation OK")


def test_response_parser():
    """Test response parser dengan berbagai format output LLM."""
    from backend.ai.response_parser import parse_response

    # JSON valid
    result = parse_response('{"reply": "halo!", "emotion": "playful"}')
    assert result["reply"] == "halo!"
    assert result["emotion"] == "playful"

    # JSON dalam markdown code block
    result = parse_response('```json\n{"reply": "hey", "emotion": "smug"}\n```')
    assert result["reply"] == "hey"
    assert result["emotion"] == "smug"

    # Emotion tidak valid → fallback ke neutral
    result = parse_response('{"reply": "test", "emotion": "angry"}')
    assert result["emotion"] == "neutral"

    # Teks biasa (bukan JSON) → fallback
    result = parse_response("ya udah lah")
    assert result["reply"] == "ya udah lah"
    assert result["emotion"] == "neutral"

    print(f"✅ Response parser OK semua case")


def test_short_term_memory():
    """Test short-term memory basic operations."""
    from backend.memory.short_term import ShortTermMemory

    mem = ShortTermMemory(max_turns=3)
    assert mem.is_empty()

    mem.add_user_message("halo")
    mem.add_assistant_message("halo juga!")
    assert mem.message_count() == 2

    history = mem.get_history()
    assert len(history) == 2
    assert history[0]["role"] == "user"
    assert history[1]["role"] == "assistant"

    mem.reset()
    assert mem.is_empty()

    print(f"✅ Short-term memory OK")


def test_emotion_engine():
    """Test emotion engine state machine."""
    from backend.emotion.emotion_engine import EmotionEngine

    engine = EmotionEngine()

    # Set emotion valid
    state = engine.set_emotion("playful", text_context="haha!")
    assert state["emotion"] == "playful"
    assert "live2d_params" in state
    assert "intensity" in state

    # Set emotion tidak valid → neutral
    state = engine.set_emotion("marah", text_context="")
    assert state["emotion"] == "neutral"

    # Intensity naik dengan banyak tanda seru
    state = engine.set_emotion("excited", text_context="WOW!!!")
    assert state["intensity"] > 0.8

    print(f"✅ Emotion engine OK")


if __name__ == "__main__":
    # Jalankan test secara langsung
    test_health_check()
    test_root_endpoint()
    test_memory_summary_empty()
    test_memory_reset()
    test_response_parser()
    test_short_term_memory()
    test_emotion_engine()
    print("\n🎉 Semua test dasar lulus!")
