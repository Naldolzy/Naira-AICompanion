<!-- refreshed: 2026-10-17 -->
# Architecture

**Analysis Date:** 2026-10-17

## System Overview

```text
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                                   CLIENT INTERFACES                                    │
├─────────────────────────────────────────┬──────────────────────────────────────────────┤
│  Browser Web Chat UI (`chat_ui.html`)   │   VTube Studio Desktop (`vts_bridge.py`)     │
│  - Pixi.js Live2D rendering             │   - Custom Param Injection (30fps)           │
│  - Web Audio API lip sync               │   - Idle animation loop (breathe, blink)     │
│  - WebSocket full-duplex client         │   - System mouse gaze tracking               │
└────────────────────┬────────────────────┴──────────────────────┬───────────────────────┘
                     │ WebSocket / HTTP                          │ WebSocket ws://8001
                     ▼                                           ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                              FASTAPI BACKEND (`main.py`)                               │
├────────────────────┬────────────────────┬──────────────────────┬───────────────────────┤
│ API Routers        │ Perception Layer   │ Emotion & Behavior   │ Memory Subsystem      │
│ `backend/api/`     │ `backend/`         │ `backend/emotion/`   │ `backend/memory/`     │
│ - chat.py          │  perception/       │ - emotion_engine.py  │ - short_term.py       │
│ - vision_camera.py │ - window_watcher   │ - inner_state.py     │ - long_term.py (Chroma│
│                    │ - screen_capture   │ - behavior_state.py  │ - user_profile.py     │
│                    │ - event_detector   │                      │                       │
│                    │ - attention_mgr    │                      │                       │
└─────────┬──────────┴─────────┬──────────┴───────────┬──────────┴───────────┬───────────┘
          │                    │                      │                      │
          ▼                    ▼                      ▼                      ▼
┌────────────────────────────────────────┐  ┌────────────────────────────────────────────┐
│      AI REASONING & TOOL EXECUTION     │  │       VOICE SYNTHESIS & RECOGNITION        │
│ `backend/ai/`                          │  │ `backend/voice/`                           │
│ - llm_client.py (Cloud/Ollama/9Router) │  │ - stt.py (faster-whisper)                  │
│ - response_parser.py (JSON / XML)      │  │ - tts.py (fallback cascade)                │
│ - fact_extractor.py                    │  │ - naira_pc_tts.py (LAN client)             │
│ `backend/tools/`                       │  └──────────────────────┬─────────────────────┘
│ - browser_tools.py (YouTube/Spotify)   │                         │ HTTP LAN (:8765)
└────────────────────────────────────────┘                         ▼
                                            ┌────────────────────────────────────────────┐
                                            │ NAIRA TTS SERVER on PC RTX 5060            │
                                            │ `Naira-TTS-Server/app/`                    │
                                            │ - rvc_provider.py (RVC v2 CUDA)            │
                                            │ - f5_service.py (:8766 F5-TTS Indo Worker) │
                                            └────────────────────────────────────────────┘
```

## Component Responsibilities

