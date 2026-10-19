"""
emotion_engine.py -- Emotion Engine untuk NAIRA AI
Menerima emotion tag dari LLM, menghasilkan parameter avatar dan intensitas emosi
"""

import time
from typing import Optional


# Daftar emotion yang valid (sinkron dengan Personality Bible)
VALID_EMOTIONS = {
    "neutral",
    "playful",
    "smug",
    "caring",
    "pouty",
    "excited",
    "flustered",
}

# Mapping emotion -> NAIRA CUSTOM PARAMETER NAMES
# Semua pakai prefix Naira* karena VTS tidak punya face tracker aktif (input_count=0)
# User perlu bind setiap param ini ke Live2D param di VTS Model Settings
LIVE2D_EMOTION_PARAMS: dict[str, dict] = {
    "neutral": {
        "NairaEyeLOpen":  1.0,
        "NairaEyeROpen":  1.0,
        "NairaMouthForm": 0.0,
        "NairaBrowLY":    0.0,
        "NairaBrowRY":    0.0,
        "NairaCheek":     0.0,
        "NairaEyeSmileL": 0.0,
        "NairaEyeSmileR": 0.0,
    },
    "playful": {
        "NairaEyeLOpen":  0.85,
        "NairaEyeROpen":  0.85,
        "NairaMouthForm": 0.9,   # senyum lebar
        "NairaBrowLY":    0.5,   # alis naik = iseng
        "NairaBrowRY":    0.5,
        "NairaCheek":     0.3,
        "NairaEyeSmileL": 0.65,
        "NairaEyeSmileR": 0.65,
    },
    "smug": {
        # FIX: EyeROpen tidak terlalu rendah supaya fade ke neutral cepat kembali normal
        # Mata kanan: squint ringan via EyeOpen (0.78), tanpa EyeSmile (hindari konflik)
        # Mata kiri: normal + EyeSmile 0.65 untuk efek asimetris smug
        "NairaEyeLOpen":  0.9,
        "NairaEyeROpen":  0.78,  # squint ringan — lebih cepat balik normal saat fade
        "NairaMouthForm": 0.9,   # senyum puas
        "NairaBrowLY":    0.5,   # alis sebelah naik
        "NairaBrowRY":   -0.4,   # alis sebelah turun = arrogant
        "NairaCheek":     0.0,
        "NairaEyeSmileL": 0.65,  # hanya mata kiri yang EyeSmile
        "NairaEyeSmileR": 0.0,   # mata kanan squint via EyeOpen saja
    },
    "caring": {
        "NairaEyeLOpen":  0.9,
        "NairaEyeROpen":  0.9,
        "NairaMouthForm": 0.7,   # senyum lembut
        "NairaBrowLY":    0.3,
        "NairaBrowRY":    0.3,
        "NairaCheek":     0.3,
        "NairaEyeSmileL": 0.5,
        "NairaEyeSmileR": 0.5,
    },
    "pouty": {
        "NairaEyeLOpen":  0.85,
        "NairaEyeROpen":  0.85,
        "NairaMouthForm": -0.85,  # CEMBERUT KUAT — harus keliatan
        "NairaBrowLY":    0.6,    # alis naik manja
        "NairaBrowRY":    0.6,
        "NairaCheek":     0.2,    # sedikit puff pipi
        "NairaEyeSmileL": 0.0,
        "NairaEyeSmileR": 0.0,
    },
    "excited": {
        "NairaEyeLOpen":  1.0,
        "NairaEyeROpen":  1.0,
        "NairaMouthForm": 1.0,   # senyum maksimal
        "NairaBrowLY":    0.7,
        "NairaBrowRY":    0.7,
        "NairaCheek":     0.4,
        "NairaEyeSmileL": 0.9,
        "NairaEyeSmileR": 0.9,
    },
    "flustered": {
        # FIX: EyeOpen 0.65 + EyeSmile 0.3 bisa konflik → naikkan EyeOpen ke 0.75
        # supaya transisi ke EyeSmile lebih natural di Live2D
        "NairaEyeLOpen":  0.75,
        "NairaEyeROpen":  0.75,
        "NairaMouthForm": 0.4,
        "NairaBrowLY":    0.4,
        "NairaBrowRY":    0.4,
        "NairaCheek":     1.0,   # BLUSH MAKSIMAL
        "NairaEyeSmileL": 0.25,
        "NairaEyeSmileR": 0.25,
    },
}



