# Technology Stack

**Analysis Date:** 2026-10-17

## Languages

**Primary:**
- Python 3.10 / 3.11+ - Core backend service (`backend/`), TTS service & worker (`Naira-TTS-Server/`), memory & perception logic, automation scripts (`scripts/`)
- JavaScript (ES6+ / Vanilla JS) - Frontend client application (`frontend-live2d/chat_ui.html`), PixiJS Live2D display, Web Audio API lip-sync pipeline, WebSocket client

**Secondary:**
- HTML5 / CSS3 - Web Chat UI (`frontend-live2d/chat_ui.html`), custom UI styling (Soft Ice × Midnight theme, CSS grid/flexbox, animations)
- Batch Script (.bat) - Windows automation and service startup launchers (`start_naira.bat`, `start_naira_stable.bat`, `Naira-TTS-Server/start-all-services.bat`, `scripts/setup.bat`)
- Markdown / JSON - Specifications, configuration schemas, agent prompt engineering (`NAIRA_AI_PERSONALITY_BIBLE.md`, `backend/ai/prompt_templates/personality.md`, `data/user_profile.json`)

## Runtime

**Environment:**
- Python 3.10+ virtual environments (`venv/` on laptop development machine; dual isolated venvs on target PC: `D:\AI\F5-TTS\.venv` for F5-TTS Worker and `D:\AI\Naira-RVC\.venv` for RVC v2 voice conversion)
- Node.js runtime (for GSD orchestrator tools in `.agents/gsd-core/bin/gsd-tools.cjs`)
- Browser runtime (Chromium / Firefox / Edge supporting WebSockets, Web Audio API, WebGL, Canvas for Pixi.js Live2D rendering)

**Package Manager:**
- pip (Python Package Installer)
- Lockfile: `requirements.txt` present in root (`requirements.txt`) and PC TTS server (`Naira-TTS-Server/requirements.txt`)

## Frameworks

**Core:**
- FastAPI (>=0.111.0) - High-performance async ASGI web framework for REST API and WebSocket communication (`backend/main.py`, `Naira-TTS-Server/app/main.py`, `Naira-TTS-Server/f5-worker/f5_service.py`)
- Uvicorn (>=0.30.0 with standard extras) - High-throughput ASGI server runner
- WebSockets (>=12.0) - Real-time full-duplex communication between browser, backend, and VTube Studio API (`backend/api/chat.py`, `frontend-live2d/vts_bridge.py`)

**Testing:**
- Pytest (>=8.0.0) - Test runner and test discovery (`pytest.ini`, `tests/`)
- pytest-asyncio (>=0.23.0) - Native asynchronous fixture and test support

**Build/Dev:**
- Python standard tooling (virtualenv, pip, setuptools)
- Windows PowerShell / CMD batch automation scripts

## Key Dependencies