| Component | Responsibility | File |
|-----------|----------------|------|
| **FastAPI Core** | Application lifecycle, middleware, static mounts, route registration | `backend/main.py` |
| **Chat & WS Router** | REST chat, audio upload STT, history, memory API, WebSocket connection manager | `backend/api/chat.py` |
| **Vision Camera Router** | Webcam frame capture intake and multimodal visual analysis | `backend/api/vision_camera.py` |
| **LLM Client** | Provider dispatch (Claude, OpenAI, Gemini, 9Router, OpenRouter, Ollama) and tool invocation | `backend/ai/llm_client.py` |
| **Response Parser** | Balanced-bracket JSON extraction, markdown stripping, XML tool-call parsing | `backend/ai/response_parser.py` |
| **Fact Extractor** | Asynchronous background extraction of user facts into long-term memory | `backend/ai/fact_extractor.py` |
| **Emotion Engine** | 7 core emotions mapping to Live2D parameters and voice prosody | `backend/emotion/emotion_engine.py` |
| **Inner State** | Valence-arousal-dominance, affection, energy, and social battery dynamics | `backend/emotion/inner_state.py` |
| **Short-Term Memory** | In-memory sliding turn window of conversational messages | `backend/memory/short_term.py` |
| **Long-Term Memory** | ChromaDB semantic vector embeddings and similarity search | `backend/memory/long_term.py` |
| **User Profile** | Deterministic and extracted user profile attributes saved in JSON | `backend/memory/user_profile.py` |
| **Perception Loop** | Autonomous 3-second cycle: active window detection, event gating, proactive speech | `backend/perception/perception_loop.py` |
| **Attention Manager** | Cooldowns, importance scoring, and silence timers preventing proactive spam | `backend/perception/attention_manager.py` |
| **Privacy Filter** | Suppresses autonomous speech and vision on banking, login, or incognito screens | `backend/perception/privacy_filter.py` |
| **Tool System** | Safe allowlisted OS and browser actions (YouTube, Spotify, web search, app launch) | `backend/tools/browser_tools.py` |
| **STT Engine** | Fast local speech-to-text decoding using faster-whisper on CPU/GPU | `backend/voice/stt.py` |
| **TTS Engine** | Multi-tier synthesis cascade with audio waveform envelope extraction for lip sync | `backend/voice/tts.py` |
| **PC TTS Client** | Resilient LAN client sending speech synthesis requests to PC RTX 5060 | `backend/voice/naira_pc_tts.py` |
| **VTS Bridge** | WebSocket client to VTube Studio: 30fps animation spring, lip sync, mouse tracking | `frontend-live2d/vts_bridge.py` |
| **Web Chat UI** | WebGL PixiJS Live2D avatar rendering, Web Audio lip-sync, responsive chat panel | `frontend-live2d/chat_ui.html` |
| **PC TTS Server** | High-performance standalone FastAPI service running RVC v2 inference on GPU | `Naira-TTS-Server/app/main.py` |
| **F5-TTS Worker** | Dedicated microservice running Indonesian fine-tuned F5-TTS model on port 8766 | `Naira-TTS-Server/f5-worker/f5_service.py` |

## Pattern Overview

**Overall:** Event-Driven Micro-Monolith with Dual-Machine Distributed Worker Architecture

**Key Characteristics:**
- **Decoupled Autonomous & Reactive Pathways:** Reactive user interactions (REST/WS) and autonomous proactive thoughts (perception loop) run concurrently on non-blocking asyncio tasks.
- **Multi-Tier Fallback Cascades:** TTS falls back transparently across 5 engines (LAN PC TTS → 9Router → Edge-TTS → gTTS → pyttsx3); LLM falls back across multiple providers and formats.
- **Hardware-Segregated Microservices:** Separation of Python environments to prevent deep library conflicts (`fairseq`/`omegaconf 2.0.6` for RVC v2 vs `omegaconf>=2.3.0` for F5-TTS).
- **Physical Spring & Envelope Physics:** Avatar facial physics use critically damped spring differential equations (`omega`, `damp`) for natural micro-sway and head movement.

## Layers

**1. Presentation Layer (`frontend-live2d/`):**
- Purpose: User interaction via web chat and avatar visual rendering
- Location: `frontend-live2d/chat_ui.html`, `frontend-live2d/vts_bridge.py`
- Contains: HTML5, CSS3, ES6 JavaScript, PixiJS Cubism display, Web Audio nodes
- Depends on: Backend WebSocket `/ws/chat`, static mounts `/audio`, `/live2d-model`
- Used by: End user

**2. API & Transport Layer (`backend/api/`):**
- Purpose: HTTP REST endpoints and persistent WebSocket connection management
- Location: `backend/api/chat.py`, `backend/api/vision_camera.py`, `backend/main.py`
- Contains: FastAPI APIRouter handlers, Pydantic schemas, WebSocket broadcast loops
- Depends on: Memory, AI, Emotion, Voice, Perception subsystems
- Used by: Web frontend, external testing scripts

**3. Cognitive & Reasoning Layer (`backend/ai/` and `backend/emotion/`):**
- Purpose: Personality prompt construction, LLM generation, tool execution, emotional state updates
- Location: `backend/ai/`, `backend/emotion/`
- Contains: HTTP wrappers for Claude/Groq/Gemini/Ollama, response parsers, emotion state tables
- Depends on: External LLM APIs, `backend/tools/`
- Used by: API layer, Perception loop

