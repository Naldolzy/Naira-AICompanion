"""
short_term.py — Short-term memory (rolling buffer) untuk NAIRA AI
Menyimpan N pesan terakhir dalam sesi percakapan sebagai context untuk LLM
"""

from collections import deque
from typing import Optional

from backend.config import settings


class ShortTermMemory:
    """
    Buffer percakapan sementara dalam satu sesi.
    Simpan N pesan terakhir (user + assistant).
    """

    def __init__(self, max_turns: Optional[int] = None):
        # max_turns = jumlah pasang pesan (user + NAIRA) yang disimpan
        # Kalau 15 turn = 30 message object (15 user + 15 assistant)
        self.max_messages = (max_turns or settings.SHORT_TERM_MEMORY_SIZE) * 2
        self._buffer: deque[dict] = deque(maxlen=self.max_messages)

    def add_user_message(self, text: str) -> None:
        """Tambah pesan dari user ke buffer."""
        self._buffer.append({"role": "user", "content": text})

    def add_assistant_message(self, text: str) -> None:
        """Tambah pesan balasan NAIRA ke buffer."""
        self._buffer.append({"role": "assistant", "content": text})

    def get_history(self) -> list[dict]:
        """
        Kembalikan riwayat percakapan sebagai list message.
        Format kompatibel dengan semua LLM API (Claude, OpenAI, Gemini via adapter).
        """
        return list(self._buffer)

    def reset(self) -> None:
        """Reset buffer — hapus semua riwayat sesi ini."""
        self._buffer.clear()

    def message_count(self) -> int:
        """Jumlah message yang tersimpan saat ini."""
        return len(self._buffer)

    def is_empty(self) -> bool:
        """Cek apakah buffer kosong."""
        return len(self._buffer) == 0

    def get_last_user_message(self) -> Optional[str]:
        """Ambil pesan user terakhir (untuk keperluan retrieval long-term memory)."""
        for msg in reversed(list(self._buffer)):
            if msg["role"] == "user":
                return msg["content"]
        return None

    def __repr__(self) -> str:
        return f"<ShortTermMemory messages={self.message_count()}/{self.max_messages}>"


# Instance global per session (di production bisa di-scope per user/connection)
# Untuk MVP single-user, satu instance cukup
_default_memory = ShortTermMemory()


def get_session_memory() -> ShortTermMemory:
    """Ambil instance memory untuk sesi aktif (singleton untuk MVP)."""
    return _default_memory
