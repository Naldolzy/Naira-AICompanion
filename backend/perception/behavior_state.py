"""
Behavior State — mode perilaku NAIRA berdasarkan world state + inner state.

Sesuai spec §7 NAIRA_AI_WORLD_MODEL_INNER_STATE_SENSOR_FUSION.md.
Pisahkan "mode perilaku" dari "emosi" — behavior state menentukan
threshold interaksi, bukan menggantikan kepribadian.
"""
from __future__ import annotations
import logging
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.perception.world_state import WorldState
    from backend.emotion.inner_state import InnerState

logger = logging.getLogger(__name__)


class BehaviorState(Enum):
    OBSERVING    = "observing"    # diam, amati — default
    CONVERSING   = "conversing"   # sedang chat aktif dengan user
    PLAYING      = "playing"      # user gaming → lebih playful/ledekan
    HELPING      = "helping"      # user coding → lebih supportif
    BROWSING     = "browsing"     # user browsing
    IDLE         = "idle"         # user AFK lama
    EXCITED      = "excited"      # sesuatu yang menarik terjadi

    def to_prompt_hint(self) -> str:
        """Deskripsi singkat untuk inject ke LLM prompt."""
        hints = {
            "observing":  "NAIRA sedang mengamati — netral, tidak terlalu aktif.",
            "conversing": "NAIRA sedang aktif ngobrol — responsif dan engaging.",
            "playing":    "User sedang gaming — NAIRA lebih playful, sering ngeledek, ikut semangat.",
            "helping":    "User sedang coding/kerja — NAIRA lebih supportif, sesekali semangatin.",
            "browsing":   "User sedang browsing — NAIRA santai, sesekali nanya.",
            "idle":       "User AFK — NAIRA iseng, mungkin nyeletuk atau nanya apakah masih ada.",
            "excited":    "Ada hal menarik — NAIRA antusias dan penasaran.",
        }
        return hints.get(self.value, "")


# Interrupt threshold modifier per behavior state
# Nilai < 1.0 = lebih mudah interrupt (speak threshold lebih rendah)
# Nilai > 1.0 = lebih susah interrupt user
BEHAVIOR_THRESHOLD_MODIFIER: dict[str, float] = {
    "observing":  1.0,
    "conversing": 0.7,   # sedang chat → lebih responsif
    "playing":    0.85,  # gaming → boleh nyeletuk lebih bebas
    "helping":    1.2,   # coding → jangan ganggu terlalu sering
    "browsing":   1.0,
    "idle":       0.6,   # AFK → boleh lebih sering nyeletuk
    "excited":    0.75,
}


class BehaviorStateManager:
    """Determine dan track behavior state NAIRA."""

    def __init__(self) -> None:
        self.current = BehaviorState.OBSERVING
        self._previous = BehaviorState.OBSERVING

    def determine(
        self,
        world_state: "WorldState",
        inner_state: "InnerState",
    ) -> BehaviorState:
        """
        Tentukan behavior state dari world state + inner state.
        Update self.current jika berubah.
        """
        activity   = getattr(world_state, "user_activity", "") or ""
        is_chatting = getattr(world_state, "interaction_mode", "") == "chatting"
        last_int    = getattr(world_state, "last_interaction_at", 0)

        import time
        now = time.time()
        idle_seconds = now - last_int if last_int else 9999

        # Prioritas atas ke bawah
        if is_chatting and idle_seconds < 60:
            new_state = BehaviorState.CONVERSING
        elif activity == "gaming":
            new_state = BehaviorState.PLAYING
        elif activity == "coding":
            new_state = BehaviorState.HELPING
        elif activity == "browsing":
            new_state = BehaviorState.BROWSING
        elif idle_seconds > 300:
            new_state = BehaviorState.IDLE
        elif inner_state.energy > 0.85 and inner_state.curiosity > 0.80:
            new_state = BehaviorState.EXCITED
        else:
            new_state = BehaviorState.OBSERVING

        if new_state != self.current:
            logger.info(f"[BehaviorState] {self.current.value} → {new_state.value}")
            self._previous = self.current
            self.current   = new_state

        return self.current

    def get_threshold_modifier(self) -> float:
        return BEHAVIOR_THRESHOLD_MODIFIER.get(self.current.value, 1.0)

    def to_prompt_context(self) -> str:
        hint = self.current.to_prompt_hint()
        return f"[BEHAVIOR-STATE: {self.current.value.upper()}. {hint}]" if hint else ""

    def to_dict(self) -> dict:
        return {
            "current":  self.current.value,
            "previous": self._previous.value,
            "threshold_modifier": self.get_threshold_modifier(),
        }


# Singleton
_behavior_manager = BehaviorStateManager()


def get_behavior_manager() -> BehaviorStateManager:
    return _behavior_manager
