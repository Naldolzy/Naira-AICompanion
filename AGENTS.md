# NAIRA AI COMPANION — PROJECT DIRECTIVES & PERSISTENT MEMORY

> **PENTING UNTUK AGENT / ANTIGRAVITY:**
> File ini adalah memori permanen proyek NAIRA AI Companion. Jika folder proyek ini dipindahkan ke perangkat lain (misalnya PC utama dengan RTX 5060), baca seluruh isi file ini terlebih dahulu agar memahami seluruh histori pembuatan, keputusan arsitektur, kepribadian karakter, konfigurasi suara, dan status perbaikan terakhir tanpa kehilangan konteks apa pun dari sesi-sesi sebelumnya.

---

## 1. Ringkasan Proyek & Karakter

- **Nama Karakter:** NAIRA (AI Companion / Virtual Assistant berbasis karakter terinspirasi konsep AI VTuber seperti Neuro-sama).
- **Kepribadian:** Tsundere-friendly, casual, gaul Jakarta/Indonesia, suka ngeledek/bercanda akrab tapi peduli (lihat `NAIRA_AI_PERSONALITY_BIBLE.md`).
- **Emosi Utama:** `neutral`, `playful`, `smug`, `caring`, `pouty`, `excited`, `flustered`.
- **Bahasa:** Bahasa Indonesia natural, santai (gw/lo, bercanda, ceplas-ceplos, anti-robotik).

---

## 2. Status Hardware & Lingkungan Eksekusi

### A. Perangkat Development Saat Ini (Laptop):
- **CPU:** AMD Ryzen 5 6600H
- **GPU:** AMD Radeon 660M (iGPU, tidak ada CUDA)
- **RAM:** 16GB
- **Setup:** LLM via Cloud API (Groq `qwen/qwen3.8-27b`), STT via `faster-whisper` (CPU), TTS via `Edge TTS` (id-ID-GadisNeural dengan SSML prosody per emosi).

### B. Perangkat Target Migrasi (PC Utama):
- **CPU:** AMD Ryzen 5 3400G
- **GPU:** NVIDIA GeForce RTX 5060 8GB VRAM (Mendukung CUDA)
- **RAM:** 12GB
- **Target Deployment:** Model lokal quantized via Ollama / llama.cpp, STT accelerated GPU, TTS Chatterbox dengan akselerasi GPU (suara ekspresif lokal), VTube Studio Live2D.

---

## 3. Komponen & Keputusan Teknis Penting

### A. TTS & Keputusan Suara (PENTING!)
1. **F5-TTS dengan Indonesian Fine-tune (Engine Aktif di Laptop):**
   - Package: `f5-tts>=1.1.22`, sudah terinstall di venv
   - Model: `Eempostor/F5-TTS-INDO-FINETUNE` dari HuggingFace (auto-download saat pertama kali startup)
   - **Zero-shot voice cloning**: bisa pakai reference audio per emosi dari `models/tts/voice_refs/`
   - File referensi per emosi: `neutral.wav`, `playful.wav`, `excited.wav`, `caring.wav`, `pouty.wav`, `smug.wav`, `flustered.wav`
   - Jika file referensi tidak ada, F5-TTS tetap berjalan dengan suara default yang sudah ekspresif
   - Timeout: 30 detik untuk CPU — sudah ada fallback ke Edge TTS jika timeout
   - Di RTX 5060 (CUDA), synthesis akan real-time (<2 detik)
2. **Edge TTS (Fallback, bukan primary):**
   - Tetap dipertahankan sebagai fallback terakhir selama F5-TTS loading atau timeout
   - Suara: `id-ID-GadisNeural` dengan SSML prosody per emosi
3. **ElevenLabs:**
   - API Key: `sk_dbfbc0da31604f89aadabeb449f291de004dca200ba97780`
   - Disabled otomatis karena 402 Payment Required (free tier tidak support library voices via API)
4. **Chatterbox TTS:**
   - Kode tetap ada, aktif otomatis saat CUDA terdeteksi (untuk RTX 5060)
   - Di laptop (CPU-only): terlalu lambat, skip
5. **9Router TTS (Baru, Fase 11e):**
   - NAIRA kini bisa pakai provider TTS yang tersambung di 9Router (ElevenLabs, Fish Audio, NVIDIA NIM, OpenAI, dll.)
   - Endpoint: `POST http://localhost:20128/v1/audio/speech` (OpenAI-compatible)
   - Auto-detect model dari daftar `/v1/models/tts` — prioritaskan Fish Audio → ElevenLabs → NVIDIA → OpenAI
   - Speed parameter disesuaikan per emosi (excited=1.15, pouty=0.85, dll.)
   - Fallback graceful ke Edge TTS jika 9Router down / timeout / error
   - Config: `NINEROUTER_TTS_ENABLED`, `NINEROUTER_TTS_MODEL`, `NINEROUTER_TTS_VOICE`, `NINEROUTER_TTS_TIMEOUT`
