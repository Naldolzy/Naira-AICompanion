# External Integrations

**Analysis Date:** 2026-10-17

## APIs & External Services

**LLM Providers:**
- **Anthropic Claude API:**
  - Purpose: High-reasoning cloud conversation and roleplay
  - Endpoint: `https://api.anthropic.com/v1/messages`
  - Client: `httpx.AsyncClient` in `backend/ai/llm_client.py`
  - Auth: `LLM_API_KEY` (`x-api-key` header)
- **OpenAI / Groq API:**
  - Purpose: Cloud high-speed chat completion (e.g. `qwen/qwen3.8-27b`, `gpt-4o`)
  - Endpoint: `https://api.groq.com/openai/v1` or custom `LLM_BASE_URL`
  - Client: `httpx.AsyncClient` in `backend/ai/llm_client.py`
  - Auth: `LLM_API_KEY` (`Bearer` token)
- **Google Gemini API:**
  - Purpose: Multimodal text and screen vision analysis (`gemini-2.0-flash`, `gemini-1.5-flash`)
  - Endpoint: `https://generativelanguage.googleapis.com/v1/models/{model}:generateContent`
  - Client: `httpx.AsyncClient` in `backend/ai/llm_client.py` and `backend/ai/vision_client.py`
  - Auth: `GEMINI_API_KEY` (query parameter `key=`)
- **OpenRouter API:**
  - Purpose: Unified multi-provider gateway for chat and vision models (`llama-3.3-70b`, `qwen2.5-vl-72b`)
  - Endpoint: `https://openrouter.ai/api/v1/chat/completions`
  - Client: `httpx.AsyncClient` in `backend/ai/llm_client.py`
  - Auth: `OPENROUTER_API_KEY` (`Bearer` token)
- **9Router Local Gateway:**
  - Purpose: Local model aggregator with combo fallback, round-robin, and format auto-switch
  - Endpoint: `http://localhost:20128/v1/chat/completions`
  - Client: `httpx.AsyncClient` in `backend/ai/llm_client.py`
  - Auth: `NINEROUTER_API_KEY` (`Bearer` token)
- **Ollama Local API:**
  - Purpose: Fully offline local LLM inference on localhost
  - Endpoint: `http://localhost:11434/api/chat`
  - Client: `httpx.AsyncClient` in `backend/ai/llm_client.py` and `backend/ai/vision_client.py`
  - Auth: None (local loopback)

**Voice & Audio Services:**
- **Naira PC TTS Service (LAN):**
  - Purpose: Dedicated GPU-accelerated voice pipeline (RVC v2 + F5-TTS) running on desktop PC (RTX 5060)
  - Endpoint: `http://<PC_IP>:8765/v1/tts`
  - Client: `backend/voice/naira_pc_tts.py`
  - Auth: `NAIRA_TTS_API_TOKEN` (optional Bearer token)
- **F5-TTS Worker Microservice:**
  - Purpose: In-process GPU model server for Indonesian zero-shot voice synthesis
  - Endpoint: `http://127.0.0.1:8766/synthesize` and `/v1/audio/speech`
  - Client: `Naira-TTS-Server/app/providers/rvc_provider.py`
  - Auth: None (local loopback port 8766)
- **9Router TTS API:**
  - Purpose: OpenAI-compatible speech endpoint routing to Fish Audio, ElevenLabs, or NVIDIA NIM
  - Endpoint: `http://localhost:20128/v1/audio/speech`
  - Client: `backend/voice/tts.py`
  - Auth: `NINEROUTER_API_KEY`
- **Edge TTS (Microsoft Azure Neural TTS):**
  - Purpose: Free, ultra-fast online voice synthesis (`id-ID-GadisNeural`)
  - Client: Python `edge_tts` library WebSocket stream
  - Auth: Public Microsoft Speech token negotiation handled automatically
- **ElevenLabs API:**
  - Purpose: Cloud voice cloning (disabled automatically on 402 payment status)
  - Endpoint: `https://api.elevenlabs.io/v1/text-to-speech/{voice_id}`
  - Auth: `ELEVENLABS_API_KEY` (`xi-api-key` header)

**Live2D & Virtual Avatar:**
- **VTube Studio API:**
  - Purpose: Real-time Live2D avatar parameter injection, lip-sync, expression tracking, mouse follow
  - Endpoint: `ws://localhost:8001`
  - Client: `frontend-live2d/vts_bridge.py` (`VTSBridge` class)
  - Auth: Token handshake stored locally in `data/.vts_token`

## Data Storage

