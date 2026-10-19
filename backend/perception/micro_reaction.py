"""
Micro-reactions — reaksi singkat NAIRA tanpa memanggil LLM.

Sesuai spec NAIRA_AI_WORLD_MODEL_INNER_STATE_SENSOR_FUSION.md §10.
Digunakan ketika event cukup menarik untuk bereaksi tapi tidak cukup
penting untuk generate full LLM response.

Contoh: "eh?", "wkwk", "hm...", "lah"
"""
from __future__ import annotations
import random
import time
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Pool micro-reactions per event type & activity
# Format: {event_type: [(text, emotion), ...]}
MICRO_REACTION_POOLS: dict[str, list[tuple[str, str]]] = {
    # App berpindah
    "APPLICATION_CHANGED": [
        ("hm?", "neutral"),
        ("eh pindah nih", "playful"),
        ("oke...", "neutral"),
    ],
    # Game mulai
    "GAME_STARTED": [
        ("eh main apa nih?", "excited"),
        ("ooh gaming nih", "playful"),
        ("wkwk akhirnya main juga", "smug"),
        ("gaskeun~", "excited"),
    ],
    # Game selesai/ditutup
    "GAME_CLOSED": [
        ("udah selesai?", "neutral"),
        ("capek gaming?", "caring"),
        ("balik kerja lagi deh", "smug"),
    ],
    # Diam pas coding
    "CODING_IDLE": [
        ("...nyangkut?", "playful"),
        ("wkwk bug apa lagi", "smug"),
        ("eh, masih ada kan?", "neutral"),
        ("mikir keras nih", "caring"),
    ],
    # Diam pas gaming
    "GAMING_IDLE": [
        ("...diignore lagi deh", "pouty"),
        ("halo?", "neutral"),
        ("sibuk amat sih", "playful"),
    ],
    # Diam pas browsing
    "BROWSING_IDLE": [
        ("nemu apa?", "curious"),
        ("lagi baca apa?", "neutral"),
    ],
    # AFK lama
    "LONG_SILENCE": [
        ("...masih ada?", "neutral"),
        ("halo?", "neutral"),
        ("hayooo ke mana aja", "pouty"),
    ],
    "GENERAL_IDLE": [
        ("eh?", "neutral"),
        ("masih di sini gw", "neutral"),
        ("...sepi", "caring"),
    ],
    # Aktivitas berubah (generic)
    "ACTIVITY_CHANGED": [
        ("oh, ganti nih", "neutral"),
        ("hmm", "neutral"),
    ],
}

# Cooldown per event type agar tidak spam
_last_micro_react: dict[str, float] = {}
_MICRO_COOLDOWN = 60.0   # detik antar micro-reaction untuk event yang sama
_MICRO_CHANCE   = 0.35   # 35% chance untuk micro-react (tidak selalu)


def get_micro_reaction(
    event_type: str,
    force: bool = False,
) -> Optional[tuple[str, str]]:
    """
    Return (text, emotion) untuk micro-reaction, atau None jika:
    - Event type tidak punya pool
    - Masih dalam cooldown
    - Random dice tidak jatuh (35% chance)

    Args:
        event_type: Tipe event (dari PerceivedEvent.event_type)
        force: Abaikan cooldown dan dice (untuk testing)

    Returns:
        (text, emotion) atau None
    """
    pool = MICRO_REACTION_POOLS.get(event_type)
    if not pool:
        return None

    now = time.time()

    # Cek cooldown
    last = _last_micro_react.get(event_type, 0.0)
    if not force and (now - last) < _MICRO_COOLDOWN:
        logger.debug(f"[MicroReact] {event_type} cooldown ({int(now - last)}s < {_MICRO_COOLDOWN}s)")
        return None

    # Dice roll
    if not force and random.random() > _MICRO_CHANCE:
        logger.debug(f"[MicroReact] {event_type} dice miss")
        return None

    # Pick random dari pool
    text, emotion = random.choice(pool)
    _last_micro_react[event_type] = now
    logger.info(f"[MicroReact] {event_type}: '{text}' ({emotion})")
    return text, emotion


def has_pool(event_type: str) -> bool:
    """Cek apakah event type punya micro-reaction pool."""
    return event_type in MICRO_REACTION_POOLS


def reset_cooldowns() -> None:
    """Reset semua cooldown (untuk testing)."""
    _last_micro_react.clear()