6. **Priority engine saat ini:**
   - Laptop: `9router_tts` → `edge_tts` → `gtts`
   - PC RTX 5060: `chatterbox` → `f5tts` → `9router_tts` → `edge_tts`

### B. Memori & Portabilitas Antar Perangkat
1. **Database SQLite (`data/naira.db`):**
   - Tabel `chat_messages` dan `chat_sessions`: Setiap kali user dan NAIRA berbicara, pesan otomatis disimpan ke database SQLite dengan kolom role, content, emotion, audio_path, dan timestamp.
   - Endpoint: `GET /api/chat/history?limit=50` digunakan frontend untuk memuat ulang obrolan setelah refresh/restart.
   - Endpoint: `POST /api/chat/clear` untuk mengarsipkan sesi lama dan memulai percakapan baru.
2. **Profil User (`data/user_profile.json`):**
   - Berisi fakta profil user (nama, hobi, dsb) yang diekstrak otomatis.
3. **Long-Term Memory (`data/vector_store/`):**
   - Berisi Chroma vector database untuk pencarian fakta jangka panjang berbasis semantik.
4. **Git & Portabilitas File:**
   - `.gitignore` telah dikonfigurasi secara eksplisit agar **TIDAK** mengecualikan `data/naira.db`, `data/user_profile.json`, dan `data/vector_store/`. Hanya `data/audio_temp/` (file audio temporary) dan `venv/` yang di-exclude.
5. **Skrip Backup & Restore:**
   - `scripts/backup_memory.py`: Skrip CLI untuk mengekspor atau merestore seluruh memori ke format ZIP (`naira_memory_backup_*.zip`).
   - Endpoint REST: `GET /api/memory/export` dan `POST /api/memory/import`.
6. **Skrip Jalankan:**
   - `start_naira.bat`: 1-klik untuk menyalakan server di perangkat apa pun.
   - `scripts/setup.bat`: 1-klik untuk membuat venv dan menginstall dependencies di perangkat baru.

### C. Live2D & VTube Studio (Avatar)
- Custom Parameter NAIRA yang telah di-inject ke VTS:
  - `NairaMouthOpen`, `NairaAngleX`, `NairaAngleY`, `NairaAngleZ`
  - `NairaBodyAngleX`, `NairaBodyAngleY`, `NairaBodyAngleZ`
  - `NairaEyeBallX`, `NairaEyeBallY`, `NairaBreath`, `NairaAhogeTwitch`
  - `NairaEyeLOpen`, `NairaEyeROpen`, `NairaMouthForm`, `NairaBrowLY`, `NairaBrowRY`, `NairaCheek`, `NairaEyeSmileL`, `NairaEyeSmileR`
- **Idle Animation Loop (Fase 6):**
  - Loop background otomatis berjalan saat terhubung ke VTube Studio:
    - Napas berkala (~4 detik)
    - Kedipan mata acak setiap 3-6 detik
    - Micro-sway kepala halus (±2 unit)
    - Ahoge twitch berkala
  - **Auto-Pause:** Loop idle otomatis di-pause saat NAIRA sedang berbicara (`animate_speaking()`) dan kembali berjalan mulus setelah selesai bicara.
  - Endpoint kontrol: `GET /api/vts/idle` dan `POST /api/vts/idle`.

### D. Fitur Neuro-sama (Fase 6)
- **Idle / Spontaneous Thoughts:**
  - Frontend timer: NAIRA nyeletuk sendiri kalau user diam >4 menit
  - Endpoint: `POST /api/naira/idle` — dipanggil otomatis oleh frontend
  - NAIRA punya pool prompt idle yang random (ngelantur, nanya random, curhat absurd)
- **Screen Reaction:**
  - Tombol 📸 di UI — user share screenshot layar, NAIRA bereaksi
  - Endpoint: `POST /api/naira/react-screen` — terima file gambar, kirim ke LLM vision
  - Fallback otomatis jika LLM tidak support vision
- **STT REST Endpoint:**
  - `POST /api/stt` — upload audio file, dapat transkripsi teks
  - Flow baru: rekam → transkripsi → tampil di input box → user konfirmasi → kirim
- **Personality Neuro-sama:**
  - Derailing (ngelantur tiba-tiba), hyper-fixation, existential glitch
  - Few-shot examples idle thought di system prompt

### E. Perception Layer — Autonomous Companion (Fase 7) ✅ IMPLEMENTED
- **Tujuan:** NAIRA bisa melihat & bereaksi terhadap aktivitas user secara otomatis tanpa perlu disapa.
- **Arsitektur Pipeline:**
  ```
  Window Watcher (tiap 3s)
    → World State update
      → Event Detector (compare prev vs current state)
        → Attention Manager (cooldown 8 menit, importance gate 0.5)
          → LLM (extra_system: personality + context event)
            → TTS audio
              → WebSocket broadcast (source="perception")
                → Chat UI (badge "👁 spontan")
  ```