**4. Perception & Sensory Layer (`backend/perception/`):**
- Purpose: Autonomous environmental awareness (active windows, screen contents, camera feed)
- Location: `backend/perception/`
- Contains: Async loops, Win32 window polling, screen grabbers, attention managers, privacy gates
- Depends on: `psutil`, `pywin32`, `mss`, `Pillow`, AI layer
- Used by: Background lifecycle task in `backend/main.py`

**5. Memory & Storage Layer (`backend/memory/` and `backend/database/`):**
- Purpose: Multi-tier storage: in-memory short-term, SQLite relational logging, ChromaDB semantic facts
- Location: `backend/memory/`, `backend/database/`
- Contains: SQLAlchemy models, SQLite connection handlers, Chroma vector store clients
- Depends on: SQLite (`data/naira.db`), ChromaDB (`data/vector_store/`), JSON files
- Used by: Chat processing, fact extractors, diagnostic APIs

**6. Voice & Hardware Acceleration Layer (`backend/voice/` and `Naira-TTS-Server/`):**
- Purpose: Speech recognition and high-fidelity neural speech synthesis
- Location: `backend/voice/`, `Naira-TTS-Server/`
- Contains: faster-whisper, Edge-TTS, RVC v2 CUDA provider, F5-TTS Indo Worker
- Depends on: PyTorch CUDA, FFmpeg, remote PC LAN service
- Used by: Chat responses, proactive autonomous speech

## Data Flow

### Primary Request Path (User Interaction)

1. User sends message via WebSocket `ws://localhost:8000/ws/chat` or `POST /api/chat` (`backend/api/chat.py:1084`).
2. `process_user_input()` fetches user profile and performs semantic similarity search in ChromaDB (`backend/api/chat.py:124`).
3. Augmented prompt is constructed with short-term history and sent to `generate_response()` (`backend/ai/llm_client.py:517`).
4. LLM responds with JSON containing `reply`, `emotion`, and optional `tool` request.
5. If `tool` is present, `execute_tool()` invokes allowlisted action (`backend/tools/__init__.py`).
6. `tts.synthesize()` converts reply into audio WAV and generates RMS amplitude curve (`backend/voice/tts.py`).
7. Result is saved to SQLite `data/naira.db` (`backend/database/models.py`).
8. Response payload (reply, emotion, audio URL, amplitude curve) is transmitted back over WebSocket to browser UI (`chat_ui.html`) and forwarded to VTube Studio (`vts_bridge.py:animate_speaking()`).

### Autonomous Proactive Path (Perception)

1. Background `perception_loop()` ticks every 3 seconds (`backend/perception/perception_loop.py:64`).
2. `get_active_window_async()` inspects Windows OS foreground process and title (`backend/perception/window_watcher.py`).
3. `is_sensitive_context()` verifies privacy rules (skips banking, login, passwords) (`backend/perception/privacy_filter.py`).
4. `EventDetector` checks for state changes (e.g. app switch, coding idle, gaming pause) (`backend/perception/event_detector.py`).
5. `AttentionManager` gates event against cooldown timers and session limits (`backend/perception/attention_manager.py`).
6. If allowed, a compact contextual prompt triggers LLM generation.
7. Resulting audio and text are broadcast via WebSocket as `naira_proactive_speech` with badge `👁 spontan`.

## Key Abstractions

**1. EmotionState & Parameter Mapping:**
- Purpose: Normalized emotion representation (`neutral`, `playful`, `smug`, `caring`, `pouty`, `excited`, `flustered`)
- Location: `backend/emotion/emotion_engine.py`
- Pattern: Strategy / Lookup table translating emotional tags into VTube Studio Live2D parameter offsets and voice prosody adjustments.

**2. TTS Provider Cascade:**
- Purpose: Abstract audio synthesis engine with automatic degradation resilience
- Location: `backend/voice/tts.py`, `backend/voice/naira_pc_tts.py`, `Naira-TTS-Server/app/providers/base_provider.py`
- Pattern: Chain of Responsibility trying primary GPU server, falling back to 9Router, Edge-TTS, or gTTS.

