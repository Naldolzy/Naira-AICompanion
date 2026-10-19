"""
Inner State — state internal NAIRA yang berubah gradual sepanjang sesi.

Sesuai spec §5 NAIRA_AI_WORLD_MODEL_INNER_STATE_SENSOR_FUSION.md.
Bukan pengganti Personality Bible — hanya lapisan tambahan yang mempengaruhi
intensitas, timing, dan nada bicara.
"""
from __future__ import annotations
import time
import math
import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class InnerState:
    """
    State internal NAIRA. Semua nilai float 0.0–1.0.

    - energy:        tinggi = bersemangat; rendah = lesu/ngantuk
    - curiosity:     tinggi = banyak nanya; rendah = pasif
    - social_energy: tinggi = mau ngobrol; rendah = malas interaksi
    - frustration:   tinggi = mulai jutek/sinis
    - warmth:        tinggi = lebih manja/caring; rendah = lebih blak-blakan
    - mood:          string label untuk LLM (turunan dari state numerik)
    """
    energy:        float = 0.75
    curiosity:     float = 0.70
    social_energy: float = 0.70
    frustration:   float = 0.05
    warmth:        float = 0.65
    mood:          str   = "neutral"

    # Tracking
    _last_updated_at: float = field(default_factory=time.time, repr=False)
    _interaction_count: int = field(default=0, repr=False)

    def _clamp(self, v: float) -> float:
        return max(0.0, min(1.0, v))

    def update(self, event_type: str = "", activity: str = "", user_spoke: bool = False) -> None:
        """Perbarui state berdasarkan event dan aktivitas."""
        # Natural decay menuju baseline (setiap update)
        self.energy        = self._clamp(self.energy        * 0.98 + 0.75 * 0.02)
        self.curiosity     = self._clamp(self.curiosity     * 0.99 + 0.70 * 0.01)
        self.social_energy = self._clamp(self.social_energy * 0.99 + 0.70 * 0.01)
        self.frustration   = self._clamp(self.frustration   * 0.95)  # decay lebih cepat
        self.warmth        = self._clamp(self.warmth        * 0.99 + 0.65 * 0.01)

        # Event-driven adjustments
        if event_type == "GAME_STARTED":
            self.energy    = self._clamp(self.energy    + 0.15)
            self.curiosity = self._clamp(self.curiosity + 0.10)

        elif event_type == "GAME_CLOSED":
            self.energy    = self._clamp(self.energy    - 0.05)

        elif event_type in ("LONG_SILENCE", "GENERAL_IDLE", "GAMING_IDLE", "BROWSING_IDLE"):
            self.social_energy = self._clamp(self.social_energy - 0.08)
            self.frustration   = self._clamp(self.frustration   + 0.03)

        elif event_type == "CODING_IDLE":
            self.curiosity = self._clamp(self.curiosity + 0.05)

        elif event_type == "APPLICATION_CHANGED":
            self.curiosity = self._clamp(self.curiosity + 0.03)

        # User interaksi → social energy naik, frustration turun
        if user_spoke:
            self._interaction_count += 1
            self.social_energy = self._clamp(self.social_energy + 0.12)
            self.frustration   = self._clamp(self.frustration   - 0.05)
            self.warmth        = self._clamp(self.warmth        + 0.05)

        # Activity modifier
        if activity == "gaming":
            self.energy = self._clamp(self.energy + 0.02)
        elif activity == "coding":
            self.curiosity = self._clamp(self.curiosity + 0.01)

        self._last_updated_at = time.time()
        self._recalculate_mood()

    def _recalculate_mood(self) -> None:
        """Hitung mood label dari state numerik."""
        if self.frustration > 0.6:
            self.mood = "pouty"
        elif self.energy > 0.85 and self.curiosity > 0.75:
            self.mood = "excited"
        elif self.social_energy < 0.35:
            self.mood = "neutral"
        elif self.warmth > 0.80:
            self.mood = "caring"
        elif self.energy > 0.75 and self.frustration < 0.15:
            self.mood = "playful"
        elif self.curiosity > 0.80:
            self.mood = "playful"
        else:
            self.mood = "neutral"

    def get_speak_threshold_modifier(self) -> float:
        """
        Return multiplier untuk speak threshold di AttentionManager.
        > 1.0 = lebih susah speak (social energy rendah)
        < 1.0 = lebih mudah speak (high energy)
        """
        # Social energy rendah → susah mau ngobrol
        social_factor = 1.0 + (0.7 - self.social_energy) * 0.5
        # Energy tinggi → lebih mau bereaksi
        energy_factor = 1.0 - (self.energy - 0.5) * 0.2
        return max(0.5, min(2.0, social_factor * energy_factor))

    def to_prompt_context(self) -> str:
        """Inject ke LLM system prompt sebagai deskripsi state internal."""
        energy_desc = "bersemangat" if self.energy > 0.7 else ("biasa" if self.energy > 0.4 else "lesu")
        social_desc = "mau ngobrol" if self.social_energy > 0.6 else "agak males ngobrol"
        warmth_desc = "lembut" if self.warmth > 0.7 else "blak-blakan"

        return (
            f"[INNER-STATE NAIRA saat ini: mood={self.mood}, "
            f"energi={energy_desc}, {social_desc}, {warmth_desc}. "
            f"Frustration: {'ada' if self.frustration > 0.4 else 'tidak ada'}. "
            f"Sesuaikan nada bicara dengan state ini, tapi tetap pakai personality yang sama.]"
        )

    def to_dict(self) -> dict:
        """Untuk API endpoint dan UI display."""
        return {
            "mood":          self.mood,
            "energy":        round(self.energy, 2),
            "curiosity":     round(self.curiosity, 2),
            "social_energy": round(self.social_energy, 2),
            "frustration":   round(self.frustration, 2),
            "warmth":        round(self.warmth, 2),
            "mood_emoji":    self._get_mood_emoji(),
        }

    def _get_mood_emoji(self) -> str:
        emojis = {
            "excited": "🌟",
            "playful": "😄",
            "caring":  "💕",
            "pouty":   "😤",
            "neutral": "😐",
        }
        return emojis.get(self.mood, "😐")


# Singleton — satu inner state per server instance
_inner_state = InnerState()


def get_inner_state() -> InnerState:
    return _inner_state


def update_inner_state(
    event_type: str = "",
    activity: str = "",
    user_spoke: bool = False,
) -> InnerState:
    """Update dan return inner state."""
    _inner_state.update(event_type=event_type, activity=activity, user_spoke=user_spoke)
    logger.debug(f"[InnerState] {_inner_state.to_dict()}")
    return _inner_state
