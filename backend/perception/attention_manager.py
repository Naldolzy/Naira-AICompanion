"""
Attention Manager — gate yang menentukan apakah NAIRA perlu bereaksi.
NAIRA harus punya alasan kuat sebelum berbicara (spec §6, §2.2).

Versi 2: tambah session limit (max 3 spontan per konteks), cooldown lebih panjang,
dan user-active gate untuk hindari tabrakan dengan input user.
"""
from __future__ import annotations
import time
import hashlib
import logging
from dataclasses import dataclass, field
from typing import Optional
from .event_detector import PerceivedEvent
from .world_state import WorldState

logger = logging.getLogger(__name__)


@dataclass
class AttentionDecision:
    decision:   str     # ignore | observe | remember | speak | ask | act
    priority:   float   # 0.0 – 1.0
    reason:     str
    event_id:   Optional[str] = None

    @property
    def should_speak(self) -> bool:
        return self.decision in ("speak", "ask")

    def to_dict(self) -> dict:
        return {
            "decision": self.decision,
            "priority": self.priority,
            "reason":   self.reason,
            "event_id": self.event_id,
        }


class AttentionManager:
    """
    Cooldown gate + importance filter + session limit.

    Defaults v2 (lebih ketat dari v1):
      min_speak_interval:        180 detik  (dari 8s)
      repeated_event_cooldown:   480 detik  (dari 30s)
      importance_threshold:      0.6        (dari 0.5)
      session_speak_limit:       3          (max nyeletuk per konteks)
      session_reset_interval:    600 detik  (reset counter tiap 10 menit)
    """

    def __init__(
        self,
        min_speak_interval: float = 180.0,
        repeated_event_cooldown: float = 480.0,
        high_priority_threshold: float = 0.8,
        importance_threshold: float = 0.6,
        session_speak_limit: int = 3,
        session_reset_interval: float = 600.0,
    ) -> None:
        self.min_speak_interval      = min_speak_interval
        self.repeated_event_cooldown = repeated_event_cooldown
        self.high_priority_threshold = high_priority_threshold
        self.importance_threshold    = importance_threshold
        self.session_speak_limit     = session_speak_limit
        self.session_reset_interval  = session_reset_interval

        self._last_spoke_at: float = 0.0
        self._recent_events: dict[str, float] = {}   # event_type → timestamp

        # Session speak counter — reset setiap session_reset_interval
        self._session_speak_count: int   = 0
        self._session_started_at:  float = time.time()
        self._session_context_key: str   = ""  # hash dari konteks aktif

        # Anti-duplicate: simpan hash 5 reply terakhir
        self._recent_replies: list[str] = []

    # ── Context tracking ───────────────────────────────────────────────────────

    def _get_context_key(self, world_state: WorldState) -> str:
        """Hash singkat dari konteks saat ini (app + aktivitas)."""
        ctx = f"{world_state.active_application}|{world_state.user_activity}"
        return hashlib.md5(ctx.encode()).hexdigest()[:8]

    def _reset_session_if_needed(self, world_state: WorldState) -> None:
        """Reset session counter jika konteks berubah atau interval berlalu."""
        now         = time.time()
        context_key = self._get_context_key(world_state)

        # Reset jika konteks ganti (user pindah app)
        if context_key != self._session_context_key:
            self._session_speak_count = 0
            self._session_started_at  = now
            self._session_context_key = context_key
            logger.debug(f"[ATTENTION] Session reset — konteks baru: {context_key}")
            return

        # Reset jika interval sudah lewat
        if now - self._session_started_at >= self.session_reset_interval:
            self._session_speak_count = 0
            self._session_started_at  = now
            logger.debug("[ATTENTION] Session reset — interval berlalu")

    # ── Main evaluate ──────────────────────────────────────────────────────────

    def evaluate(
        self,
        event: PerceivedEvent,
        world_state: WorldState,
    ) -> AttentionDecision:
        now = time.time()

        # ── 0. Reset session jika perlu ──────────────────────────────────────
        self._reset_session_if_needed(world_state)

        # ── 1. Cek apakah event yang sama baru saja terjadi ──────────────────
        last_same = self._recent_events.get(event.event_type, 0.0)
        if now - last_same < self.repeated_event_cooldown:
            return AttentionDecision(
                decision="observe",
                priority=event.importance * 0.3,
                reason=f"repeated_event_cooldown ({int(now - last_same)}s < {self.repeated_event_cooldown}s)",
                event_id=event.event_id,
            )

        # ── 2. Cek cooldown bicara (kecuali high priority) ───────────────────
        seconds_since_spoke = now - max(self._last_spoke_at, world_state.naira_last_spoke_at)
        if (
            seconds_since_spoke < self.min_speak_interval
            and event.importance < self.high_priority_threshold
        ):
            return AttentionDecision(
                decision="ignore",
                priority=0.0,
                reason=f"speak_cooldown ({int(seconds_since_spoke)}s < {self.min_speak_interval}s)",
                event_id=event.event_id,
            )

        # ── 3. Cek session speak limit ────────────────────────────────────────
        if self._session_speak_count >= self.session_speak_limit:
            return AttentionDecision(
                decision="observe",
                priority=0.0,
                reason=(
                    f"session_limit ({self._session_speak_count}/{self.session_speak_limit} "
                    f"dalam {int(now - self._session_started_at)}s)"
                ),
                event_id=event.event_id,
            )

        # ── 4. Cek importance threshold ───────────────────────────────────────
        if event.importance < self.importance_threshold:
            return AttentionDecision(
                decision="observe",
                priority=event.importance,
                reason=f"low_importance ({event.importance:.2f} < {self.importance_threshold})",
                event_id=event.event_id,
            )

        # ── 5. Cek confidence minimum ─────────────────────────────────────────
        if event.confidence < 0.6:
            return AttentionDecision(
                decision="observe",
                priority=event.importance * event.confidence,
                reason=f"low_confidence ({event.confidence:.2f})",
                event_id=event.event_id,
            )

        # ── 6. Semua gate lolos → SPEAK ───────────────────────────────────────
        priority = min(1.0, event.importance * event.confidence)
        self._recent_events[event.event_type] = now

        logger.info(
            f"[ATTENTION] decision=speak priority={priority:.2f} "
            f"event={event.event_type} session={self._session_speak_count+1}/{self.session_speak_limit}"
        )

        return AttentionDecision(
            decision="speak",
            priority=priority,
            reason=f"gates_passed ({event.event_type})",
            event_id=event.event_id,
        )

    # ── Post-speak tracking ────────────────────────────────────────────────────

    def record_spoke(self, reply: str = "") -> None:
        """Dipanggil setiap kali NAIRA selesai berbicara."""
        self._last_spoke_at = time.time()
        self._session_speak_count += 1

        # Simpan hash reply untuk anti-duplicate
        # Gunakan 100 char pertama (lebih sensitif dari 50)
        if reply:
            clean = " ".join(reply.lower().split())  # normalize whitespace+case
            reply_hash = hashlib.md5(clean[:100].encode()).hexdigest()[:12]
            self._recent_replies = ([reply_hash] + self._recent_replies)[:10]  # keep 10

    def is_duplicate_reply(self, reply: str) -> bool:
        """Cek apakah reply ini sama / sangat mirip dengan reply terbaru."""
        if not reply or not self._recent_replies:
            return False
        clean = " ".join(reply.lower().split())
        reply_hash = hashlib.md5(clean[:100].encode()).hexdigest()[:12]
        if reply_hash in self._recent_replies:
            return True
        # Cek juga 40-char prefix untuk mendeteksi kalimat yang cuma beda akhirnya
        prefix_hash = hashlib.md5(clean[:40].encode()).hexdigest()[:12]
        return prefix_hash in self._recent_replies

    def get_session_info(self) -> dict:
        """Debug info untuk API endpoint."""
        return {
            "session_speak_count": self._session_speak_count,
            "session_speak_limit": self.session_speak_limit,
            "session_context_key": self._session_context_key,
            "seconds_since_spoke": round(time.time() - self._last_spoke_at),
            "recent_event_types":  list(self._recent_events.keys()),
        }
