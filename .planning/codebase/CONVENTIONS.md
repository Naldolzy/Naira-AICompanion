# Coding Conventions

**Analysis Date:** 2026-10-17

## Naming Patterns

**Files:**
- Lowercase `snake_case.py` across all Python source modules: `llm_client.py`, `emotion_engine.py`, `vts_bridge.py`, `rvc_provider.py`
- Test files prefixed with `test_`: `test_chat.py`, `test_pc_tts_client.py`
- Markdown guides in UPPERCASE: `AGENTS.md`, `README.md`, `STACK.md`

**Functions:**
- Lowercase `snake_case` for functions and methods: `generate_response()`, `process_user_input()`, `inject_parameter_data()`
- Internal / private helper functions prefixed with a leading underscore: `_extract_json_balanced()`, `_save_chat_turn_to_db()`, `_build_result()`
- Asynchronous functions explicitly named as active verbs: `synthesize()`, `transcribe_bytes()`, `animate_speaking()`

**Variables:**
- Lowercase `snake_case` for local and instance variables: `reply_text`, `audio_path`, `speak_duration`, `live2d_params`
- Module-level constants and singletons in UPPERCASE: `ROOT_DIR`, `VTS_API_URL`, `EDGE_TTS_VOICE`, `EMOTION_EXAGGERATION`
- Private module singletons prefixed with underscore: `_world_state`, `_SYSTEM_PROMPT_CACHE`, `_AUTH_TOKEN`

**Types:**
- Classes, Pydantic models, and SQLAlchemy ORM entities in `PascalCase`: `Settings`, `ChatRequest`, `ChatResponse`, `ChatSession`, `ChatMessage`, `VTSBridge`, `AttentionManager`
- Typed dictionary representations and enums: `Dict[str, Any]` or `dict[str, float]` using modern Python 3.10+ union syntax (`str | None`)

## Code Style

**Formatting:**
- PEP 8 standard formatting across Python files (4 spaces indentation, no tabs)
- Modern type annotations (`from __future__ import annotations`, `list[dict]`, `Optional[str]`)
- Explicit keyword arguments in critical library calls (`encoding="utf-8"`, `timeout=...`)

**Linting:**
- Flake8 / Ruff compatible conventions (`# noqa: F401` used for required dynamic side-effect imports)
- No unused variables left in critical loops; dead code marked or removed cleanly

## Import Organization

**Order:**
1. Standard library modules (`os`, `sys`, `time`, `json`, `asyncio`, `math`, `pathlib.Path`, `typing`)
2. Third-party packages (`fastapi`, `pydantic`, `httpx`, `sqlalchemy`, `websockets`, `edge_tts`, `chromadb`)
3. Internal application packages (`from backend.config import settings`, `from backend.database.db import get_db_session`)
4. Lazy / conditional imports wrapped in `try...except ImportError` blocks with boolean availability flags (`_VTS_AVAILABLE`, `_PERCEPTION_AVAILABLE`)

**Path Aliases:**
- Absolute package imports starting from project root: `from backend.api.chat import ...`
- Project root path dynamically inserted at entry points: `sys.path.insert(0, str(ROOT_DIR))` in `backend/main.py` and test runners

## Error Handling

**Patterns:**
- **Graceful Degradation:** External API failures must never cause unhandled 500 errors to propagate to the user.
- **Hierarchical Fallbacks:** If a primary provider fails (e.g. PC TTS service unreachable), log a warning and fall back immediately to the next available provider (9Router -> Edge-TTS -> gTTS).
- **In-Character Error Replies:** Catch HTTP 429 rate limits and return natural in-character excuses (`"eh bentar deh, gw lagi overload nih"`) rather than raw JSON error dumps.
- **Resource Cleanup in Finally Blocks:** Background concurrency flags (e.g. `set_llm_busy(False)`) must always be released in `try...finally` constructs to prevent deadlocks.

```python
try:
    set_llm_busy(True)
    result = await generate_response(llm_messages)
except (ConnectionError, TimeoutError) as llm_err:
    if "429" in str(llm_err):
        return {"reply": "bentar ya, lagi overload!", "emotion": "pouty"}
    raise
finally:
    set_llm_busy(False)
```

## Logging

**Framework:**
- Built-in `logging.getLogger(__name__)` combined with formatted `print()` statements for immediate interactive console visibility.

**Patterns:**
- Prefix log statements with functional tags in square brackets:
  - `[Startup]`: Initialization events
  - `[Chat]`: Conversation request handling
  - `[TTS]`: Audio synthesis progress and fallback notices
  - `[VTSBridge]`: Live2D parameter injection and WebSocket status
  - `[Perception]`: Autonomous event detections and world state changes
  - `[Tool]`: Tool execution results

## Comments

**When to Comment:**
- Use top-level module docstrings describing file responsibilities, endpoints, and CLI run commands.
- Document hardware-specific requirements, port assignments, and migration notes.
- Document mathematical physics algorithms (e.g. critically damped spring formulas in `vts_bridge.py`).

**Docstrings:**
- Triple-quoted docstrings on all public functions, classes, and FastAPI endpoints.
- Fast-reading Indonesian language notes for character personality constraints and operational steps.

## Function Design

**Size:**
- Single-responsibility functions kept under ~50 lines where feasible.
- Long multi-stage pipelines broken into discrete helpers (e.g. `_build_result`, `_extract_json_balanced`).

**Parameters:**
- Explicit parameter types with sensible defaults: `def synthesize(text: str, emotion: str = "neutral") -> Optional[str]`
- Optional arguments placed last.

**Return Values:**
- Structured dictionaries or typed Pydantic models for API responses.
- Explicit `None` returns on failure rather than raising unhandled exceptions in non-critical pathways.

## Module Design

**Exports:**
- Explicit helper getters (`get_tts()`, `get_stt()`, `get_emotion_engine()`, `get_vts_bridge()`) returning cached singleton instances.
- Routers exposed as `router = APIRouter()` in API modules and mounted in `backend/main.py`.

**Barrel Files:**
- `__init__.py` in packages exposes clean surface functions while encapsulating internal helper modules (e.g. `backend/tools/__init__.py`).

---

*Convention analysis: 2026-10-17*
