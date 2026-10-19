# Codebase Structure

**Analysis Date:** 2026-10-17

## Directory Layout

```
naira-ai-companion/
├── .agents/                    # GSD workflows, agent specifications, and customization skills
├── .env                        # Local environment variables and secrets (not committed)
├── .env.example                # Example environment template
├── .gitignore                  # Git exclusion rules
├── .planning/                  # Project planning artifacts, specs, and codebase maps
│   └── codebase/               # Structured codebase documentation
├── AGENTS.md                   # Persistent project memory and architectural directive log
├── NAIRA_AI_*.md               # Core character, perception, and architectural specifications
├── README.md                   # Main project overview and setup instructions
├── requirements.txt            # Main Python dependencies for laptop/dev environment
├── start_naira.bat             # 1-click startup script for FastAPI backend on Windows
├── start_naira_stable.bat      # Stable startup script with selective reload directories
├── pytest.ini                  # Pytest configuration and test runner settings
├── backend/                    # Core Python application package
│   ├── ai/                     # LLM clients, system prompts, parsers, fact extraction
│   ├── api/                    # FastAPI route handlers (chat, vision, memory, vts)
│   ├── database/               # SQLAlchemy models and SQLite connection sessions
│   ├── emotion/                # Emotion engine, Live2D parameter maps, inner state
│   ├── memory/                 # Short-term sliding window, ChromaDB vector store, user profile
│   ├── perception/             # Autonomous window watcher, screen capture, event gating
│   ├── tools/                  # Safe allowlisted OS and browser tool executions
│   ├── voice/                  # STT (faster-whisper), TTS fallback cascade, PC LAN client
│   ├── config.py               # Pydantic/dataclass environment settings loader
│   └── main.py                 # FastAPI application root, lifespan, and static file mounts
├── frontend-live2d/            # User-facing presentation layer and avatar bridges
│   ├── chat_ui.html            # Single-page Web Chat UI with PixiJS Live2D avatar
│   └── vts_bridge.py           # VTube Studio WebSocket protocol bridge & physics engine
├── Naira-TTS-Server/           # Dedicated PC TTS service (RTX 5060 GPU deployment)
│   ├── app/                    # TTS FastAPI application, schemas, and RVC v2 provider
│   ├── f5-worker/              # Isolated F5-TTS Indonesian fine-tune microservice (:8766)
│   ├── runtime/                # Local runtime binaries or links
│   ├── voices/                 # Voice checkpoints and reference audio files
│   ├── requirements.txt        # PC-specific PyTorch CUDA and RVC dependencies
│   ├── start-all-services.bat  # 1-click launcher for both TTS server and F5 worker
│   └── test_*.py               # PC-side benchmark and provider test scripts
├── data/                       # Local persistent state, databases, and temporary audio
│   ├── naira.db                # SQLite database (sessions, messages, profile facts)
│   ├── user_profile.json       # User profile key-value attributes
│   ├── .vts_token              # Cached VTube Studio API authorization token
│   ├── vector_store/           # ChromaDB persistent vector database files
│   └── audio_temp/             # Temporary synthesized WAV/MP3 files (git-ignored)
├── docs/                       # Developer guides, manuals, and diagnostic logs
├── models/                     # Local models and reference caches
│   └── tts/                    # TTS voice references and model caches
├── scripts/                    # Maintenance, setup, and memory backup CLI scripts
└── tests/                      # Unit tests, integration tests, and provider mocks
```

## Directory Purposes

**`backend/`:**
- Purpose: Core application server logic, cognitive brain, and sensory loops
- Contains: Python modules organized by functional domain
- Key files: `backend/main.py`, `backend/config.py`, `backend/api/chat.py`

**`backend/ai/`:**
- Purpose: LLM connectivity, prompt assembly, and response sanitization
- Contains: Cloud API clients, local Ollama wrappers, prompt templates, JSON parsers
- Key files: `backend/ai/llm_client.py`, `backend/ai/response_parser.py`, `backend/ai/prompt_templates/personality.md`

**`backend/perception/`:**
- Purpose: Autonomous real-world and desktop activity tracking
- Contains: Window title inspect loops, screen grabbers, event detectors, attention throttles
- Key files: `backend/perception/perception_loop.py`, `backend/perception/window_watcher.py`, `backend/perception/attention_manager.py`

**`backend/voice/`:**
- Purpose: Speech-to-text recognition and text-to-speech audio generation
- Contains: Faster-Whisper wrapper, TTS priority engine, LAN PC TTS client
- Key files: `backend/voice/tts.py`, `backend/voice/stt.py`, `backend/voice/naira_pc_tts.py`

