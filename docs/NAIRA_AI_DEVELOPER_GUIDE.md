# NAIRA AI — DEVELOPER GUIDE

> Dokumen ini panduan teknis untuk Antigravity (atau AI coding agent lain) mengeksekusi pembangunan proyek NAIRA secara bertahap. Baca bersamaan dengan `NAIRA_AI_MASTER_SPECIFICATION.md`.

## 1. Prasyarat di laptop development

- Python 3.11+
- Node.js (jika frontend web dashboard diperlukan, opsional)
- Unity Hub + Unity LTS terbaru (hanya jika pakai jalur 3D/Unity; jika pakai Live2D+VTube Studio, Unity tidak wajib)
- Git
- VTube Studio (gratis, untuk render Live2D) — jika jalur 2D dipilih
- Live2D Cubism Editor (untuk edit model, opsional — model bisa dibeli/download siap pakai)

## 2. Struktur folder proyek

```
NAIRA-ai/
├── backend/
│   ├── main.py                 # entrypoint FastAPI + WebSocket server
│   ├── api/                    # route/endpoint definitions
│   ├── ai/
│   │   ├── llm_client.py       # wrapper pemanggilan LLM (cloud API / lokal)
│   │   ├── prompt_templates/   # system prompt personality
│   │   └── response_parser.py  # parsing output LLM (teks + emotion tag)
│   ├── voice/
│   │   ├── stt.py               # speech-to-text (faster-whisper)
│   │   └── tts.py               # text-to-speech + voice model
│   ├── memory/
│   │   ├── short_term.py        # context window / rolling buffer
│   │   └── long_term.py         # vector DB (Chroma/Qdrant) interface
│   ├── emotion/
│   │   └── emotion_engine.py    # mapping teks/konteks -> state emosi
│   ├── database/
│   │   ├── models.py            # skema SQLite (chat log, user profile)
│   │   └── db.py
│   └── config.py                # konfigurasi env, path model, dsb
│
├── frontend-unity/               # (jika pakai jalur Unity/3D)
│   ├── Assets/
│   │   ├── Models/               # model 3D/VRM atau Live2D asset
│   │   ├── Scripts/
│   │   │   ├── WebSocketClient.cs
│   │   │   ├── LipSyncController.cs
│   │   │   └── EmotionController.cs
│   │   └── Animation/
│   └── ProjectSettings/
│
├── frontend-live2d/               # (jika pakai jalur VTube Studio, alternatif Unity)
│   └── vts_bridge.py              # kirim parameter ke VTube Studio API
│
├── docs/                          # semua file .md spesifikasi (dokumen ini)
├── tests/
├── requirements.txt
└── README.md
```

Pilih salah satu: `frontend-unity/` (kalau mau kontrol penuh / model 3D) ATAU `frontend-live2d/` (kalau mau cepat pakai VTube Studio). Jangan bangun dua-duanya sekaligus di awal.

## 3. Urutan pembangunan (ikuti Roadmap di Master Spec)

### Langkah 1 — Backend kosong
- Buat `backend/main.py` dengan FastAPI, satu endpoint `/health`
- Jalankan, pastikan bisa diakses di localhost

### Langkah 2 — Chat loop teks
- Buat `ai/llm_client.py` yang memanggil API cloud (Claude/GPT/Gemini) dengan system prompt dari `ai/prompt_templates/personality.md` (isi diambil dari Personality Bible)
- Buat endpoint `/chat` yang terima teks user, kembalikan teks respon NAIRA
- Uji lewat terminal/Postman dulu — belum butuh suara/avatar

### Langkah 3 — Tambah suara
- Integrasi `voice/stt.py` (faster-whisper) — input audio file/stream → teks
- Integrasi `voice/tts.py` — teks respon NAIRA → file audio output
- Uji end-to-end: rekam suara → transkrip → LLM → suara balasan

### Langkah 4 — Avatar
- Jika Live2D: buat `vts_bridge.py` yang connect ke VTube Studio API, kirim parameter mulut (dari amplitude audio) dan ekspresi (dari emotion state)
- Jika Unity: buat `WebSocketClient.cs` yang connect ke backend, terima JSON `{text, emotion, audio_url}` dan trigger animasi sesuai

### Langkah 5 — Memory & Emotion
- `memory/short_term.py`: simpan N pesan terakhir sebagai context
- `memory/long_term.py`: simpan fakta penting (nama user, preferensi) ke vector DB, retrieve saat relevan
- `emotion/emotion_engine.py`: klasifikasi emosi dari output LLM (bisa minta LLM mengeluarkan tag emosi eksplisit, lihat API & Architecture doc)

### Langkah 6 — Migrasi ke lokal (saat pindah ke PC deployment)
- Ganti `llm_client.py` agar bisa switch antara mode "cloud" dan "local" (Ollama/llama.cpp) lewat config
- Uji beban resource di spek deployment (RTX 5060 8GB, RAM 12GB)