**3. Tool System Registry:**
- Purpose: Safe execution of LLM-requested actions via strict allowlisting
- Location: `backend/tools/__init__.py`, `backend/tools/browser_tools.py`
- Pattern: Command / Registry pattern mapping tool names to async executor functions.

## Entry Points

- **Backend Application Entry:** `backend/main.py` -> `app = FastAPI(...)`, invoked with `uvicorn backend.main:app --host 0.0.0.0 --port 8000`
- **PC TTS Server Entry:** `Naira-TTS-Server/app/main.py` -> `app = FastAPI(...)`, invoked with `uvicorn app.main:app --host 0.0.0.0 --port 8765`
- **F5-TTS Worker Entry:** `Naira-TTS-Server/f5-worker/f5_service.py` -> `app = FastAPI(...)`, invoked with `uvicorn f5_service:app --host 127.0.0.1 --port 8766`
- **Frontend Entry:** `http://localhost:8000/ui` served by `backend/main.py:serve_chat_ui` reading `frontend-live2d/chat_ui.html`

## Architectural Constraints

- **Threading & Event Loop:** Asynchronous single-threaded event loop (`asyncio`) manages concurrency; blocking I/O (file writes, `webbrowser.open`) must be offloaded via `asyncio.to_thread` or executor to prevent stuttering avatar frames.
- **Global Mutable State:** Singletons manage connection states: `_vts_bridge` (`frontend-live2d/vts_bridge.py`), `_world_state` (`backend/perception/world_state.py`), and `_ws_clients` (`backend/api/chat.py`).
- **Python Environment Isolation:** RVC v2 requires `fairseq` (locked to `omegaconf 2.0.6`), whereas F5-TTS requires `omegaconf>=2.3.0`. They CANNOT coexist in the same virtual environment; they must run as decoupled HTTP processes on different ports (8765 and 8766).
- **VTube Studio Concurrency:** Only one `animate_speaking` loop may manipulate mouth and head coordinates at any given moment. Incoming speech cancels previous active tasks using `_current_vts_task.cancel()`.

## Anti-Patterns

### Blocking the Async Event Loop with Audio Processing
- **What happens:** Running CPU-intensive audio decoding or model loading synchronously inside async route handlers.
- **Why it's wrong:** Freezes WebSocket heartbeats, causes Live2D frame drops, and disconnects VTube Studio.
- **Do this instead:** Wrap synchronous soundfile, librosa, or torch inference calls in `asyncio.to_thread()` or dedicated worker processes (e.g. `backend/voice/tts.py:185`).

### Polling Database or Tasks in Tight Loops
- **What happens:** Looping `while True: sleep(0.1)` to check task completion or message status.
- **Why it's wrong:** Wastes CPU cycles and exhausts event loop ticks.
- **Do this instead:** Use reactive asyncio events, futures, or async queues (e.g. `_pending_requests` future mapping in `vts_bridge.py:73`).

## Error Handling

**Strategy:** Multi-tier degradation; the application should never crash or freeze from external provider timeouts.
- **TTS Failure:** If PC TTS times out or errors, automatically failover to 9Router or Edge-TTS (`backend/voice/tts.py`).
- **LLM Rate Limits (HTTP 429):** Intercept 429 status, set backoff cooldown, and return an in-character playful excuse (`"eh bentar deh, gw lagi overload nih"`) (`backend/api/chat.py:152`).
- **VTS Disconnection:** VTS bridge reconnection runs in a background loop without blocking main server startup or chat interactions (`backend/main.py:90`).

## Cross-Cutting Concerns

- **Logging:** Console logging with categorized tags (`[Chat]`, `[TTS]`, `[VTSBridge]`, `[Perception]`, `[Tool]`).
- **Validation:** Pydantic models for incoming REST schemas (`ChatRequest`, `ChatResponse`, `HealthResponse`).
- **Privacy:** `privacy_filter.py` inspects window titles and suppresses screen vision whenever words like `password`, `bank`, `login`, or `incognito` appear.

---

*Architecture analysis: 2026-10-17*
