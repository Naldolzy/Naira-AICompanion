"""
user_profile.py — Profil user yang diingat NAIRA antar sesi
Menyimpan nama, preferensi, dan info penting lainnya ke file JSON lokal
"""

import json
import re
from pathlib import Path
from typing import Optional

PROFILE_PATH = Path("data/user_profile.json")

# Pattern untuk deteksi nama user secara cepat (tanpa LLM)
NAME_PATTERNS = [
    r"(?:nama\s+(?:gw|aku|saya|gue)\s+(?:adalah\s+|tuh\s+|itu\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?))",
    r"(?:(?:gw|aku|saya|gue)\s+namanya?\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?))",
    r"(?:panggil\s+(?:gw|aku|saya|gue)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?))",
    r"(?:(?:gw|aku|saya|gue)\s+(?:namanya?|dipanggil)\s+([A-Za-z]+(?:\s+[A-Za-z]+)?))",
]

# Kunci yang selalu diinjeksi ke setiap prompt
PROFILE_KEYS_PRIORITY = ["nama", "kota", "pekerjaan", "usia", "hobi"]


class UserProfile:
    """
    Profil user persistent untuk NAIRA.
    Data disimpan di data/user_profile.json dan diinjeksi ke setiap prompt.
    """

    def __init__(self):
        self._data: dict = {}
        self._load()

    def _load(self):
        """Load profil dari file JSON."""
        try:
            if PROFILE_PATH.exists():
                self._data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
                if self._data:
                    print(f"[UserProfile] Profil dimuat: {list(self._data.keys())}")
        except Exception as e:
            print(f"[UserProfile] Gagal load profil: {e}")
            self._data = {}

    def _save(self):
        """Simpan profil ke file JSON."""
        try:
            PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
            PROFILE_PATH.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
        except Exception as e:
            print(f"[UserProfile] Gagal simpan profil: {e}")

    def update(self, key: str, value: str) -> bool:
        """
        Update satu field profil.
        Return True jika ada perubahan.
        """
        key = key.lower().strip()
        value = value.strip()
        if not key or not value:
            return False
        if self._data.get(key) == value:
            return False
        self._data[key] = value
        self._save()
        print(f"[UserProfile] Update: {key} = {value!r}")
        return True

    def update_from_fact(self, fact: str) -> bool:
        """
        Coba parse fakta dari LLM dan simpan ke profil.
        Contoh: 'User bernama Naldo' → nama = Naldo
        """
        fact_lower = fact.lower()

        # Nama
        for pattern in [r"(?:user\s+)?bernama\s+([A-Za-z]+)", r"namanya\s+([A-Za-z]+)"]:
            m = re.search(pattern, fact, re.IGNORECASE)
            if m:
                return self.update("nama", m.group(1).strip().title())

        # Kota
        m = re.search(r"(?:tinggal\s+di|berdomisili\s+di|dari\s+kota)\s+([A-Za-z\s]+)", fact, re.IGNORECASE)
        if m:
            return self.update("kota", m.group(1).strip().title())

        # Pekerjaan / Kuliah
        m = re.search(r"(?:kuliah|bekerja|kerja|belajar)\s+(?:di\s+)?([A-Za-z\s]+)", fact, re.IGNORECASE)
        if m:
            return self.update("pekerjaan", m.group(1).strip().title())

        # Usia
        m = re.search(r"berusia\s+(\d+)\s*tahun", fact, re.IGNORECASE)
        if m:
            return self.update("usia", m.group(1) + " tahun")

        return False

    def try_detect_name(self, text: str) -> Optional[str]:
        """
        Coba deteksi nama user dari teks percakapan secara real-time (tanpa LLM).
        Return nama jika ditemukan, None jika tidak.
        """
        for pattern in NAME_PATTERNS:
            m = re.search(pattern, text, re.IGNORECASE)
            if m:
                candidate = m.group(1).strip().title()
                if 2 <= len(candidate) <= 30:  # Sanity check panjang nama
                    if self.update("nama", candidate):
                        return candidate
        return None

    @property
    def user_name(self) -> Optional[str]:
        """Nama user jika sudah diketahui."""
        return self._data.get("nama")

    def get(self, key: str, default=None):
        """Ambil satu field profil."""
        return self._data.get(key.lower(), default)

    def get_all(self) -> dict:
        """Ambil semua data profil."""
        return dict(self._data)

    def is_empty(self) -> bool:
        """True jika belum ada data profil sama sekali."""
        return len(self._data) == 0

    def format_for_prompt(self) -> str:
        """
        Format profil untuk disisipkan ke system prompt LLM.
        Diinjeksi sebelum setiap request ke LLM.
        """
        if not self._data:
            return ""

        lines = []
        # Prioritaskan field penting dulu
        for key in PROFILE_KEYS_PRIORITY:
            if key in self._data:
                label = {
                    "nama":       "Nama user",
                    "kota":       "Kota tinggal",
                    "pekerjaan":  "Pekerjaan/studi",
                    "usia":       "Usia",
                    "hobi":       "Hobi",
                }.get(key, key.capitalize())
                lines.append(f"- {label}: {self._data[key]}")

        # Field lain
        for key, val in self._data.items():
            if key not in PROFILE_KEYS_PRIORITY:
                lines.append(f"- {key.capitalize()}: {val}")

        return (
            "\n[Profil user yang sudah kamu kenal]\n"
            + "\n".join(lines)
            + "\n(Gunakan nama mereka saat ngobrol jika natural!)\n"
        )

    def __repr__(self) -> str:
        return f"<UserProfile keys={list(self._data.keys())}>"


# Singleton
_profile = UserProfile()


def get_user_profile() -> UserProfile:
    """Ambil instance user profile global."""
    return _profile