- **File:**
  - `backend/perception/__init__.py`
  - `backend/perception/world_state.py` — snapshot konteks (app, activity, mood, timestamps)
  - `backend/perception/window_watcher.py` — deteksi app aktif (pywin32 + PowerShell fallback)
  - `backend/perception/event_detector.py` — hasilkan PerceivedEvent dari perubahan state
  - `backend/perception/attention_manager.py` — gate cooldown & importance filter
  - `backend/perception/perception_loop.py` — background asyncio loop, WS broadcast
- **Event Types:**
  - `APPLICATION_CHANGED` — pindah app (coding, gaming, browsing, other)
  - `GAME_STARTED` / `GAME_CLOSED` — deteksi game mulai/berhenti
  - `ACTIVITY_CHANGED` — kategori aktivitas berubah
  - `CODING_IDLE` — diam 4 menit di VS Code/IDE → NAIRA nanya progress
  - `GAMING_IDLE` — diam 3 menit main game → NAIRA ngeledek diignore
  - `BROWSING_IDLE` — diam 6 menit di browser
  - `LONG_SILENCE` / `GENERAL_IDLE` — AFK 5+ menit
- **API Endpoints Baru:**
  - `GET /api/perception/status` — status loop + active app
  - `GET /api/perception/world-state` — debug world state lengkap
  - `POST /api/perception/toggle?enabled=true|false` — on/off
- **Dependencies:** `psutil>=5.9.0`, `pywin32>=306` (sudah terinstall di venv)
- **Interval:** 3 detik per tick, cooldown 8 menit per kategori event

### F. Tool System — NAIRA bisa eksekusi aksi (Fase 8) ✅ IMPLEMENTED
- **Tujuan:** NAIRA bisa diminta membuka browser, cari YouTube, Spotify, dll.
- **Flow:**
  ```
  User: "setel musik lofi dong"
  → LLM response: {"reply": "...", "emotion": "excited", "tool": "search_youtube", "tool_args": {"query": "lofi beats"}}
  → generate_response() execute tool → webbrowser.open(YouTube URL)
  → Reply dikirim ke user dengan hasil eksekusi
  ```
- **Tools Terdaftar (allowlist, spec §12):**
  - `search_youtube(query*)` — cari di YouTube
  - `open_spotify(query, mode)` — buka Spotify web/app
  - `open_url(url*)` — buka URL apapun
  - `search_web(query*)` — Google search
  - `open_app(app*)` — buka app dari allowlist (spotify, discord, vscode, notepad, calc)
- **File:**
  - `backend/tools/__init__.py` — registry + `execute_tool()` + `get_tool_prompt_block()`
  - `backend/tools/browser_tools.py` — implementasi semua tools browser
- **Integrasi LLM:**
  - `get_full_system_prompt()` = personality.md + daftar tools (di-cache)
  - Field `tool` dan `tool_args` di-parse oleh `response_parser.py`
  - `generate_response()` otomatis execute tool jika LLM request
- **Keamanan:** Tool execution hanya dari allowlist, tidak bisa jalankan sembarang proses

---

## 4. Struktur Folder Proyek

```
naira-ai-companion/
├── .env
├── .gitignore
├── AGENTS.md                         # Dokumen konteks persisten ini
├── NAIRA_AI_PERSONALITY_BIBLE.md
├── NAIRA_AI_PERCEPTION_AUTONOMY_SPECIFICATION.md  # Spec Fase 7
├── start_naira.bat
├── requirements.txt
├── backend/
│   ├── main.py                       # FastAPI + lifespan (VTS + Perception loop)
│   ├── config.py
│   ├── api/
│   │   └── chat.py                   # Endpoints: chat, history, VTS, memory, perception
│   ├── ai/
│   │   ├── llm_client.py             # generate_response() + tool execution + extra_system
│   │   ├── fact_extractor.py
│   │   └── response_parser.py        # parse tool fields dari LLM JSON
│   ├── database/
│   │   ├── db.py
│   │   └── models.py
│   ├── emotion/
│   │   └── emotion_engine.py
│   ├── memory/
│   │   ├── short_term.py
│   │   ├── long_term.py
│   │   └── user_profile.py
│   ├── perception/                   # ← FASE 7 (Autonomous Perception)
│   │   ├── __init__.py
│   │   ├── world_state.py
│   │   ├── window_watcher.py
│   │   ├── event_detector.py
│   │   ├── attention_manager.py
│   │   └── perception_loop.py
│   ├── tools/                        # ← FASE 8 (Tool System)
│   │   ├── __init__.py               # registry, execute_tool
│   │   └── browser_tools.py          # YouTube, Spotify, web search
│   └── voice/
│       ├── stt.py
│       └── tts.py
├── frontend-live2d/
│   ├── chat_ui.html                  # UI + Lucide icons + proactive badge
│   └── vts_bridge.py
├── models/
│   └── tts/
│       ├── voice_refs/
│       └── f5tts_cache/
├── data/
│   ├── naira.db
│   ├── user_profile.json
│   ├── .vts_token
│   ├── vector_store/
│   └── audio_temp/
├── scripts/
│   ├── setup.bat
│   └── backup_memory.py
└── tests/
    └── quick_test.py
```