**Critical:**
- `fastapi` & `uvicorn` (>=0.111.0, >=0.30.0) - Powers primary HTTP REST endpoints and WebSocket channels (`backend/main.py`)
- `httpx` (>=0.27.0) - Asynchronous HTTP client powering LLM providers (Anthropic Claude, OpenAI, Google Gemini, Ollama, OpenRouter, 9Router) and LAN TTS client (`backend/ai/llm_client.py`, `backend/voice/naira_pc_tts.py`)
- `pydantic` (>=2.7.0) - Data validation and settings serialization (`backend/config.py`, `backend/api/chat.py`, `Naira-TTS-Server/app/schemas.py`)
- `sqlalchemy` (>=2.0.0) - Database ORM for chat session management and message logging (`backend/database/models.py`, `backend/database/db.py`)
- `chromadb` (>=0.5.0) - Local vector database for semantic long-term memory retrieval (`backend/memory/long_term.py`)
- `faster-whisper` (>=1.0.0) - Fast speech-to-text transcription engine on CPU/GPU (`backend/voice/stt.py`)
- `edge-tts` (>=6.1.9) - Fallback high-quality neural voice synthesizer (`backend/voice/tts.py`, `Naira-TTS-Server/app/providers/rvc_provider.py`)
- `f5-tts` (>=1.1.22) - Neural zero-shot voice cloning with Indonesian fine-tune model (`models/tts/f5tts_cache/`, `Naira-TTS-Server/f5-worker/f5_service.py`)
- `torch` & `torchaudio` (CUDA 12.1/12.6 on RTX 5060) - Deep learning tensor operations for RVC v2 and F5-TTS inference
- `soundfile`, `scipy`, `numpy` - Digital signal processing, audio resampling, and amplitude analysis for lip-sync (`backend/voice/tts.py`, `Naira-TTS-Server/app/providers/rvc_provider.py`)
- `pywin32` (>=306) & `psutil` (>=5.9.0) - Windows OS inspection and active window watching for the perception layer (`backend/perception/window_watcher.py`)
- `mss` (>=9.0.0) & `Pillow` (>=10.0.0) - Screen capture and image manipulation for visual awareness (`backend/perception/screen_capture.py`)
- `pixi.js` & `pixi-live2d-display` (CDN loaded) - In-browser WebGL rendering of Live2D Cubism models (`frontend-live2d/chat_ui.html`)

**Infrastructure:**
- `python-dotenv` (>=1.0.0) - Environment variable loading from `.env` files (`backend/config.py`)
- `sqlite3` (Python standard library) - Embedded relational persistence (`backend/database/db.py`)

## Configuration

**Environment:**
- Centralized configuration via `backend/config.py` using `Settings` class reading from `.env`
- PC TTS server configuration via `Naira-TTS-Server/app/config.py` reading from `Naira-TTS-Server/.env`
- Key settings include:
  - `LLM_PROVIDER`: `cloud` | `local` | `9router` | `openrouter`
  - `LLM_MODEL`: Selected model identifier (e.g. `qwen/qwen3.8-27b`, `claude-sonnet-4-5`, `llama-3.3-70b`)
  - `NAIRA_TTS_ENABLED`: LAN PC TTS switch (`true`/`false`)
  - `NAIRA_TTS_BASE_URL`: LAN address for PC service (e.g. `http://192.168.1.50:8765`)
  - `TTS_PRIORITY`: Configurable fallback ordering (`9router`, `chatterbox`, `f5tts`, `edge_tts`, `gtts`, `pyttsx3`)
  - `SQLITE_DB_PATH`: Location of database file (`data/naira.db`)
  - `VECTOR_DB_PATH`: Storage directory for Chroma vector store (`data/vector_store/`)
  - `PERCEPTION_SESSION_LIMIT`, `PERCEPTION_MIN_SPEAK_INTERVAL`, `PERCEPTION_EVENT_COOLDOWN`: Perception layer gating

**Build:**
- No complex compilation step required for Python backend; runs directly via Python runtime
- Batch launchers configure environment and PATH (injecting FFmpeg binary paths like `D:\Coding\tools\ffmpeg\bin`)

## Platform Requirements

**Development:**
- Laptop: AMD Ryzen 5 6600H, AMD Radeon 660M iGPU, 16GB RAM, Windows 11
- Execution mode: Cloud LLM API (Groq/OpenRouter/Claude/9Router), faster-whisper CPU, Edge-TTS fallback, VTube Studio integration

**Production:**
- Target PC: AMD Ryzen 5 3400G, NVIDIA GeForce RTX 5060 8GB VRAM (CUDA 12.1+), 12GB RAM, Windows 10/11
- Execution mode: Dual-machine or local cluster, CUDA-accelerated F5-TTS Indo fine-tuned worker (port 8766), RVC v2 pipeline (port 8765), VTube Studio Live2D model, Ollama / llama.cpp local quantized LLM

---

*Stack analysis: 2026-10-17*
