"""
World State — snapshot konteks user saat ini.
Bukan long-term memory. State ini di-reset saat server restart.
Setiap fakta harus memiliki source yang jelas (spec 2.3).

Phase 10: tambah confidence layer (OBSERVED/INFERRED/UNKNOWN) per spec §3–4.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class FactStatus(Enum):
    OBSERVED = "observed"    # langsung dari sensor (window title, process)
    INFERRED = "inferred"    # disimpulkan dari beberapa signal
    UNKNOWN  = "unknown"     # tidak diketahui


@dataclass
class WorldFact:
    """
    Satu fakta dalam World Model dengan confidence dan status.
    confidence: 0.0–1.0 (1.0 = pasti)
    """
    value:      object
    confidence: float       = 1.0
    status:     FactStatus  = FactStatus.OBSERVED
    source:     str         = ""
    updated_at: float       = field(default_factory=time.time)

    def is_reliable(self, min_confidence: float = 0.65) -> bool:
        return self.confidence >= min_confidence and self.status != FactStatus.UNKNOWN

    def to_dict(self) -> dict:
        return {
            "value":      self.value,
            "confidence": round(self.confidence, 2),
            "status":     self.status.value,
            "source":     self.source,
        }


@dataclass
class WorldState:
    # Informasi window/aplikasi aktif
    active_application: Optional[str] = None
    active_window_title: Optional[str] = None
    active_process: Optional[str] = None

    # Kategori aktivitas user — sekarang pakai WorldFact untuk confidence
    _activity_fact: WorldFact = field(
        default_factory=lambda: WorldFact("unknown", 0.5, FactStatus.UNKNOWN, "init")
    )
    user_activity: str = "unknown"   # shortcut string (backward compat)
    interaction_mode: str = "silent" # chatting, silent, voice

    # Informasi percakapan
    last_user_message: Optional[str] = None
    last_naira_message: Optional[str] = None
    last_interaction_at: float = 0.0  # unix timestamp

    # State NAIRA
    naira_mood: str = "neutral"
    naira_energy: float = 0.7
    naira_last_spoke_at: float = 0.0

    # Source tracking per field (spec 2.3)
    sources: dict = field(default_factory=dict)

    # Metadata
    updated_at: float = field(default_factory=time.time)

    def update(self, key: str, value, source: str) -> None:
        """Update satu field dengan mencatat source-nya."""
        if hasattr(self, key):
            setattr(self, key, value)
            self.sources[key] = source
            self.updated_at = time.time()

    def set_activity(
        self,
        activity: str,
        confidence: float = 1.0,
        status: FactStatus = FactStatus.OBSERVED,
        source: str = "window_watcher",
    ) -> None:
        """Set aktivitas dengan confidence (Phase 10)."""
        self._activity_fact = WorldFact(activity, confidence, status, source)
        self.user_activity  = activity
        self.sources["user_activity"] = source
        self.updated_at = time.time()

    def get_confident_activity(self, min_confidence: float = 0.65) -> Optional[str]:
        """
        Return aktivitas hanya jika confidence cukup tinggi.
        Return None jika tidak yakin (hindari false reaction).
        """
        if self._activity_fact.is_reliable(min_confidence):
            return self.user_activity
        return None

    def to_dict(self) -> dict:
        # Import lazy agar tidak circular di startup
        try:
            from backend.emotion.inner_state import get_inner_state
            inner = get_inner_state().to_dict()
        except Exception:
            inner = {}
        try:
            from backend.perception.behavior_state import get_behavior_manager
            behavior = get_behavior_manager().to_dict()
        except Exception:
            behavior = {}

        return {
            "timestamp": self.updated_at,
            "user": {
                "activity":         self.user_activity,
                "activity_fact":    self._activity_fact.to_dict(),
                "interaction_mode": self.interaction_mode,
            },
            "screen": {
                "application":  self.active_application,
                "window_title": self.active_window_title,
                "process":      self.active_process,
            },
            "conversation": {
                "last_user_message":  self.last_user_message,
                "last_naira_message": self.last_naira_message,
                "seconds_since_interaction": (
                    round(time.time() - self.last_interaction_at, 1)
                    if self.last_interaction_at else None
                ),
            },
            "naira": {
                "mood":     self.naira_mood,
                "energy":   self.naira_energy,
                "seconds_since_last_spoke": (
                    round(time.time() - self.naira_last_spoke_at, 1)
                    if self.naira_last_spoke_at else None
                ),
                "inner_state": inner,
                "behavior":    behavior,
            },
        }

    def copy(self) -> "WorldState":
        import copy as _copy
        return _copy.deepcopy(self)


# Map nama proses → kategori aktivitas
ACTIVITY_MAP: dict[str, str] = {
    # Gaming
    "robloxplayerbeta.exe": "gaming",
    "genshinimpact.exe":    "gaming",
    "steam.exe":            "gaming",
    "leagueclient.exe":     "gaming",
    "valorant.exe":         "gaming",
    "minecraft.exe":        "gaming",
    "eldenring.exe":        "gaming",
    # Coding
    "code.exe":             "coding",
    "cursor.exe":           "coding",
    "pycharm64.exe":        "coding",
    "idea64.exe":           "coding",
    "webstorm64.exe":       "coding",
    "devenv.exe":           "coding",
    # Browsing
    "chrome.exe":           "browsing",
    "firefox.exe":          "browsing",
    "msedge.exe":           "browsing",
    "opera.exe":            "browsing",
    # Media
    "vlc.exe":              "media",
    "spotify.exe":          "media",
    "mpv.exe":              "media",
    # Communication
    "discord.exe":          "chatting",
    "whatsapp.exe":         "chatting",
    "telegram.exe":         "chatting",
}


def infer_activity(process_name: Optional[str]) -> str:
    """Inferensi kategori aktivitas dari nama proses."""
    if not process_name:
        return "unknown"
    return ACTIVITY_MAP.get(process_name.lower(), "other")