**`frontend-live2d/`:**
- Purpose: Visual user interface and avatar animation integration
- Contains: Single-page web chat application, WebSocket handler, VTube Studio bridge
- Key files: `frontend-live2d/chat_ui.html`, `frontend-live2d/vts_bridge.py`

**`Naira-TTS-Server/`:**
- Purpose: Standalone GPU audio microservice deployed on desktop PC with RTX 5060
- Contains: RVC v2 audio conversion pipeline and F5-TTS worker service
- Key files: `Naira-TTS-Server/app/main.py`, `Naira-TTS-Server/app/providers/rvc_provider.py`, `Naira-TTS-Server/f5-worker/f5_service.py`

**`data/`:**
- Purpose: Runtime databases, memory caches, and temporary generated assets
- Contains: SQLite database, Chroma vector files, profile JSON, auth tokens, audio outputs
- Key files: `data/naira.db`, `data/user_profile.json`, `data/.vts_token`

**`tests/`:**
- Purpose: Automated verification of endpoints, memory, providers, and clients
- Contains: Pytest test suites and integration test harnesses
- Key files: `tests/test_chat.py`, `tests/test_pc_tts_client.py`, `tests/quick_test.py`

## Key File Locations

**Entry Points:**
- `backend/main.py`: Main FastAPI application server (`app = FastAPI(...)`)
- `Naira-TTS-Server/app/main.py`: PC TTS API service (`app = FastAPI(...)`)
- `Naira-TTS-Server/f5-worker/f5_service.py`: PC F5-TTS worker service (`app = FastAPI(...)`)
- `frontend-live2d/chat_ui.html`: Client Web Chat UI

**Configuration:**
- `backend/config.py`: Central backend settings object reading from `.env`
- `Naira-TTS-Server/.env`: PC server environment configuration
- `pytest.ini`: Test discovery settings and markers

**Core Logic:**
- `backend/api/chat.py`: Main conversation orchestration (`process_user_input`)
- `backend/ai/llm_client.py`: Multi-provider LLM caller (`generate_response`)
- `backend/perception/perception_loop.py`: 3-second autonomous background sensory loop
- `frontend-live2d/vts_bridge.py`: 30fps spring physics and Live2D parameter animator

**Testing:**
- `tests/test_chat.py`: End-to-end chat endpoint and health check tests
- `tests/test_pc_tts_client.py`: Unit and LAN integration tests for PC TTS client

## Naming Conventions

**Files:**
- Python modules: lowercase `snake_case.py` (e.g. `llm_client.py`, `window_watcher.py`)
- Batch scripts: lowercase with dashes or underscores (e.g. `start_naira.bat`, `start-all-services.bat`)
- Markdown documentation: UPPERCASE for specifications (e.g. `AGENTS.md`, `STACK.md`), lowercase for notes (e.g. `README.md`)

**Directories:**
- Python packages: lowercase `snake_case` or single words (e.g. `ai`, `api`, `perception`, `voice`)
- Subprojects: hyphenated or PascalCase (e.g. `frontend-live2d`, `Naira-TTS-Server`, `f5-worker`)

## Where to Add New Code

**New Feature (e.g. new companion sensory input or integration):**
- Primary logic: Create a new module inside `backend/perception/` (if sensory) or `backend/ai/` (if reasoning)
- API Exposure: Register new endpoints in `backend/api/` or attach to `chat.py`
- Tests: Add corresponding test suite in `tests/test_<feature>.py`

**New Tool / Action (e.g. new desktop automation command):**
- Implementation: Add function in `backend/tools/browser_tools.py` decorated with `@tool`
- Allowlist: Register tool definition and argument schema in `backend/tools/__init__.py`

**New Voice Engine:**
- Laptop adapter: Add provider class or method in `backend/voice/tts.py` and update fallback chain
- PC GPU engine: Add provider implementation in `Naira-TTS-Server/app/providers/` inheriting from `BaseTTSProvider`

**Utilities & Helpers:**
- Shared audio helpers: `backend/voice/`
- Data manipulation helpers: `backend/database/` or `backend/memory/`

## Special Directories

**`data/audio_temp/`:**
- Purpose: Ephemeral WAV/MP3 files produced during speech synthesis
- Generated: Yes
- Committed: No (explicitly excluded in `.gitignore`)

**`data/vector_store/`:**
- Purpose: ChromaDB persistent vector database containing long-term memory embeddings
- Generated: Yes
- Committed: Yes (explicitly tracked in git for portability across machines)

**`data/naira.db` & `data/user_profile.json`:**
- Purpose: SQLite conversation history and user knowledge profile
- Generated: Yes
- Committed: Yes (explicitly tracked in git so memory migrates with the repo)

---

*Structure analysis: 2026-10-17*
