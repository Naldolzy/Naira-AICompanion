# Codebase Concerns

**Analysis Date:** 2026-10-17

## Tech Debt

**Dual-Environment Dependency Conflict (RVC v2 vs F5-TTS):**
- Issue: `fairseq 0.12.2` (used by RVC v2) requires `omegaconf 2.0.6`, while `f5-tts>=1.1.22` requires `omegaconf>=2.3.0`. They cannot be installed into the same Python virtual environment without broken imports.
- Files: `Naira-TTS-Server/f5-worker/f5_service.py`, `Naira-TTS-Server/app/providers/rvc_provider.py`
- Impact: Forces a multi-process architecture on the PC: main TTS server running on port 8765 in one venv (`D:\AI\Naira-RVC\.venv`) calling an isolated F5-TTS Worker on port 8766 in another venv (`D:\AI\F5-TTS\.venv`).
- Fix approach: Containerize or build an isolated PyTorch C++ / ONNX export for RVC/F5, eliminating fairseq runtime dependencies.

**Monolithic Code Files:**
- Issue: Several key modules have grown very large: `backend/api/chat.py` (1,513 lines), `frontend-live2d/vts_bridge.py` (1,144 lines), and `frontend-live2d/chat_ui.html` (108 KB).
- Files: `backend/api/chat.py`, `frontend-live2d/vts_bridge.py`, `frontend-live2d/chat_ui.html`
- Impact: Increases cognitive load when editing; higher risk of inadvertent side effects when touching WebSocket handling or animation physics.
- Fix approach: Decompose `chat.py` into dedicated routers (`routes/chat_routes.py`, `routes/vts_routes.py`, `routes/memory_routes.py`); extract JS/CSS from `chat_ui.html` into separate static assets.

**In-Memory Singleton State:**
- Issue: Connection sets (`_ws_clients`), perception world state (`_world_state`), and busy locks (`_naira_llm_busy`) are kept in global Python variables.
- Files: `backend/perception/perception_loop.py`, `backend/api/chat.py`
- Impact: Server restarts or hot-reloads flush temporary states; multi-worker Uvicorn clustering is impossible without external state stores (like Redis).
- Fix approach: Abstract state behind a lightweight state coordinator or persist transient states in SQLite.

## Known Bugs

**F5-TTS Return Tuple Arity in Newer Versions:**
- Symptoms: `ValueError: too many values to unpack (expected 2)` occurred during inference.
- Files: `Naira-TTS-Server/f5-worker/f5_service.py`, `Naira-TTS-Server/app/providers/rvc_provider.py`
- Trigger: Newer versions of `f5-tts` (>=1.1.22) return 3 values `(wav, sr, spectrogram)` from `infer_process()`.
- Workaround: Fixed in code using index slicing: `result = infer_process(...)` then `wav_np, sr = result[0], result[1]`.

**CLI Subprocess Soundfile Extension Requirement:**
- Symptoms: `soundfile TypeError: No format specified` when falling back to CLI subprocess generation.
- Files: `Naira-TTS-Server/app/providers/rvc_provider.py`
- Trigger: Subprocess `--output_file` argument received `output_path.stem` (without `.wav` extension).
- Workaround: Fixed in code by passing `output_path.name`.

**Live2D Rigging Conflict on Simultaneous EyeSmile and EyeOpen:**
- Symptoms: Avatar eyes stick or clip into abnormal geometric meshes during smug/flustered expressions.
- Files: `frontend-live2d/vts_bridge.py`, `backend/emotion/emotion_engine.py`
- Trigger: Low `EyeOpen` combined with high `EyeSmile` on the same eye causes mesh polygon inversion in the `pachan 2.0` model.
- Workaround: Handled by setting `EyeSmileR=0` during smug expressions and scaling eye opening directly with blink multipliers.

## Security Considerations

**LAN Network Exposure for PC TTS Microservice:**
- Risk: `Naira-TTS-Server` runs over unencrypted plain HTTP (port 8765/8766). If bound to `0.0.0.0` on an untrusted or public network, unauthorized devices could invoke voice synthesis or abuse GPU compute.
- Files: `Naira-TTS-Server/app/main.py`, `Naira-TTS-Server/f5-worker/f5_service.py`
- Current mitigation: Restrict to home local area network (LAN); optional shared token authentication via `NAIRA_TTS_API_TOKEN`.
- Recommendations: Keep firewall rules strictly blocking external WAN access; enable token authentication when running across complex networks.

**Screen Capture Desktop Privacy:**
- Risk: Autonomous perception screen grabber could capture private personal information, passwords, financial records, or medical details and forward them to external LLM vision APIs.
- Files: `backend/perception/screen_capture.py`, `backend/perception/privacy_filter.py`
- Current mitigation: `privacy_filter.py` evaluates window titles and blacklist patterns (e.g. `password`, `bank`, `login`, `incognito`, `bitwarden`) before initiating any screen grab or vision call.
- Recommendations: Maintain user-configurable toggle in UI to instantly disable vision capture; allow explicit application allowlisting.

**System Tool Execution:**
- Risk: LLM tool invocation could execute dangerous local processes.
- Files: `backend/tools/__init__.py`, `backend/tools/browser_tools.py`
- Current mitigation: Hardcoded allowlist (`search_youtube`, `open_spotify`, `open_url`, `search_web`, `open_app`) with strict URL parsing and fixed executable targets (`spotify`, `discord`, `code`, `notepad`, `calc`).
- Recommendations: Never expose generic `cmd.exe` or `powershell` execution tools to conversational LLM agents.