# Durasi default sebelum kembali ke neutral (dalam detik)
EMOTION_DURATION: dict[str, float] = {
    "neutral": 0.0,      # Permanent sampai berubah
    "playful": 5.0,
    "smug": 4.0,
    "caring": 8.0,
    "pouty": 4.0,
    "excited": 6.0,
    "flustered": 5.0,
}


class EmotionEngine:
    """
    State machine emosi untuk NAIRA.
    Menerima emotion tag, menghasilkan parameter avatar.
    """

    def __init__(self):
        self.current_emotion: str = "neutral"
        self.previous_emotion: str = "neutral"
        self.intensity: float = 1.0
        self._emotion_start_time: float = time.time()
        self._transition_duration_ms: int = 300  # Durasi lerp transisi (ms)

    def set_emotion(self, emotion_tag: str, text_context: str = "") -> dict:
        """
        Set emosi baru dari tag LLM.
        Menghitung intensitas dari konteks teks (capslock/tanda seru).
        
        Return dict berisi semua info emosi untuk dikirim ke frontend.
        """
        # Validasi emotion tag
        emotion = emotion_tag.lower() if emotion_tag else "neutral"
        if emotion not in VALID_EMOTIONS:
            emotion = "neutral"

        # Hitung intensitas dari konteks teks
        intensity = self._calculate_intensity(text_context)

        # Update state
        self.previous_emotion = self.current_emotion
        self.current_emotion = emotion
        self.intensity = intensity
        self._emotion_start_time = time.time()

        return self.get_current_state()

    def _calculate_intensity(self, text: str) -> float:
        """
        Hitung intensitas emosi dari konteks teks.
        - Capslock -> intensitas naik
        - Tanda seru banyak -> intensitas naik
        - Teks pendek -> intensitas sedang
        """
        if not text:
            return 0.8

        intensity = 0.8  # Default

        # Tanda seru menambah intensitas
        exclamation_count = text.count("!")
        intensity += min(exclamation_count * 0.05, 0.15)

        # Teks ALL CAPS menambah intensitas
        upper_ratio = sum(1 for c in text if c.isupper()) / max(len(text), 1)
        if upper_ratio > 0.5:
            intensity += 0.1

        return min(intensity, 1.0)

    def get_current_state(self) -> dict:
        """
        Kembalikan state emosi saat ini sebagai dict.
        Termasuk parameter Live2D yang sudah dikalikan dengan intensitas.
        """
        base_params = LIVE2D_EMOTION_PARAMS.get(
            self.current_emotion,
            LIVE2D_EMOTION_PARAMS["neutral"]
        )

        # Apply intensitas ke parameter (kecuali eye open yang harus full)
        adjusted_params = {}
        for param, value in base_params.items():
            if param.endswith("Open"):
                # Eye open tidak perlu scaling intensitas
                adjusted_params[param] = value
            else:
                # Lerp antara nilai neutral (0) dan nilai emosi berdasarkan intensitas
                adjusted_params[param] = round(value * self.intensity, 3)

        return {
            "emotion": self.current_emotion,
            "previous_emotion": self.previous_emotion,
            "intensity": round(self.intensity, 3),
            "transition_ms": self._transition_duration_ms,
            "duration_s": EMOTION_DURATION.get(self.current_emotion, 5.0),
            "live2d_params": adjusted_params,
        }

    def maybe_return_to_neutral(self) -> Optional[dict]:
        """
        Cek apakah sudah waktunya kembali ke neutral.
        Panggil ini secara periodik (misal setiap detik).
        Return state baru jika transisi, None jika belum.
        """
        if self.current_emotion == "neutral":
            return None

        duration = EMOTION_DURATION.get(self.current_emotion, 5.0)
        if duration <= 0:
            return None

        elapsed = time.time() - self._emotion_start_time
        if elapsed >= duration:
            return self.set_emotion("neutral")

        return None

    def __repr__(self) -> str:
        return f"<EmotionEngine emotion={self.current_emotion} intensity={self.intensity:.2f}>"


# Singleton instance
_emotion_engine = EmotionEngine()


def get_emotion_engine() -> EmotionEngine:
    """Ambil instance emotion engine global."""
    return _emotion_engine