---

## 5. Panduan Migrasi ke PC RTX 5060

1. Salin seluruh folder `naira-ai-companion` ke PC baru.
2. Jalankan `scripts\setup.bat` untuk membuat virtual environment baru.
3. Install PyTorch CUDA:
   ```cmd
   venv\Scripts\pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu121
   ```
4. Jalankan `start_naira.bat`. Backend otomatis deteksi CUDA → aktifkan Chatterbox TTS.
5. (Opsional) Ollama lokal:
   ```env
   LLM_PROVIDER=local
   LLM_BASE_URL=http://localhost:11434/v1
   LLM_MODEL=qwen2.5:7b
   ```

---

## 6. Status Pembangunan Per Fase

| Fase | Fitur | Status |
|------|-------|--------|
| 1 | FastAPI backend + SQLite + LLM cloud | ✅ Done |
| 2 | STT (faster-whisper) + TTS (Edge/F5) | ✅ Done |
| 3 | Short-term + Long-term memory (ChromaDB) | ✅ Done |
| 4 | User profiling otomatis | ✅ Done |
| 5 | VTube Studio Live2D integration | ✅ Done |
| 6 | Neuro-sama personality (idle, screen react, STT flow) | ✅ Done |
| 7 | Perception Layer — window watcher + proactive speech | ✅ Done |
| 7b | Privacy Filter — skip proactive saat login/bank/sensitif | ✅ Done |
| 7c | VTS animasi untuk pesan proaktif/spontan | ✅ Done |
| 8 | Tool System — YouTube/Spotify/browser actions | ✅ Done |
| 8b | Tool fields diteruskan dari parse_llm_response | ✅ Done |
| 8c | webbrowser.open() async-safe via run_in_executor | ✅ Done |
| P | Personality: plesetan nama → reaksi pouty/smug | ✅ Done |
| P | Personality: penampilan fisik NAIRA (Live2D model) | ✅ Done |
| 9 | Screen capture + vision LLM (Gemini 3.6-flash + Ollama qwen3-vl:4b) | ✅ Done |
| 10 | Inner State + BehaviorState + MicroReaction + UI indicator | ✅ Done |
| 10b | VTS fix: micro-reaction sekarang trigger animasi avatar | ✅ Done |
| 11 | Camera/Webcam Vision — NAIRA lihat real world (qwen3-vl:4b) | ✅ Done |
| 11b | OpenRouter provider: chat + vision (qwen2.5-vl-72b:free, llama-3.3-70b:free) | ✅ Done |
| 11c | Webcam PiP (pojok kanan bawah), inner state bar CSS polish | ✅ Done |
| BUG | HTML tags, executor 300s, Edge TTS hang, 429 diam | ✅ Fixed |
| BUG | Spontan ngulang — anti-repeat dedup (hash 100 char + prefix 40) + LLM anti-repeat prompt | ✅ Fixed |
| BUG | qwen3-vl:4b response kosong — /no_think + num_predict=2000 | ✅ Fixed |
| 11d | 9Router integration: combo chat + vision, fallback chain | ✅ Done |
| 11e | Vision pipeline fix: 9Router primary (stream=False, max_tokens=800, SSE parser) | ✅ Fixed |
| BUG | Vision nyeletuk soal "avatar gw" → system prompt update context NAIRA UI | ✅ Fixed |
| BUG | Spontan spam: frontend 4→12 menit, backend cooldown 3→10 menit, session limit 3→2 | ✅ Fixed |
| BUG | UI chat_ui.html tidak bisa scroll → min-height:0 flex trick + panel layout rewrite | ✅ Fixed |
| **13** | **Live2D avatar di browser (pixi-live2d-display, model pachan 2.0)** | **✅ Done** |
| **13b** | **Lip sync Web Audio — ParamMouthOpenY realtime dari decode audio** | **✅ Done** |
| **13c** | **Emotion → Live2D expression (applyEmotionToLive2D tiap pesan)** | **✅ Done** |
| **13d** | **Mouse tracking Live2D — ParamEyeBallX/Y + BodyAngleX** | **✅ Done** |
| **13e** | **VTS Mouse Tracking — forward mouse dari browser ke VTS via WS** | **✅ Done** |
| **BUG** | **_currentAudio undefined di clearHistory → fix ke currentAudio** | **✅ Fixed** |
| **BUG** | **Spontan ketabrak response → set_llm_busy(True/False) + user pause 60s** | **✅ Fixed** |
| **BUG** | **Spontan prompt kaku [SYSTEM-KONTEKS] → natural language prompt** | **✅ Fixed** |
| **BUG** | **Vision inject ke event spontan — screenshot dipakai tiap event** | **✅ Fixed** |
| **BUG** | **Lip sync bikin suara slomo — pisahkan AudioContext dari playback element** | **✅ Fixed** |
| **BUG** | **Gemini vision 404 → fallback ke gemini-1.5-flash/2.5-flash otomatis** | **✅ Fixed** |
| **BUG** | **Audio tabrakan spontan+response/spontan+spontan → Audio Queue System** | **✅ Fixed** |
| **BUG** | **VTS idle loop override mouse inject → yield ke mouse saat mouse_active** | **✅ Fixed** |
| **BUG** | **Emoji 🌟 di vts_bridge crash Windows charmap → ganti ASCII** | **✅ Fixed** |
| **BUG** | **vts_mouse import duplicate module → pakai sys.modules singleton** | **✅ Fixed** |
| **BUG** | **VTS emosi tidak bertahan: replace _face_hold logic → _face_hold_end timestamp + _face_hold_emotion dict** | **✅ Fixed** |
| **BUG** | **VTS mata nyangkut/bug: hapus 0.55 softening factor, blink multiply langsung, eye spring omega 22→14** | **✅ Fixed** |
| **BUG** | **VTS pouty cuma sebentar: hold_duration 2s→4.5s, fade lambat 1.5/s setelah hold** | **✅ Fixed** |
| **BUG** | **VTS replay tidak trigger animasi: /api/vts/replay sudah ada, set_emotion_params update hold state** | **✅ Fixed** |
| **BUG** | **speak_duration pakai word_count → pakai len(audio_curve)/30 untuk durasi akurat** | **✅ Fixed** |
| **BUG** | **ex0/ey0 eye offset terlalu besar (smug 0.15→0.08) menyebabkan eye ball drift** | **✅ Fixed** |
| **BUG** | **VTS "kejang-kejang": multiple animate_speaking task rebutan param → restore cancel + 60fps→30fps + dead-zone filter** | **✅ Fixed** |
| **BUG** | **VTS amplitude terlalu besar → kurangi semua emosi profile (excited 9→7, playful 8→6, dll)** | **✅ Fixed** |
| **BUG** | **Gemini vision 404 gemini-2.0-flash → ganti default ke gemini-1.5-flash + fix client scope fallback** | **✅ Fixed** |
| **BUG** | **VTS mata buggy saat ngomong: eye oscillation P["eye"]*sin(0.7Hz) dihapus → pakai gaze static saja** | **✅ Fixed** |
| **BUG** | **VTS kurang smooth: gaze saccade dikurangi (±0.35→±0.22), spring omega kepala 7→6.5, mata 12→8, intro gesture dilunakkan** | **✅ Fixed** |
| **BUG** | **VTS gerakan minim/delay: adaptive spring omega (mouse_fresh→16-18, idle→6.5-8), idle amplitudo naik (2.5→4.5), emosi profile naik (excited ax 7→9)** | **✅ Fixed** |
| **BUG** | **Server berhenti sendiri saat AI agent edit file: `--reload` watchfiles trigger restart setiap kali scripts/data berubah → ganti ke `--reload-dir backend --reload-dir frontend-live2d`** | **✅ Fixed** |
| **BUG** | **Mata nyangkut saat ekspresi smug/flustered: EyeOpen rendah + EyeSmile tinggi di eye sama → konflik Live2D rigging → smug: EyeSmileR=0 (squint via EyeOpen saja), flustered EyeOpen 0.65→0.75** | **✅ Fixed** |
| **BUG** | **Mata nyangkut saat blink: `0.25+0.75*blink` floor bikin mata tidak tutup penuh → EyeSmile tidak fade saat blink → konflik mesh Live2D → ganti ke `val * blink` (langsung scale, tutup penuh)** | **✅ Fixed** |
| **BUG** | **Thinking bubble ilang + isWaiting reset saat perception/spontan kirim speak WS → handleServerMessage kini tidak removeThinking/reset isWaiting untuk proactive speak** | **✅ Fixed** |
| **BUG** | **Idle thought tidak set _llm_busy=True → tabrakan dengan response user → ditambah set_llm_busy(True) + try/finally di naira_idle_thought** | **✅ Fixed** |
| **BUG** | **loadChatHistory re-fetch terus saat session baru (kosong) → _historyLoaded kini diset True di awal, bukan hanya saat ada messages** | **✅ Fixed** |
| **BUG** | **Parameter order salah di loadChatHistory: m.created_at masuk sebagai 'source' bukan 'timestamp' → fix urutan param addNairaMessage** | **✅ Fixed** |
| **BUG** | **clearHistory tidak reset audio queue → spontan pending masih bisa play setelah clear → ditambah reset _audioQueue + _audioPlaying** | **✅ Fixed** |
| **BUG** | **Reload setelah clear history masih tampil chat lama: get_chat_history tanpa filter session → query semua message semua sesi → fix: return kosong jika tidak ada sesi aktif** | **✅ Fixed** |
| **14** | **UI/UX Redesign: Soft Ice × Midnight palette (Naira's ice-blue character identity), remove purple/neon AI-slop, collapsible Live2D dev panel, live-state-dot header, Geist mono font, restrained composition** | **✅ Done** |
| **BUG** | **Extra `</div>` di dalam dev-panel HTML menyebabkan `.app` grid tertutup terlalu awal → panel-chat (chat UI) tidak masuk grid → invisible. Fix: hapus orphaned tag, restore closing tags yang benar untuk params-panel dan dev-panel** | **✅ Fixed** |
| **15** | **PC TTS LAN Service: FastAPI service di PC (RTX 5060), NairaPCTTSClient di laptop, NAIRA_TTS_* config, ChatterboxProvider adapter, 15 unit test pass, priority chain terintegrasi sebelum 9Router** | **✅ Done** |
| **15b** | **PC TTS Engine diganti: Chatterbox → Pipeline TTS+RVC v2. RvcTtsProvider baru (Edge-TTS id-ID-GadisNeural → RVC v2 CUDA RMVPE), pitch per emosi, graceful fallback, test_rvc.py benchmark, .env.example & requirements.txt diupdate** | **✅ Done** |
| **15c** | **F5-TTS In-Process: `_run_f5_tts()` diganti dari subprocess CLI (130s) → `infer_process()` Python API langsung. Model dimuat sekali ke VRAM saat startup (~2-4s per kalimat). Auto-inject ffmpeg PATH dari `F5_TTS_FFMPEG_PATH`. Graceful fallback ke Edge-TTS jika F5 gagal load.** | **✅ Done** |
| **15d** | **F5-TTS Worker Microservice (Opsi A): Pemisahan venv bersih untuk atasi bentrok omegaconf RVC (fairseq 0.12.2 / omegaconf 2.0.6) vs F5-TTS (omegaconf>=2.3.0). Worker service di port 8766 (`f5-worker/f5_service.py`), auto-inject ffmpeg D:\Coding\tools\ffmpeg\bin, model dimuat sekali di RTX 5060, inferensi ~1.5s, multi-tier fallback (F5 Worker → F5 in-process → Edge-TTS → gTTS), batch 1-klik `start-all-services.bat`.** | **✅ Done** |
| **BUG** | **F5-Worker ValueError `too many values to unpack`: f5-tts ≥1.1.22 return 3 values (wav, sr, spectrogram) bukan 2 → fix `result = infer_process(...)`, lalu `wav_np, sr = result[0], result[1]` di f5_service.py dan rvc_provider.py** | **✅ Fixed** |
| **BUG** | **CLI subprocess soundfile TypeError `No format specified`: `--output_file` dikirim sebagai `output_path.stem` (tanpa .wav) → fix ke `output_path.name`** | **✅ Fixed** |
| **BUG** | **F5-Worker timeout 30s terlalu pendek (inferensi butuh 50-70s) → dinaikkan ke 120s di kode dan .env** | **✅ Fixed** |
| **OPT** | **F5-Worker speed: nfe_step=16 (dari default 32) → ~2x lebih cepat, torch.inference_mode(), GPU warmup setelah startup untuk elim cold-start, F5_TTS_NFE_STEP env configurable** | **✅ Done** |
| 12 | Migrasi ke RTX 5060 + Chatterbox TTS lokal | 📋 Planned |


### Catatan VTS Mouse Tracking (Fase 13e)
- **Pipeline:** `mousemove browser (60fps)` → throttle 20fps → `WS vts_mouse` → `chat.py handler` → `vts.inject_parameter_data()`
- **Params yang di-inject:** `NairaEyeBallX`, `NairaEyeBallY`, `NairaAngleX`, `NairaAngleY`, `NairaBodyAngleX`
- **Anti-override:** Idle loop skip params di atas saat `mouse_last_inject < 1 detik` (flag `_mouse_last_inject`)
- **Syarat VTS:** Custom params harus di-bind ke Live2D model params di VTS → Model Settings → Live2D Parameters
- **Bug yang ditemukan & fix:** emoji crash charmap, duplicate module import, idle loop override

### Catatan Audio Queue System
- **Sebelum:** `setTimeout(() => playAudio(...), 300)` langsung play → tabrakan
- **Sesudah:** `_enqueueAudio()` → chat response = prioritas (clear queue + langsung) / spontan = queue
- **Queue logic:** Max 1 spontan pending (buang yang lama), otomatis play setelah audio sebelumnya selesai (`_onAudioDone`)


### Catatan Fase 11e — Vision Pipeline Fix
- **Root cause**: GEMINI_VISION_MODEL default `gemini-3.6-flash` tidak support image → ganti `gemini-2.0-flash`
- **9Router vision**: Combo `AI-Companion` pakai Vision Adapter (`ag/gemini-3-flash`) yang support gambar
- **SSE streaming**: 9Router default SSE → tambah `stream: False` + fallback SSE parser
- **max_tokens terlalu kecil**: Model thinking pakai ~194 reasoning tokens → naikkan ke 800
- **Vision system prompt**: Ditambah instruksi untuk tidak describe elemen UI NAIRA sendiri
- **Debug endpoint**: `POST /api/perception/trigger-vision` → tampilkan hasil tiap provider

### Rencana Fase 13 — Live2D Browser
- Library: `pixi-live2d-display` (https://github.com/guansss/pixi-live2d-display)
- Cara: Load `.model3.json` dari path model VTube Studio, embed di canvas panel kiri
- Control: Animasi parameter via WebSocket ke VTS (sudah ada `vts_bridge.py`)
- Fallback: Jika model tidak ada, tampilkan emoji animated CSS (kondisi saat ini)
- **Status**: Menunggu path file `.model3.json` dari user
- File target: `frontend-live2d/chat_ui.html` — ganti `avatar-img` emoji dengan canvas pixi

### Tambahan Fase 11d — 9Router Integration
- **9Router** = local OpenAI proxy (`localhost:20128`) yang support Combos
- **Combo strategies:** Fallback (coba next jika gagal), Round Robin, Fusion, Capacity auto-switch
- **Config baru di `.env`:**
  - `LLM_PROVIDER=9router` — aktifkan 9Router sebagai primary LLM
  - `NINEROUTER_API_KEY=sk-...` — API key dari 9Router dashboard
  - `NINEROUTER_BASE_URL=http://localhost:20128/v1`
  - `NINEROUTER_CHAT_COMBO=AI-Companion` — nama combo untuk chat
  - `NINEROUTER_VISION_COMBO=AI-Companion` — nama combo untuk vision (gunakan Capacity auto-switch)
- **File yang diubah:**
  - `backend/config.py` — tambah `NINEROUTER_*` settings
  - `backend/ai/llm_client.py` — `call_llm_ninerouter()` + routing di `generate_response()`
  - `backend/api/vision_camera.py` — `_try_ninerouter_camera()` di priority chain
- **Priority chain vision:** 9Router → Groq → Gemini → Ollama → text fallback
- **Priority chain chat:** `LLM_PROVIDER=9router` → cloud fallback via Groq
- **Combo yang direkomendasikan di 9Router:**
  - Chat: `AI-Companion` (Fallback: Gemini Flash → Claude → Llama)
  - Vision: `AI-Companion` dengan **Vision Adapter** aktif (ag/gemini-3-flash sebagai vision fallback)

### Tambahan Fase 7b — Privacy Filter (`backend/perception/privacy_filter.py`)
- Fungsi: `is_sensitive_context(window_title, process_name) -> bool`
- Blokir: login, password, OTP, 2FA, bank, transfer, inbox, settings, terminal
- Whitelist: YouTube, Wikipedia, github.com, StackOverflow, Twitch, Reddit
- Integrasi: di-check setiap tick perception loop sebelum event diproses
- Log: debug level ("Privacy mode aktif (keyword '...' di window title)")

### Tambahan Personality
- **Plesetan nama:** NAIRA bereaksi pouty/smug jika namanya salah (niara, neira, nairu, dll)
- **Penampilan fisik:** NAIRA tahu wujudnya — rambut putih+streak biru, kuping kucing, mata biru, hoodie putih, pigtail gold

### Bug Fix — PC TTS LAN (Fase 15/15b)
| # | Bug | Fix |
|---|-----|-----|
| BUG | `NAIRA_TTS_VOICE_ID=naira_original` di laptop `.env` — PC service hanya kenal `naira` → HTTP 400 | Ganti ke `naira` di `.env` laptop |
| BUG | `StyleEnum` di `tts-pc-service/app/schemas.py` tidak include `smug`, `caring`, `pouty`, `flustered` → HTTP 422 | Tambahkan semua 7 emosi resmi Naira |
| BUG | `GEMINI_API_KEY` format salah (`AQ.Ab8...` bukan `AIza...`) → Vision 404 terus | Validasi format key di `vision_client.py`; update model default ke `gemini-2.0-flash` |
| BUG | `NAIRA_TTS_TIMEOUT_SECONDS=120` terlalu lama (era Chatterbox) → laptop tidak tunggu hasil PC | Turunkan ke 30 detik |
| BUG | F5-TTS di PC via subprocess butuh 130s+ per kalimat (pydub butuh ffmpeg, spawn proc baru tiap kalimat) → tidak scalable | **Fase 15c**: Ganti ke in-process Python API — model dimuat sekali ke VRAM, inference ~2-4s. Auto-inject ffmpeg dari `F5_TTS_FFMPEG_PATH=D:\Coding\tools\ffmpeg\bin` |

### Catatan Fase 15c — F5-TTS In-Process
- **Perubahan utama**: `_run_f5_tts()` dihapus, diganti dengan:
  - `_load_f5_model()` — dimuat sekali ke VRAM saat startup via `from f5_tts.infer.utils_infer import load_model, load_vocoder, preprocess_ref_audio_text`
  - `_run_f5_inprocess()` — inference per kalimat via `infer_process()`, ~2-4 detik
  - `_run_f5_cli_subprocess()` — method lama dipertahankan sebagai legacy fallback (`F5_TTS_INPROCESS=false`)
- **Auto-inject ffmpeg**: `_inject_ffmpeg_path()` dipanggil saat `load_model()`, inject `D:\Coding\tools\ffmpeg\bin` ke `os.environ["PATH"]` — tidak perlu install ulang
- **Variables .env baru**:
  - `F5_TTS_INPROCESS=true` — aktifkan in-process (default: true)
  - `F5_TTS_MODEL_TYPE=F5TTS_Base` — tipe model
  - `F5_TTS_FFMPEG_PATH=D:\Coding\tools\ffmpeg\bin` — path folder ffmpeg.exe
- **Install yang dibutuhkan di PC venv**: `pip install f5-tts>=1.1.22` (di venv yang SAMA dengan Naira-TTS-Server, bukan F5 venv terpisah)
- **f5-tts dan RVC bisa satu venv** — dependency tidak conflict di Python 3.11+
- **Graceful fallback**: Jika `f5-tts` tidak terinstall → fallback ke Edge-TTS otomatis (log warning)
- **File yang diubah**: `Naira-TTS-Server/app/providers/rvc_provider.py`, `Naira-TTS-Server/.env`

**Status Naira-TTS-Server (kode actual di PC) setelah fase 15c:**
- Base TTS: **F5-TTS Indo Fine-tune in-process** (target ~2-4s, suara paling natural)
- Fallback: Edge-TTS `id-ID-GadisNeural` jika F5 gagal load
- RVC: Model `naira.pth` di `D:\AI\Naira-RVC\voices\` — **berjalan 1.2s di RTX 5060 ✅**
- Pipeline total target: **~3-5 detik** per kalimat (F5 ~2-4s + RVC ~1.2s)

**Cara deploy ke PC setelah edit dari laptop:**
```
1. Copy Naira-TTS-Server\app\providers\rvc_provider.py → D:\AI\Naira-TTS-Server\app\providers\
2. Copy Naira-TTS-Server\.env → D:\AI\Naira-TTS-Server\.env
3. Di PC, aktifkan venv: D:\AI\Naira-TTS-Server\.venv\Scripts\activate
4. Install f5-tts: pip install f5-tts>=1.1.22
5. Restart service: Ctrl+C → .\start-tts-server.bat
```

### Tambahan Fase 11d — 9Router Integration
- **9Router** = local OpenAI proxy (`localhost:20128`) yang support Combos
- **Combo strategies:** Fallback (coba next jika gagal), Round Robin, Fusion, Capacity auto-switch
- **Config baru di `.env`:**
  - `LLM_PROVIDER=9router` — aktifkan 9Router sebagai primary LLM
  - `NINEROUTER_API_KEY=sk-...` — API key dari 9Router dashboard
  - `NINEROUTER_BASE_URL=http://localhost:20128/v1`
  - `NINEROUTER_CHAT_COMBO=AI-Companion` — nama combo untuk chat
  - `NINEROUTER_VISION_COMBO=AI-Companion` — nama combo untuk vision (gunakan Capacity auto-switch)
- **File yang diubah:**
  - `backend/config.py` — tambah `NINEROUTER_*` settings
  - `backend/ai/llm_client.py` — `call_llm_ninerouter()` + routing di `generate_response()`
  - `backend/api/vision_camera.py` — `_try_ninerouter_camera()` di priority chain
- **Priority chain vision:** Ollama lokal → 9Router → OpenRouter → Gemini → text fallback
- **Priority chain chat:** `LLM_PROVIDER=9router` → cloud fallback via Groq
- **Combo yang direkomendasikan di 9Router:**
  - Chat: `AI-Companion` (Fallback: Gemini Flash → Claude → Llama)
  - Vision: `AI-Companion` dengan **Capacity auto-switch** agar otomatis pilih model yang support gambar

### Tambahan Fase 7b — Privacy Filter (`backend/perception/privacy_filter.py`)
- Fungsi: `is_sensitive_context(window_title, process_name) -> bool`
- Blokir: login, password, OTP, 2FA, bank, transfer, inbox, settings, terminal
- Whitelist: YouTube, Wikipedia, github.com, StackOverflow, Twitch, Reddit
- Integrasi: di-check setiap tick perception loop sebelum event diproses
- Log: debug level ("Privacy mode aktif (keyword '...' di window title)")

### Tambahan Personality
- **Plesetan nama:** NAIRA bereaksi pouty/smug jika namanya salah (niara, neira, nairu, dll)
- **Penampilan fisik:** NAIRA tahu wujudnya — rambut putih+streak biru, kuping kucing, mata biru, hoodie putih, pigtail gold

### Bug Fixes — Sesi 2026-10-19
- **BUG FIX:** `NAIRA_TTS_TIMEOUT_SECONDS` dinaikkan 30→120 di `.env` laptop. RVC cold-start (fairseq HuBERT+rmvpe) butuh ~83s di request pertama.
- **BUG FIX:** Tambah `_warmup_rvc()` di `Naira-TTS-Server/app/providers/rvc_provider.py` — dummy RVC inference background thread setelah model load, pre-load HuBERT+rmvpe ke GPU agar request pertama real-time.
- **BUG FIX:** `_system_mouse_loop` di `frontend-live2d/vts_bridge.py` kini handle `asyncio.CancelledError` dengan silent pass — shutdown CTRL+C tidak lagi memunculkan traceback panjang.

