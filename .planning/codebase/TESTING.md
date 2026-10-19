# Testing Patterns

**Analysis Date:** 2026-10-17

## Test Framework

**Runner:**
- `pytest` (>=8.0.0) with `pytest-asyncio` (>=0.23.0)
- Config: `pytest.ini`

**Assertion Library:**
- Python standard `assert` statements enriched by pytest introspection

**Run Commands:**
```bash
pytest                                # Run all default unit tests (offline safe)
pytest -v                             # Verbose output with individual test names
pytest tests/test_chat.py -v          # Run chat & health endpoint tests only
pytest tests/test_pc_tts_client.py -v # Run PC TTS client unit tests
pytest -m lan                         # Run LAN integration tests (requires active PC service)
pytest --cov=backend tests/           # Generate code coverage report (if pytest-cov installed)
```

## Test File Organization

**Location:**
- Dedicated `tests/` directory at the project root: `tests/`
- PC-specific benchmark and provider tests located in `Naira-TTS-Server/` (`test_rvc.py`, `test_tts.py`)

**Naming:**
- Files: `test_<module_name>.py` (e.g. `test_chat.py`, `test_pc_tts_client.py`, `test_models.py`)
- Test functions: `test_<behavior_or_scenario>()` (e.g. `test_health_check()`, `test_synthesize_success()`)
- Test classes (optional grouping): `Test<Component>` (e.g. `TestNairaPCTTSClient`)

**Structure:**
```
tests/
├── conftest.py               # Shared global fixtures and test environment setup
├── test_chat.py              # FastAPI endpoints, health check, memory reset
├── test_pc_tts_client.py     # PC TTS LAN client unit tests and error handling
├── test_models.py            # SQLite database models verification
├── test_9router.py           # 9Router proxy integration check
├── test_qwen3vl.py           # Vision client tests
├── debug_chatterbox.py       # Standalone GPU Chatterbox sanity test
└── quick_test.py             # Rapid CLI test runner
```

## Test Structure

**Suite Organization:**
```python
import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)

def test_health_check():
    """Test endpoint /health must return status ok."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "service" in data

@pytest.mark.asyncio
async def test_chat_rest_with_mock_llm():
    """Test POST /api/chat with mocked LLM response."""
    mock_llm = {
        "reply": "Halo! Ada apa nih?",
        "emotion": "playful",
        "tool": None,
    }
    with patch("backend.api.chat.generate_response", new_callable=AsyncMock) as mock_gen:
        mock_gen.return_value = mock_llm
        response = client.post("/api/chat", json={"text": "Halo Naira"})
        assert response.status_code == 200
        data = response.json()
        assert data["reply"] == "Halo! Ada apa nih?"
        assert data["emotion"] == "playful"
```

## Mocking

**Framework:**
- `unittest.mock` standard library (`AsyncMock`, `MagicMock`, `patch`)

**Patterns:**
- Mocking external HTTP requests (`httpx.AsyncClient.post`)
- Mocking hardware-dependent services (GPU TTS engines, live VTube Studio WebSocket)
- Mocking LLM API endpoints to prevent token consumption and rate limits during test runs

```python
@pytest.fixture
def mock_httpx_client():
    """Mock HTTP client returning synthetic audio bytes."""
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = b"RIFF....WAVEfmt ...."
        mock_post.return_value = mock_response
        yield mock_post
```

**What to Mock:**
- Remote cloud LLM API calls (Claude, Groq, OpenRouter)
- Remote PC TTS synthesis endpoints when running tests locally on laptop
- VTube Studio WebSocket connections (port 8001)
- Windows Win32 window APIs when running tests in headless or non-Windows environments

**What NOT to Mock:**
- Pydantic schema validation logic
- Emotion state parameter lookup tables (`backend/emotion/emotion_engine.py`)
- Response parser string extraction logic (`backend/ai/response_parser.py`)
- SQLite database transactions in integration suites (use in-memory SQLite instead)

## Fixtures and Factories

**Test Data:**
- Mock settings factory (`_make_settings()`) in `tests/test_pc_tts_client.py` generating dummy configuration instances with custom base URLs and timeout settings.
- Temporary directories via `tempfile.TemporaryDirectory()` for verifying audio file saving without polluting production `data/audio_temp/`.

**Location:**
- Shared fixtures placed in `conftest.py`
- Test-specific mock factories placed at the top of individual test files

## Coverage

**Requirements:**
- Core API routes (`/health`, `/api/chat`, `/api/memory/summary`) and client adapters must maintain working tests.
- Offline execution must pass without requiring internet access or active GPU hardware.

**View Coverage:**
```bash
pytest --cov=backend --cov-report=term-missing tests/
```

## Test Types

**Unit Tests:**
- Validate discrete component behavior: response parsing, emotion calculations, Pydantic model serialization, attention cooldown timers.

**Integration Tests:**
- Test interactions between modules: `process_user_input()` integrating short-term memory, user profile extraction, and SQLite database storage.

**E2E / Hardware Tests:**
- Marked with `@pytest.mark.lan` or `@pytest.mark.requires_pc`: verify full LAN round-trip from laptop client to PC RTX 5060 TTS server and back.

## Common Patterns

**Async Testing:**
```python
@pytest.mark.asyncio
async def test_async_synthesis():
    client = NairaPCTTSClient(base_url="http://127.0.0.1:8765")
    result = await client.synthesize("test", emotion="neutral")
    assert result is not None
```

**Error Testing:**
```python
@pytest.mark.asyncio
async def test_timeout_fallback():
    with patch("httpx.AsyncClient.post", side_effect=httpx.TimeoutException("timeout")):
        client = NairaPCTTSClient(base_url="http://127.0.0.1:8765")
        # Ensure client raises or handles gracefully
        with pytest.raises(TimeoutError):
            await client.synthesize("test")
```

---

*Testing analysis: 2026-10-17*
