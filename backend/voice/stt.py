"""
stt.py — Speech-to-Text menggunakan faster-whisper untuk NAIRA AI
Konversi audio input (mic/file) menjadi teks
"""

import io
import base64
import tempfile
import os
from pathlib import Path
from typing import Optional

from backend.config import settings

# Import faster-whisper (opsional — skip jika belum install)
try:
    from faster_whisper import WhisperModel
    WHISPER_AVAILABLE = True
except ImportError:
    WHISPER_AVAILABLE = False
    print("[STT] faster-whisper tidak tersedia. Install: pip install faster-whisper")


class SpeechToText:
    """
    Wrapper faster-whisper untuk NAIRA.
    Optimized untuk CPU (laptop development tanpa CUDA).
    """

    def __init__(self, model_size: str = None):
        self.model_size = model_size or settings.STT_MODEL_SIZE
        self._model: Optional[object] = None
        self._loaded = False

    def load_model(self) -> bool:
        """
        Load model Whisper.
        Lazy load — model baru dimuat saat pertama kali dibutuhkan.
        """
        if self._loaded:
            return True

        if not WHISPER_AVAILABLE:
            print("[STT] faster-whisper tidak tersedia, skip load model")
            return False

        try:
            print(f"[STT] Loading Whisper model '{self.model_size}'...")
            print("[STT] (Pertama kali download bisa memakan waktu beberapa menit)")

            # Gunakan CPU karena laptop dev tidak ada CUDA
            # Di deployment (RTX 5060), bisa ganti ke device="cuda"
            self._model = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type="int8",  # Lebih hemat RAM di CPU
            )
            self._loaded = True
            print(f"[STT] Model Whisper '{self.model_size}' siap!")
            return True

        except Exception as e:
            print(f"[STT] Gagal load model: {e}")
            return False

    async def transcribe_file(self, audio_path: str) -> Optional[str]:
        """
        Transkripsi file audio menjadi teks.
        Mendukung: WAV, MP3, M4A, OGG, FLAC.
        """
        if not self.load_model():
            return None

        try:
            segments, info = self._model.transcribe(
                audio_path,
                language="id",  # Bahasa Indonesia
                beam_size=3,    # Trade-off speed vs accuracy (1=cepat, 5=akurat)
                vad_filter=True,  # Filter keheningan
            )

            # Gabung semua segment menjadi satu teks
            full_text = " ".join(seg.text.strip() for seg in segments)
            detected_lang = info.language if hasattr(info, "language") else "id"

            print(f"[STT] Transkripsi ({detected_lang}): {full_text[:100]}")
            return full_text.strip() or None

        except Exception as e:
            print(f"[STT] Gagal transkripsi file: {e}")
            return None

    async def transcribe_bytes(self, audio_bytes: bytes, format: str = "wav") -> Optional[str]:
        """
        Transkripsi audio dari bytes (untuk input WebSocket).
        """
        if not self.load_model():
            return None

        # Simpan ke file temp dulu (faster-whisper butuh file path)
        with tempfile.NamedTemporaryFile(suffix=f".{format}", delete=False) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name

        try:
            return await self.transcribe_file(tmp_path)
        finally:
            # Hapus file temp
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

    async def transcribe_base64(self, audio_base64: str, format: str = "wav") -> Optional[str]:
        """
        Transkripsi audio dari base64 string (untuk input WebSocket JSON).
        """
        try:
            audio_bytes = base64.b64decode(audio_base64)
            return await self.transcribe_bytes(audio_bytes, format=format)
        except Exception as e:
            print(f"[STT] Gagal decode base64 audio: {e}")
            return None

    @property
    def is_available(self) -> bool:
        return WHISPER_AVAILABLE

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def __repr__(self) -> str:
        status = "loaded" if self._loaded else "not loaded"
        return f"<SpeechToText model={self.model_size} {status}>"


# Singleton instance (lazy load)
_stt = SpeechToText()


def get_stt() -> SpeechToText:
    """Ambil instance STT global."""
    return _stt