## 4. Instruksi khusus untuk Antigravity (AI coding agent)

Ketika membangun proyek ini, ikuti aturan berikut:

1. **Bangun satu langkah dalam Roadmap per sesi.** Jangan generate seluruh sistem sekaligus.
2. **Selalu buat kode yang bisa dijalankan & ditest secara terpisah** sebelum lanjut ke langkah berikutnya.
3. **Baca `NAIRA_AI_PERSONALITY_BIBLE.md` sebelum menulis prompt template LLM** — jangan mengarang personality sendiri.
4. **Baca `NAIRA_AI_API_ARCHITECTURE.md` sebelum membuat skema komunikasi** antara backend dan frontend.
5. **Jangan hardcode API key** — selalu pakai environment variable / `.env` file (tambahkan ke `.gitignore`).
6. Jika ragu pilih Live2D vs Unity 3D, default ke jalur **Live2D + VTube Studio** karena lebih cepat untuk MVP solo dev.
7. Tulis komentar kode dalam Bahasa Indonesia atau Inggris sederhana (developer masih pemula di coding).

## 5. Environment variables yang dibutuhkan

```
LLM_PROVIDER=cloud            # cloud | local
LLM_API_KEY=your_api_key_here
LLM_MODEL=claude-sonnet-...   # sesuaikan
TTS_MODEL_PATH=./models/tts/
STT_MODEL_SIZE=base           # tiny/base/small untuk STT ringan di dev
VECTOR_DB_PATH=./data/vector_store/
SQLITE_DB_PATH=./data/NAIRA.db
```


---

## 6. Autonomous Companion Development

Untuk fitur perception/autonomy, gunakan `NAIRA_AI_PERCEPTION_AUTONOMY_SPECIFICATION.md` sebagai kontrak tambahan.

### Struktur folder tambahan

```text
NAIRA-ai/
├── backend/
│   ├── perception/
│   │   ├── screen_capture.py
│   │   ├── window_monitor.py
│   │   ├── audio_monitor.py
│   │   └── vision.py
│   ├── world/
│   │   └── world_state.py
│   ├── events/
│   │   ├── detector.py
│   │   └── schemas.py
│   ├── attention/
│   │   └── attention_manager.py
│   ├── agent/
│   │   ├── orchestrator.py
│   │   ├── planner.py
│   │   └── tool_registry.py
│   ├── tools/
│   │   ├── filesystem.py
│   │   ├── applications.py
│   │   ├── browser.py
│   │   └── ...
│   └── games/
│       ├── generic.py
│       ├── roblox.py
│       └── ...
```

Jangan memasukkan semua logic autonomy ke `main.py`.

### Roadmap tambahan

#### Langkah 7 — Context sensing
- active window detection;
- process detection;
- World State;
- structured logging.

#### Langkah 8 — Event system
- event schemas;
- event detector;
- event priority;
- cooldown.

#### Langkah 9 — Attention Manager
- decide `ignore | observe | remember | speak | ask | act`;
- test agar NAIRA tidak spam.

#### Langkah 10 — Proactive response
- event → LLM;
- gunakan Personality Bible;
- gunakan response parser lama;
- kirim hasil melalui WebSocket lama.

#### Langkah 11 — Screen perception
- screen capture;
- active-window capture;
- optional OCR;
- vision model hanya saat dibutuhkan.

#### Langkah 12 — Game awareness
- generic signals;
- game adapters;
- mulai dari satu game;
- jangan menganggap data yang tidak tersedia sebagai fakta.

#### Langkah 13 — Controlled tools
- tool registry;
- permission system;
- filesystem/app/browser tools;
- audit log.

### Vertical slice wajib

Sebelum membangun full autonomy, Antigravity harus berhasil menjalankan:

```text
Active Window
→ Event
→ Attention Manager
→ Ollama
→ Existing Response Parser
→ TTS
→ Existing Avatar Pipeline
```

Jika vertical slice ini belum stabil, jangan lanjut ke continuous vision atau multi-game awareness.


---

## 8. Context-Aware Core

Recommended structure:

```text
backend/
├── sensing/
│   ├── observations.py
│   ├── sensor_fusion.py
│   └── confidence.py
├── world/
│   ├── world_model.py
│   ├── state_transition.py
│   └── schemas.py
├── state/
│   ├── inner_state.py
│   ├── user_state.py
│   └── behavior_state.py
├── routing/
│   └── model_router.py
└── ...
```

Implementation order:
1. observation schemas
2. window/process sensors
3. Sensor Fusion
4. World Model
5. state transitions
6. Inner State
7. Attention integration
8. Model Router
9. voice delivery parameters
10. episodic memory callbacks

Do not start with camera or multi-game vision before World Model and confidence are stable.

Read `NAIRA_AI_WORLD_MODEL_INNER_STATE_SENSOR_FUSION.md` before implementing these subsystems.
