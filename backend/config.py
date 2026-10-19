"""
config.py — Konfigurasi environment untuk NAIRA AI Backend
Semua setting diambil dari environment variable / file .env
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file dari root proyek
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


class Settings:
    # === LLM Settings ===
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "cloud")  # cloud | local | 9router | openrouter
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")
    LLM_API_KEY_BACKUP: str = os.getenv("LLM_API_KEY_BACKUP", "")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "qwen/qwen3.8-27b")
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "")

    # === 9Router Settings ===
    NINEROUTER_API_KEY: str   = os.getenv("NINEROUTER_API_KEY", "")
    NINEROUTER_BASE_URL: str  = os.getenv("NINEROUTER_BASE_URL", "http://localhost:20128/v1")
    NINEROUTER_CHAT_COMBO: str   = os.getenv("NINEROUTER_CHAT_COMBO", "AI-Companion")
    NINEROUTER_VISION_COMBO: str = os.getenv("NINEROUTER_VISION_COMBO", "AI-Companion")

    # === 9Router TTS Settings ===
    # TTS via 9Router /v1/audio/speech (OpenAI-compatible endpoint)
    # Set NINEROUTER_TTS_ENABLED=true untuk aktifkan (default: true jika NINEROUTER_API_KEY ada)
    NINEROUTER_TTS_ENABLED: bool = os.getenv("NINEROUTER_TTS_ENABLED", "true").lower() == "true"
    # Model TTS yang dipakai. Cek daftar via GET /v1/models/tts di 9Router
    # Provider yang terkoneksi di screenshot: ElevenLabs, Fish Audio, NVIDIA NIM
    # Format: "<provider>/<model>" — contoh: "elevenlabs/eleven_flash_v2_5"
    # Jika kosong, NAIRA akan auto-detect model pertama yang berhasil
    NINEROUTER_TTS_MODEL: str = os.getenv("NINEROUTER_TTS_MODEL", "")
    # Voice ID — bergantung provider.
    # ElevenLabs: voice ID string (21m00Tcm4TlvDq8ikWAM = Rachel)
    # OpenAI-style: alloy/echo/fable/onyx/nova/shimmer
    # Fish Audio: reference_id audio
    # Edge TTS: id-ID-GadisNeural
    NINEROUTER_TTS_VOICE: str = os.getenv("NINEROUTER_TTS_VOICE", "alloy")
    # Timeout TTS request ke 9Router (detik)
    NINEROUTER_TTS_TIMEOUT: float = float(os.getenv("NINEROUTER_TTS_TIMEOUT", "20"))

    # === Naira PC TTS Settings (LAN) ===
    # Service TTS lokal yang berjalan di PC desktop via jaringan rumah.
    # Set NAIRA_TTS_BASE_URL ke IP LAN PC, misalnya http://192.168.1.50:8765
    # JANGAN hardcode IP di sini — isi di file .env masing-masing.
    # Jika NAIRA_TTS_ENABLED=false atau BASE_URL kosong, engine ini dilewati.
    NAIRA_TTS_ENABLED: bool = os.getenv("NAIRA_TTS_ENABLED", "false").lower() == "true"
    NAIRA_TTS_BASE_URL: str = os.getenv("NAIRA_TTS_BASE_URL", "")  # Contoh: http://192.168.1.50:8765
    NAIRA_TTS_TIMEOUT_SECONDS: float = float(os.getenv("NAIRA_TTS_TIMEOUT_SECONDS", "120"))
    NAIRA_TTS_CONNECT_TIMEOUT_SECONDS: float = float(os.getenv("NAIRA_TTS_CONNECT_TIMEOUT_SECONDS", "3"))
    NAIRA_TTS_FORMAT: str = os.getenv("NAIRA_TTS_FORMAT", "wav")
    NAIRA_TTS_VOICE_ID: str = os.getenv("NAIRA_TTS_VOICE_ID", "naira_original")
    # Token autentikasi opsional — harus sama dengan TTS_API_TOKEN di PC .env
    # Kosongkan di kedua perangkat untuk nonaktifkan autentikasi
    NAIRA_TTS_API_TOKEN: str = os.getenv("NAIRA_TTS_API_TOKEN", "")



    # === Vision LLM Settings ===
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    # gemini-2.0-flash dan gemini-1.5-flash support multimodal (teks + gambar)
    # gemini-3.6-flash TIDAK support vision — jangan pakai untuk screen capture!
    GEMINI_VISION_MODEL: str = os.getenv("GEMINI_VISION_MODEL", "gemini-2.0-flash")
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_VISION_MODEL: str = os.getenv("OLLAMA_VISION_MODEL", "")  # kosong = disabled

    # === OpenRouter Settings ===
    # openrouter.ai — satu API key untuk ratusan model (GPT-4, Claude, Llama, dll.)
    # Daftar gratis di https://openrouter.ai, banyak model gratis tersedia
    OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "")
    # Model chat default via OpenRouter (isi salah satu yang gratis/murah)
    # Contoh gratis: "meta-llama/llama-3.3-70b-instruct:free"
    #                "microsoft/phi-4-reasoning:free"
    #                "qwen/qwen3-235b-a22b:free"
    OPENROUTER_CHAT_MODEL: str = os.getenv("OPENROUTER_CHAT_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
    # Model vision via OpenRouter (untuk camera/screen vision)
    # Contoh gratis: "qwen/qwen2.5-vl-72b-instruct:free"
    #                "google/gemini-flash-1.5-8b"
    OPENROUTER_VISION_MODEL: str = os.getenv("OPENROUTER_VISION_MODEL", "qwen/qwen2.5-vl-72b-instruct:free")

    # === Perception / Autonomy Tuning ===
    PERCEPTION_SESSION_LIMIT: int        = int(os.getenv("PERCEPTION_SESSION_LIMIT", "3"))
    PERCEPTION_MIN_SPEAK_INTERVAL: float = float(os.getenv("PERCEPTION_MIN_SPEAK_INTERVAL", "180"))
    PERCEPTION_EVENT_COOLDOWN: float     = float(os.getenv("PERCEPTION_EVENT_COOLDOWN", "480"))

    # === STT Settings ===
    STT_MODEL_SIZE: str = os.getenv("STT_MODEL_SIZE", "base")  # tiny/base/small

    # === TTS Settings ===
    TTS_MODEL_PATH: str = os.getenv("TTS_MODEL_PATH", str(ROOT_DIR / "models" / "tts"))
    # Priority TTS engine (comma-separated). "auto" = deteksi otomatis berdasarkan hardware.
    # Urutan default: 9router,chatterbox,f5tts,elevenlabs,edge_tts,gtts,pyttsx3
    # Contoh custom: TTS_PRIORITY=edge_tts,9router,gtts (paksa Edge TTS dulu)
    TTS_PRIORITY: str = os.getenv("TTS_PRIORITY", "auto")

    # === ElevenLabs Settings ===
    ELEVENLABS_API_KEY: str = os.getenv("ELEVENLABS_API_KEY", "")
    ELEVENLABS_VOICE_ID: str = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")

    # === Database Settings ===
    SQLITE_DB_PATH: str = os.getenv("SQLITE_DB_PATH", str(ROOT_DIR / "data" / "naira.db"))
    VECTOR_DB_PATH: str = os.getenv("VECTOR_DB_PATH", str(ROOT_DIR / "data" / "vector_store"))

    # === Server Settings ===
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    DEBUG: bool = os.getenv("DEBUG", "true").lower() == "true"

    # === Memory Settings ===
    SHORT_TERM_MEMORY_SIZE: int = int(os.getenv("SHORT_TERM_MEMORY_SIZE", "15"))

    # === Audio Settings ===
    AUDIO_OUTPUT_DIR: str = str(ROOT_DIR / "data" / "audio_temp")


settings = Settings()

# Buat folder yang dibutuhkan kalau belum ada
for folder in [
    Path(settings.SQLITE_DB_PATH).parent,
    Path(settings.VECTOR_DB_PATH),
    Path(settings.AUDIO_OUTPUT_DIR),
    Path(settings.TTS_MODEL_PATH),
]:
    folder.mkdir(parents=True, exist_ok=True)