**Databases:**
- **SQLite 3:**
  - Connection: Embedded file path via `SQLITE_DB_PATH` (default: `data/naira.db`)
  - Client: SQLAlchemy 2.0 ORM (`backend/database/db.py`, `backend/database/models.py`)
  - Tables: `chat_sessions`, `chat_messages`, `user_profiles`, `memory_facts`
- **ChromaDB Vector Store:**
  - Connection: Persistent local directory via `VECTOR_DB_PATH` (default: `data/vector_store/`)
  - Client: `chromadb.PersistentClient` in `backend/memory/long_term.py`
  - Collection: `naira_user_memory` with default sentence transformer embeddings

**File Storage:**
- Local filesystem only:
  - Audio cache / temporary files: `data/audio_temp/` (served statically at `/audio`)
  - User profile attributes: `data/user_profile.json` (`backend/memory/user_profile.py`)
  - Live2D model assets: `C:\Program Files (x86)\Steam\steamapps\common\VTube Studio\...\pachan 2.0` (served at `/live2d-model`)
  - F5 reference audio: `models/tts/voice_refs/` (`neutral.wav`, `playful.wav`, etc.)

**Caching:**
- In-memory system prompt caching (`backend/ai/llm_client.py`)
- In-memory short-term turn window (`backend/memory/short_term.py`)
- In-memory perception world state (`backend/perception/world_state.py`)
- In-memory TTS engine singleton (`backend/voice/tts.py`)

## Authentication & Identity

**Auth Provider:**
- Custom / Local application boundary
  - Local single-user companion model; no public user signup
  - VTube Studio API authentication uses token authorization protocol (`AuthenticationRequest` / `AuthenticationTokenRequest`) saved in `data/.vts_token`
  - Optional pre-shared secret token for LAN PC TTS service (`NAIRA_TTS_API_TOKEN`)

## Monitoring & Observability

**Error Tracking:**
- None external (Sentry not attached)
- Local Python standard logging and tracebacks printed to console / terminal

**Logs:**
- Standard output (`print()` / `logging.getLogger(__name__)`)
- Diagnostics endpoints: `GET /health`, `GET /api/vts/diagnostics`, `GET /api/perception/status`, `GET /api/naira/inner-state`

## CI/CD & Deployment

**Hosting:**
- Self-hosted / Local desktop execution
- Multi-process layout on Windows:
  1. Main Backend + Web UI (`start_naira.bat` on port 8000)
  2. TTS Server + F5-Worker on PC RTX 5060 (`start-all-services.bat` on ports 8765 & 8766)
  3. VTube Studio desktop application (port 8001)

**CI Pipeline:**
- None configured in repository (development and verification run via pytest locally)

## Environment Configuration

**Required env vars:**
- `LLM_PROVIDER`: Selected LLM back-end (`cloud`, `local`, `9router`, `openrouter`)
- `LLM_API_KEY`: API key for primary cloud provider (Groq/Claude/OpenAI)
- `LLM_MODEL`: Model name (e.g. `qwen/qwen3.8-27b`)
- `NAIRA_TTS_ENABLED`: Flag to enable LAN PC TTS (`true`/`false`)
- `NAIRA_TTS_BASE_URL`: IP address and port of PC TTS server (e.g. `http://192.168.1.50:8765`)
- `SQLITE_DB_PATH`: Path to SQLite database (`./data/naira.db`)
- `VECTOR_DB_PATH`: Path to ChromaDB store (`./data/vector_store/`)

**Secrets location:**
- Stored exclusively in `.env` (in root directory) and `Naira-TTS-Server/.env`
- Both `.env` files are strictly excluded in `.gitignore`

## Webhooks & Callbacks

**Incoming:**
- `GET /health` - System health check endpoint
- `POST /api/chat` - REST conversational turn
- `POST /api/stt` - Audio upload for transcription
- `POST /api/naira/idle` - Spontaneous idle thoughts trigger
- `POST /api/naira/react-screen` - Screen capture reaction trigger
- `POST /api/vision/camera` - Webcam visual perception trigger
- `POST /api/perception/toggle` - Autonomous perception loop control
- `POST /v1/tts` - PC TTS speech synthesis endpoint
- `POST /synthesize` - F5 worker synthesis endpoint

**Outgoing:**
- WebSocket broadcast to browser client (`ws://localhost:8000/ws/chat`) with events: `user_speech`, `naira_reply`, `naira_proactive_speech`, `emotion_change`, `vts_mouse`
- WebSocket client connection to VTube Studio (`ws://localhost:8001`) with events: `InjectParameterDataRequest`, `ParameterCreationRequest`, `HotkeyTriggerRequest`
- Outgoing tool execution: System browser navigation to YouTube, Spotify, and search engines (`backend/tools/browser_tools.py`)

---

*Integration audit: 2026-10-17*
