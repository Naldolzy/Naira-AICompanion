"""
Event Detector — membandingkan World State sebelumnya vs sekarang,
menghasilkan event terstruktur ketika ada perubahan signifikan.
(spec §5)

v2: tambah persistent-activity events (coding/gaming idle nyeletuk)
"""
from __future__ import annotations
import time
import uuid
import logging
from dataclasses import dataclass, field
from typing import Optional, List
from .world_state import WorldState

logger = logging.getLogger(__name__)


# ── Event dataclass ───────────────────────────────────────────────────────────
@dataclass
class PerceivedEvent:
    event_type:  str
    source:      str
    confidence:  float          # 0.0 – 1.0
    importance:  float          # 0.0 – 1.0
    context:     dict = field(default_factory=dict)
    event_id:    str  = field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:8]}")
    timestamp:   float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "event_id":   self.event_id,
            "event_type": self.event_type,
            "source":     self.source,
            "confidence": self.confidence,
            "importance": self.importance,
            "timestamp":  self.timestamp,
            "context":    self.context,
        }


# ── Importance scores per event type ─────────────────────────────────────────
_IMPORTANCE: dict[str, float] = {
    "APPLICATION_STARTED":      0.5,
    "APPLICATION_CHANGED":      0.65,
    "GAME_STARTED":             0.85,
    "GAME_CLOSED":              0.7,
    "USER_STARTED_TYPING":      0.2,
    "USER_STOPPED_TYPING":      0.1,
    "LONG_SILENCE":             0.7,
    "USER_SPEECH_DETECTED":     0.8,
    "ACTIVITY_CHANGED":         0.6,
    "NAIRA_IDLE_TRIGGER":       0.4,
    # Persistent activity events (user masih di app yg sama tapi diam)
    "CODING_IDLE":              0.65,  # diam di VS Code
    "GAMING_IDLE":              0.7,   # diam main game
    "BROWSING_IDLE":            0.5,   # diam di browser
    "GENERAL_IDLE":             0.55,  # afk umum
}


def _make_event(
    event_type: str,
    source: str = "window",
    confidence: float = 0.9,
    context: Optional[dict] = None,
) -> PerceivedEvent:
    importance = _IMPORTANCE.get(event_type, 0.4)
    return PerceivedEvent(
        event_type=event_type,
        source=source,
        confidence=confidence,
        importance=importance,
        context=context or {},
    )


# ── Event Detector ────────────────────────────────────────────────────────────
class EventDetector:
    """
    Membandingkan state sebelumnya dengan state sekarang.
    Menghasilkan list PerceivedEvent jika ada perubahan signifikan.

    v2: juga deteksi "persistent activity" — user masih di activity
    yang sama tapi sudah lama diam (idle while coding, idle while gaming).
    """

    # Threshold berapa lama (detik) sebelum trigger idle per aktivitas
    # Dinaikkan biar nggak spam nyeletuk setiap bentar
    IDLE_THRESHOLDS = {
        "coding":   15 * 60,  # 15 menit diam di VS Code
        "gaming":   12 * 60,  # 12 menit diam main game
        "browsing": 20 * 60,  # 20 menit diam di browser
        "other":    15 * 60,  # 15 menit aktivitas lain
        "unknown":  15 * 60,
    }

    def __init__(self) -> None:
        self._last_idle_event_at: dict[str, float] = {}  # activity → timestamp
        self._idle_repeat_cooldown = 20 * 60  # 20 menit sebelum idle nyeletuk lagi

    def detect(
        self,
        previous: Optional[WorldState],
        current: WorldState,
    ) -> List[PerceivedEvent]:
        events: List[PerceivedEvent] = []
        now = time.time()

        if previous is None:
            return events

        # ── 1. Application changed ────────────────────────────────────────────
        if (
            current.active_application
            and current.active_application != previous.active_application
        ):
            prev_app = previous.active_application or "?"
            curr_app = current.active_application

            if current.user_activity == "gaming" and previous.user_activity != "gaming":
                events.append(_make_event(
                    "GAME_STARTED", source="window", confidence=0.85,
                    context={
                        "game": curr_app,
                        "window_title": current.active_window_title,
                    }
                ))
            elif previous.user_activity == "gaming" and current.user_activity != "gaming":
                events.append(_make_event(
                    "GAME_CLOSED", source="window", confidence=0.85,
                    context={"game": prev_app}
                ))
            else:
                events.append(_make_event(
                    "APPLICATION_CHANGED", source="window", confidence=0.9,
                    context={
                        "from":          prev_app,
                        "to":            curr_app,
                        "window_title":  current.active_window_title,
                        "activity":      current.user_activity,
                        "prev_activity": previous.user_activity,
                    }
                ))

        # ── 2. Activity category changed ──────────────────────────────────────
        if (
            current.user_activity != previous.user_activity
            and not any("APPLICATION" in e.event_type or "GAME" in e.event_type for e in events)
        ):
            events.append(_make_event(
                "ACTIVITY_CHANGED", source="window", confidence=0.75,
                context={
                    "from":     previous.user_activity,
                    "to":       current.user_activity,
                    "app":      current.active_application,
                }
            ))

        # ── 3. Persistent activity idle (user diam lama di activity tertentu) ─
        silence_sec = now - current.last_interaction_at if current.last_interaction_at else 0
        activity    = current.user_activity
        threshold   = self.IDLE_THRESHOLDS.get(activity, 5 * 60)
        last_idle   = self._last_idle_event_at.get(activity, 0.0)

        if (
            silence_sec > threshold
            and (now - last_idle) > self._idle_repeat_cooldown
            and current.active_application  # harus ada app yang terdeteksi
            and not events  # jangan overlap dgn app change event
        ):
            idle_event_map = {
                "coding":   "CODING_IDLE",
                "gaming":   "GAMING_IDLE",
                "browsing": "BROWSING_IDLE",
            }
            event_type = idle_event_map.get(activity, "GENERAL_IDLE")
            events.append(_make_event(
                event_type, source="system", confidence=0.95,
                context={
                    "app":          current.active_application,
                    "window_title": current.active_window_title,
                    "silence_min":  round(silence_sec / 60, 1),
                    "activity":     activity,
                }
            ))
            self._last_idle_event_at[activity] = now

        # ── 4. Long silence (>5 menit, general AFK) ──────────────────────────
        elif (
            silence_sec > 5 * 60
            and not events
            and (now - self._last_idle_event_at.get("general_silence", 0)) > self._idle_repeat_cooldown
        ):
            events.append(_make_event(
                "LONG_SILENCE", source="system", confidence=1.0,
                context={
                    "silence_min": round(silence_sec / 60, 1),
                    "app":         current.active_application,
                    "activity":    activity,
                }
            ))
            self._last_idle_event_at["general_silence"] = now

        if events:
            for e in events:
                logger.info(
                    f"[EVENT] {e.event_type} confidence={e.confidence:.2f} "
                    f"importance={e.importance:.2f} ctx={e.context}"
                )

        return events
