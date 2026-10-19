# NAIRA AI — Companion Virtual Berbasis Karakter

AI companion / virtual assistant berbasis karakter dengan kepribadian yang hidup, suara sendiri, dan ekspresi avatar real-time.

> Terinspirasi dari konsep AI VTuber seperti Neuro-sama, dibuat untuk solo dev dengan spek hardware terjangkau.

---

## 🚀 Quick Start (Fase 0 & 1 — Backend Teks Dulu)

### 1. Setup environment

```bash
# Clone / buka folder proyek
cd naira-ai-companion

# Buat virtual environment
python -m venv venv

# Aktifkan (Windows)
venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Buat file .env

```bash
copy .env.example .env
```

Edit file `.env`, isi minimal:
```
LLM_PROVIDER=cloud
LLM_API_KEY=sk-ant-xxxxx   # API key Claude/OpenAI/Gemini kamu
LLM_MODEL=claude-sonnet-4-5
```

### 3. Jalankan backend

```bash
python -m uvicorn backend.main:app --reload
```

Server akan jalan di: **http://localhost:8000**

### 4. Test chat via terminal

```bash
# Health check
curl http://localhost:8000/health

# Chat teks sederhana
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"text": "halo NAIRA!"}'
```

Atau buka **http://localhost:8000/docs** untuk Swagger UI interaktif.

---

## 📁 Struktur Proyek

```
naira-ai-companion/
├── backend/
│   ├── main.py                   # FastAPI entrypoint
│   ├── config.py                 # Konfigurasi env
│   ├── api/
│   │   └── chat.py               # REST + WebSocket chat handler
│   ├── ai/
│   │   ├── llm_client.py         # LLM wrapper (Claude/GPT/Gemini/Ollama)
│   │   ├── response_parser.py    # Parse output LLM
│   │   └── prompt_templates/
│   │       └── personality.md    # System prompt NAIRA (dari Personality Bible)
│   ├── memory/
│   │   ├── short_term.py         # Rolling buffer percakapan
│   │   └── long_term.py          # Vector DB (ChromaDB)
│   ├── emotion/
│   │   └── emotion_engine.py     # State machine emosi + Live2D params
│   ├── voice/
│   │   ├── stt.py                # Speech-to-text (faster-whisper)
│   │   └── tts.py                # Text-to-speech (gTTS/pyttsx3/XTTS)
│   └── database/
│       ├── models.py             # SQLAlchemy ORM models
│       └── db.py                 # Database connection
│
├── frontend-live2d/
│   └── vts_bridge.py             # VTube Studio WebSocket bridge
│
├── tests/
│   └── test_chat.py              # Test suite
│
├── docs/                         # Dokumen spesifikasi (MD files)
├── .env.example                  # Template environment variables
├── requirements.txt
└── README.md
```

---

## 🗺️ Roadmap Pembangunan

| Fase | Status | Deskripsi |
|---|---|---|
| **Fase 0** | ✅ Done | Fondasi — struktur folder, FastAPI, health check |
| **Fase 1** | ✅ Done | Chat loop teks — LLM + memory + emotion engine |
| **Fase 2** | 🔜 Selanjutnya | Suara — STT (faster-whisper) + TTS |
| **Fase 3** | 🔜 | Avatar — Live2D + VTube Studio bridge |
| **Fase 4** | 🔜 | Memory lanjut — long-term vector DB (ChromaDB) |
| **Fase 5** | 🔜 | Migrasi ke LLM lokal (Ollama di PC deployment) |
| **Fase 6** | 🔜 | Polish — chat livestream, screen reaction, dsb |

---

## 🔌 API Endpoints

| Method | Path | Fungsi |
|---|---|---|
| GET | `/health` | Cek server hidup |
| GET | `/` | Info singkat + link docs |
| POST | `/api/chat` | Chat teks (tanpa audio) |
| GET | `/api/memory/summary` | Lihat isi memory (debug) |
| POST | `/api/memory/reset` | Reset short-term memory |
| POST | `/api/memory/facts` | Tambah fakta ke long-term memory |
| WS | `/ws/chat` | WebSocket real-time chat |

### WebSocket Message Format

**Frontend → Backend:**
```json
{
  "type": "user_input",
  "payload": {
    "input_mode": "text",
    "text": "halo NAIRA!",
    "audio_base64": null
  }
}
```

**Backend → Frontend:**
```json
{
  "type": "speak",
  "payload": {
    "text": "halo juga! gw NAIRA~",
    "emotion": "playful",
    "audio_url": "/audio/response_123.mp3",
    "duration_ms": 2400
  }
}
```

---

## 💻 Hardware Requirements

### Development (laptop)
- CPU: Ryzen 5 6600H (atau setara)
- RAM: 8GB+ (16GB direkomendasikan)
- GPU: Tidak wajib — semua modul dev berjalan di CPU

### Deployment (target)
- GPU: RTX 5060 8GB (untuk LLM lokal quantized + TTS neural)
- RAM: 12GB+ 
- OS: Windows / Linux

---

## 🧪 Menjalankan Tests

```bash
# Install test dependencies
pip install pytest pytest-asyncio

# Jalankan semua test
pytest tests/ -v

# Test tanpa butuh API key (pakai mock)
pytest tests/test_chat.py -v -k "not live"
```

---

## 📚 Dokumen Spesifikasi

- [Master Specification](NAIRA_AI_MASTER_SPECIFICATION.md)
- [Developer Guide](NAIRA_AI_DEVELOPER_GUIDE.md)
- [Personality Bible](NAIRA_AI_PERSONALITY_BIBLE.md)
- [API Architecture](NAIRA_AI_API_ARCHITECTURE.md)
- [Memory, Emotion, Voice & Animation Guide](NAIRA_AI_MEMORY_EMOTION_VOICE_ANIMATION.md)

---

## ⚠️ Catatan Penting

- **Jangan commit file `.env`** — berisi API key sensitif
- **Voice cloning**: Pastikan hanya gunakan suara yang kamu punya hak pakainya
- **Batasan konten**: Fitur ledekan/sindiran NAIRA dibatasi — lihat Personality Bible untuk detail