## Performance Bottlenecks

**Cold-Start GPU Inference Overhead:**
- Problem: The initial speech synthesis request to F5-TTS or RVC takes 50+ seconds due to CUDA kernel compilation and model weight paging.
- Files: `Naira-TTS-Server/f5-worker/f5_service.py`, `Naira-TTS-Server/app/providers/rvc_provider.py`
- Cause: PyTorch JIT and cuDNN initialization on first inference pass.
- Improvement path: Added dummy warmup inference at startup (`GPU warmup: menjalankan inferensi dummy...`) and reduced NFE steps to 16.

**CPU Speech-to-Text Latency on Development Laptop:**
- Problem: Running `faster-whisper` on Ryzen 5 6600H CPU takes 1.5–3.0 seconds per audio turn.
- Files: `backend/voice/stt.py`
- Cause: Lack of dedicated tensor acceleration cores on laptop iGPU.
- Improvement path: Migration to PC RTX 5060 with CUDA acceleration (`device="cuda"`, `compute_type="float16"`), reducing STT latency to <300ms.

**Token Consumption of Personality System Prompt:**
- Problem: The complete personality prompt (`NAIRA_AI_PERSONALITY_BIBLE.md` / `personality.md`) is ~2,750 tokens, leaving minimal context on smaller 4k context models (such as `qwen3-vl:4b`).
- Files: `backend/ai/llm_client.py:440`
- Cause: Exhaustive few-shot examples and character backstory.
- Improvement path: Use `personality_compact.md` for local or constrained models; reserve full prompt for 32k+ cloud models.

## Fragile Areas

**Live2D Parameter Rigging Specificity:**
- Files: `frontend-live2d/vts_bridge.py`, `backend/emotion/emotion_engine.py`
- Why fragile: Parameter names (`NairaMouthOpen`, `NairaEyeBallX`, `NairaBrowLY`) and scale ranges (-30 to 30, -1 to 1) are explicitly calibrated to the `pachan 2.0` model.
- Safe modification: If migrating to a new Live2D model, review parameter mappings in VTube Studio Model Settings before altering the bridge code.
- Test coverage: Partially manual (requires visual inspection of the avatar in VTube Studio or browser canvas).

**Cross-Device File Synchronization (Laptop Dev -> PC Server):**
- Files: `Naira-TTS-Server/`
- Why fragile: Development is performed on the laptop repository, while deployment runs on the PC at `D:\AI\Naira-TTS-Server\`.
- Safe modification: Ensure changes in `Naira-TTS-Server/app/` and `Naira-TTS-Server/f5-worker/` are committed and pulled or copied before restarting PC services.
- Test coverage: Covered by `tests/test_pc_tts_client.py` using mock responses.

## Scaling Limits

**SQLite Concurrent Write Capacity:**
- Current capacity: ~50 transactions/second (file-based locking).
- Limit: SQLite concurrency is sufficient for single-user companion interaction, but will fail with database lock errors if multiple high-frequency background processes write concurrently.
- Scaling path: WAL (Write-Ahead Logging) mode is enabled in `backend/database/db.py`; can scale to PostgreSQL if multi-user support is ever introduced.

**ChromaDB Vector Store Collection Size:**
- Current capacity: Thousands of user memory facts.
- Limit: Semantic recall speed degrades if collection grows beyond tens of thousands of items without persistent index sharding.
- Scaling path: Periodic pruning of low-confidence facts via `backend/memory/user_profile.py`.

## Dependencies at Risk

**`fairseq` (v0.12.2 in PC RVC environment):**
- Risk: Legacy maintenance status, tightly coupled to ancient `omegaconf 2.0.6` and PyTorch versions.
- Impact: Prevents modern library upgrades in the RVC environment.
- Migration plan: Transition to modern pure-PyTorch RVC v2 inference implementations or ONNX runtime.

**`faster-whisper` (on CPU):**
- Risk: CPU threading overhead on low-power devices.
- Impact: Occasional latency spikes during active speech input.
- Migration plan: Switch to CUDA execution on RTX 5060 or WebSocket streaming STT.

## Missing Critical Features

**Persistent Automated Sync between Laptop & PC:**
- Problem: Code edits to `Naira-TTS-Server` require manual copy or Git pull on the PC.
- Blocks: Frictionless single-command deployment across dual machines.

**Automated End-to-End WebSocket Test Suite:**
- Problem: WebSocket `/ws/chat` interactions and client audio queue playback are tested manually.
- Blocks: Rapid regression testing of lip sync and audio buffering changes.

## Test Coverage Gaps

**Perception Window Watcher Win32 API:**
- What's not tested: `get_active_window_async()` edge cases (e.g. elevated administrator windows, full-screen exclusive DirectX games).
- Files: `backend/perception/window_watcher.py`
- Risk: Window watcher could throw unhandled win32 exceptions if an inaccessible secure window gains focus.
- Priority: Medium

**Real-time WebSocket Audio Queue & Lip Sync:**
- What's not tested: Real-time Web Audio API decoding and RMS amplitude curve tracking in `frontend-live2d/chat_ui.html`.
- Files: `frontend-live2d/chat_ui.html`, `frontend-live2d/vts_bridge.py`
- Risk: Audio playback stutter or audio queue desynchronization on slow client devices.
- Priority: Medium

---

*Concerns audit: 2026-10-17*
