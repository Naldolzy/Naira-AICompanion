"""
Perception Loop — background async loop utama.
Vertical slice: window → world_state → event → attention → LLM → speak (via WS)
(spec §7, §8 rule #2 - jangan taruh di main.py)
"""
from __future__ import annotations
import asyncio
import json
import logging
import time
from typing import Optional, Set

from .window_watcher import get_active_window_async
from .world_state import WorldState, infer_activity, FactStatus
from .event_detector import EventDetector, PerceivedEvent
from .attention_manager import AttentionManager
from .privacy_filter import is_sensitive_context, get_privacy_reason
from .screen_capture import capture_screen_b64, can_capture
from .micro_reaction import get_micro_reaction, has_pool
from .behavior_state import get_behavior_manager
from backend.emotion.inner_state import get_inner_state, update_inner_state

logger = logging.getLogger(__name__)


# ── Singleton state ───────────────────────────────────────────────────────────
_world_state       = WorldState()
_previous_state:   Optional[WorldState] = None
_event_detector    = EventDetector()
# Baca tuning dari config/.env saat startup
def _build_attention_manager() -> AttentionManager:
    try:
        from backend.config import settings
        return AttentionManager(
            min_speak_interval      = settings.PERCEPTION_MIN_SPEAK_INTERVAL,
            repeated_event_cooldown = settings.PERCEPTION_EVENT_COOLDOWN,
            session_speak_limit     = settings.PERCEPTION_SESSION_LIMIT,
        )
    except Exception:
        return AttentionManager()  # fallback ke default

_attention_manager = _build_attention_manager()
_is_running        = False
_enabled           = True          # bisa di-toggle via API
_screen_enabled    = True          # toggle screen capture / vision via API
_rate_limit_until  = 0.0           # timestamp — skip semua LLM call sampai waktu ini
_RATE_LIMIT_BACKOFF = 60.0         # detik backoff saat kena 429

# User-active gate: pause proactive saat user sedang/baru berinteraksi
_user_active_until: float = 0.0    # timestamp — skip proactive sampai waktu ini
_USER_ACTIVE_PAUSE  = 60.0         # detik jeda setelah user send/receive pesan (naik 30→60)

# LLM busy gate: blokir spontan saat NAIRA sedang generate response untuk user
_naira_llm_busy: bool = False

# WebSocket clients (diisi dari main.py / api/chat.py)
_ws_clients: Set = set()


def register_ws_client(ws) -> None:
    _ws_clients.add(ws)

def unregister_ws_client(ws) -> None:
    _ws_clients.discard(ws)


def get_world_state() -> WorldState:
    return _world_state

def set_enabled(value: bool) -> None:
    global _enabled
    _enabled = value
    logger.info(f"[Perception] {'Aktif' if value else 'Nonaktif'}")

def is_enabled() -> bool:
    return _enabled

def set_screen_enabled(value: bool) -> None:
    """Toggle screen capture / vision LLM on or off."""
    global _screen_enabled
    _screen_enabled = value
    logger.info(f"[Vision] Screen capture {'Aktif' if value else 'Nonaktif'}")

def is_screen_enabled() -> bool:
    return _screen_enabled


def set_attention_config(
    session_limit: Optional[int] = None,
    min_speak_interval: Optional[float] = None,
    event_cooldown: Optional[float] = None,
) -> dict:
    """
    Update AttentionManager tuning at runtime (tanpa restart server).
    Berguna untuk adjust dari UI/API sesuai preferensi user.
    """
    if session_limit is not None:
        _attention_manager.session_speak_limit = session_limit
    if min_speak_interval is not None:
        _attention_manager.min_speak_interval = min_speak_interval
    if event_cooldown is not None:
        _attention_manager.repeated_event_cooldown = event_cooldown
    return get_attention_config()


def get_attention_config() -> dict:
    """Return current AttentionManager config."""
    return {
        "session_speak_limit":     _attention_manager.session_speak_limit,
        "min_speak_interval_s":    _attention_manager.min_speak_interval,
        "event_cooldown_s":        _attention_manager.repeated_event_cooldown,
        "importance_threshold":    _attention_manager.importance_threshold,
        **_attention_manager.get_session_info(),
    }


def notify_user_active() -> None:
    """
    Dipanggil setiap kali user berinteraksi (kirim pesan, dll).
    Pause semua proactive speak selama _USER_ACTIVE_PAUSE detik.
    """
    global _user_active_until
    _user_active_until = time.time() + _USER_ACTIVE_PAUSE
    logger.debug(f"[Perception] User active — pause proactive {_USER_ACTIVE_PAUSE}s")


def set_llm_busy(busy: bool) -> None:
    """
    Dipanggil dari chat.py saat NAIRA mulai/selesai generate response.
    Saat busy=True, semua spontan di-block agar tidak tabrakan.
    """
    global _naira_llm_busy
    _naira_llm_busy = busy
    logger.debug(f"[Perception] LLM busy: {busy}")


def is_llm_busy() -> bool:
    """Cek apakah LLM sedang memproses request user."""
    return bool(_naira_llm_busy)


def update_conversation_state(
    user_msg: Optional[str] = None,
    naira_msg: Optional[str] = None,
    naira_mood: Optional[str] = None,
) -> None:
    """Dipanggil dari chat handler setiap kali ada interaksi."""
    global _world_state
    now = time.time()
    if user_msg:
        _world_state.last_user_message = user_msg
        _world_state.last_interaction_at = now
        _world_state.interaction_mode = "chatting"
        # User kirim pesan → pause semua proactive + update inner state
        notify_user_active()
        update_inner_state(user_spoke=True, activity=_world_state.user_activity)
        get_behavior_manager().determine(_world_state, get_inner_state())
    if naira_msg:
        _world_state.last_naira_message = naira_msg
        _world_state.naira_last_spoke_at = now
        _attention_manager.record_spoke(naira_msg)
    if naira_mood:
        _world_state.naira_mood = naira_mood


async def _broadcast_speak(
    text: str,
    emotion: str = "neutral",
    audio_url: Optional[str] = None,
) -> None:
    """Kirim pesan proaktif ke semua WS client yang terhubung."""
    global _ws_clients
    if not _ws_clients:
        return
    payload = json.dumps({
        "type": "speak",
        "payload": {
            "text":       text,
            "emotion":    emotion,
            "audio_url":  audio_url,
            "duration_ms": 0,
            "source":     "perception",
        }
    })
    dead = set()
    for ws in list(_ws_clients):
        try:
            await ws.send_text(payload)
        except Exception:
            dead.add(ws)
    # Gunakan difference_update (in-place) bukan -= agar tidak ada scoping bug
    _ws_clients.difference_update(dead)


async def _handle_event(event: PerceivedEvent) -> None:
    """
    Proses satu event: attention gate → LLM → TTS → speak.
    Import lazy agar tidak circular import di startup.
    """
    global _rate_limit_until  # deklarasi di awal agar tidak UnboundLocalError

    decision = _attention_manager.evaluate(event, _world_state)
    logger.info(f"[ATTENTION] {decision.to_dict()}")

    # Update inner state berdasarkan event
    update_inner_state(
        event_type=event.event_type,
        activity=_world_state.user_activity,
    )

    # Update behavior state
    get_behavior_manager().determine(_world_state, get_inner_state())

    if not decision.should_speak:
        # ── Micro-reaction path: reaksi singkat tanpa LLM ────────────────────
        if has_pool(event.event_type):
            micro = get_micro_reaction(event.event_type)
            if micro:
                micro_text, micro_emotion = micro
                try:
                    from backend.voice.tts import get_tts
                    import asyncio as _asyncio
                    tts = get_tts()
                    audio_url = None
                    if tts.is_available:
                        audio_path = await tts.synthesize(micro_text, emotion=micro_emotion)
                        if audio_path:
                            audio_url = tts.get_audio_url(audio_path)
                    await _broadcast_speak(micro_text, micro_emotion, audio_url=audio_url)
                    # Trigger VTS animasi untuk micro-reaction
                    _asyncio.create_task(_trigger_vts_for_proactive(micro_text, micro_emotion, audio_url))
                    logger.info(f"[MicroReact] Broadcast: '{micro_text}' ({micro_emotion})")
                except Exception as micro_err:
                    logger.debug(f"[MicroReact] TTS error: {micro_err}")
        return

    # ── Panggil LLM dengan context event ─────────────────────────────────────
    try:
        from backend.ai.llm_client import generate_response
        from backend.memory.short_term import get_session_memory
        from backend.voice.tts import get_tts

        # Double-check busy flag: bisa saja flag di-set SAAT kita await screenshot
        if _naira_llm_busy or time.time() < _user_active_until:
            logger.debug(f"[Perception] LLM busy/user-active saat hendak generate, abort spontan")
            return

        memory = get_session_memory()

        # ── Capture screenshot untuk context visual (jika enabled) ──────────
        screen_desc = None
        if _screen_enabled and can_capture():
            try:
                import asyncio as _asyncio2
                from .screen_capture import capture_screen_b64
                from backend.ai.vision_client import describe_screen
                image_b64 = await asyncio.get_event_loop().run_in_executor(
                    None, capture_screen_b64
                )
                if image_b64:
                    screen_desc = await describe_screen(
                        image_b64,
                        window_title=_world_state.active_window_title or "",
                        activity=_world_state.user_activity or "",
                    )
                    if screen_desc and "tidak terbaca" in screen_desc:
                        screen_desc = None
                    elif screen_desc:
                        logger.debug(f"[Event-Vision] {screen_desc[:80]}")
            except Exception as ve:
                logger.debug(f"[Event-Vision] Screenshot skip: {ve}")

        event_context = _build_event_prompt(event, screen_desc=screen_desc)
        if not event_context:
            logger.debug(f"[Perception] Event {event.event_type} tidak relevan, skip LLM")
            return

        history = memory.get_history()

        # Tambahkan pesan "sistem" ke history sementara
        temp_messages = history + [{"role": "user", "content": event_context}]

        # Inject inner state + behavior context
        inner    = get_inner_state()
        behavior = get_behavior_manager()

        # Anti-repeat: beritahu LLM apa yang terakhir diucapkan NAIRA
        last_naira = _world_state.last_naira_message or ""
        anti_repeat = ""
        if last_naira:
            anti_repeat = (
                f"PENTING: Terakhir kali lo nyeletuk lo bilang: \"{last_naira[:80]}\". "
                "JANGAN ulangi hal yang sama, jangan pakai topik atau framing yang mirip. "
                "Pilih angle yang benar-benar beda. "
            )

        extra_sys = (
            "NAIRA sekarang melihat konteks aktivitas user secara otomatis (bukan pesan user). "
            "Bereaksi dengan personality NAIRA yang penuh — tsundere, santai, gaul Jakarta. "
            "Jangan bilang 'gw tahu lo lagi' — langsung nyeletuk saja secara natural. "
            "Jika event BENAR-BENAR tidak relevan atau aneh, balas: "
            "{\"reply\": \"\", \"emotion\": \"neutral\"} tanpa teks lain.\n"
            f"{anti_repeat}"
            f"{inner.to_prompt_context()}\n"
            f"{behavior.to_prompt_context()}"
        )

        llm_result = await generate_response(temp_messages, extra_system=extra_sys)

        reply   = (llm_result.get("reply") or "").strip()
        emotion = llm_result.get("emotion", "neutral")

        if not reply:
            logger.debug(f"[Perception] LLM pilih diam untuk event {event.event_type}")
            return

        # ── Anti-duplicate: skip kalau mirip sama reply terakhir ──────────────
        if _attention_manager.is_duplicate_reply(reply):
            logger.debug(f"[Perception] Duplicate reply detected, skip: {reply[:40]!r}")
            return

        logger.info(f"[AGENT] proactive: {reply[:80]}... emotion={emotion}")

        # ── Generate TTS audio ─────────────────────────────────────────────────
        audio_url = None
        try:
            tts = get_tts()
            if tts.is_available:
                audio_path = await tts.synthesize(reply, emotion=emotion)
                if audio_path:
                    audio_url = tts.get_audio_url(audio_path)
        except Exception as tts_err:
            logger.warning(f"[Perception] TTS gagal: {tts_err}")

        # ── Broadcast ke semua WS client ──────────────────────────────────────
        await _broadcast_speak(reply, emotion, audio_url=audio_url)
        update_conversation_state(naira_msg=reply, naira_mood=emotion)

        # ── Trigger VTS animasi (lipsync + ekspresi) ───────────────────────────
        import asyncio as _asyncio
        _asyncio.create_task(_trigger_vts_for_proactive(reply, emotion, audio_url))

        # Simpan ke short-term memory agar ada konteks di chat berikutnya
        memory.add_assistant_message(reply)

    except (ConnectionError, TimeoutError) as net_err:
        # 429 di-raise sebagai ConnectionError("429 Too Many Requests...")
        if "429" in str(net_err) or "Too Many Requests" in str(net_err):
            _rate_limit_until = time.time() + _RATE_LIMIT_BACKOFF
            logger.warning(f"[Perception] Rate limit (429) — backoff {_RATE_LIMIT_BACKOFF}s")
        else:
            logger.debug(f"[Perception] API tidak tersedia, skip event: {net_err}")
    except Exception as e:
        logger.error(f"[Perception] LLM/event error: {e}")


async def _trigger_vts_for_proactive(reply: str, emotion: str, audio_url: str = None) -> None:
    """
    Trigger VTube Studio animasi (ekspresi + lipsync) untuk pesan proaktif.
    Mirror dari _trigger_vts_emotion di chat.py.
    """
    try:
        import sys
        from pathlib import Path
        fe_path = str(Path(__file__).parent.parent.parent / 'frontend-live2d')
        if fe_path not in sys.path:
            sys.path.insert(0, fe_path)

        from vts_bridge import get_vts_bridge
        from backend.emotion.emotion_engine import get_emotion_engine

        vts = get_vts_bridge()
        if not vts or not vts.is_connected:
            return

        # Set emotion + ambil live2d params
        engine = get_emotion_engine()
        emotion_state = engine.set_emotion(emotion)
        live2d_params = emotion_state.get("live2d_params", {})

        word_count     = len(reply.split())
        speak_duration = max(1.5, min(word_count / 2.5, 8.0))  # cap 8 detik

        logger.info(f"[VTS-Proactive] Animasi: emotion={emotion}, durasi={speak_duration:.1f}s")
        await vts.animate_speaking(
            emotion=emotion,
            face_params=live2d_params,
            duration=speak_duration,
            amplitude=0.70,   # lebih pelan dari response user (0.85)
            audio_curve=[],
            priority=0,       # eksplisit: spontan punya priority rendah
        )
    except Exception as e:
        logger.warning(f"[VTS-Proactive] Gagal trigger animasi: {e}")


def _build_event_prompt(event: PerceivedEvent, screen_desc: str = None) -> str:
    """
    Buat konteks singkat untuk LLM — gaya natural, bukan template kaku.
    Setiap event type punya nuansa berbeda sesuai personality NAIRA.
    screen_desc: deskripsi visual dari screenshot (opsional, dari vision LLM)
    """
    ws  = _world_state
    ctx = event.context
    app   = ctx.get("app") or ctx.get("game") or ws.active_application or "?"
    title = ctx.get("window_title") or ws.active_window_title or ""

    # Prefix visual jika ada screenshot description
    vision_hint = ""
    if screen_desc:
        vision_hint = f"Gw juga liat layarnya: {screen_desc}. "

    # ── APP CHANGED ──────────────────────────────────────────────────────────
    if event.event_type == "APPLICATION_CHANGED":
        from_act = ctx.get("prev_activity", "?")
        to_act   = ctx.get("activity", "?")
        to_app   = ctx.get("to", app)
        from_app = ctx.get("from", "?")

        if to_act == "coding":
            return (
                f"Gw notice lo baru buka {to_app}. {vision_hint}"
                f"Lo tadi di {from_app}. Mau ngoding? Nyeletuk dong sebagai NAIRA "
                f"yang tsundere — bisa nanya projectnya, ngeledek, atau pura-pura "
                f"nggak peduli tapi sebenernya penasaran. 1 kalimat singkat."
            )
        elif to_act == "gaming":
            return (
                f"Lo baru buka {to_app}! {vision_hint}"
                f"Tadi dari {from_app}. NAIRA mau komentar soal ini — "
                f"excited, iseng, atau nanya game apa itu. 1-2 kalimat kasual."
            )
        elif to_act == "browsing":
            return (
                f"Lo lagi buka {to_app}. {vision_hint}"
                f"Window: '{title}'. Reaksi natural NAIRA — iseng nanya atau komentar. "
                f"1 kalimat santai."
            )
        else:
            if not vision_hint:
                return ""
            return (
                f"Lo pindah dari {from_app} ke {to_app}. {vision_hint}"
                f"Komentar singkat kalau ada yang menarik, kalau nggak menarik "
                f'balas {{"reply": "", "emotion": "neutral"}}.'
            )

    # ── GAME STARTED ─────────────────────────────────────────────────────────
    elif event.event_type == "GAME_STARTED":
        return (
            f"Lo baru mulai main {app}! {vision_hint}"
            f"Window: '{title}'. NAIRA excited atau ngeledek soal gamenya. "
            f"1-2 kalimat, energik, sesuai personality tsundere."
        )

    # ── GAME CLOSED ──────────────────────────────────────────────────────────
    elif event.event_type == "GAME_CLOSED":
        return (
            f"Lo baru tutup {app}. {vision_hint}"
            f"Gimana tadi? NAIRA boleh nanya, komentar menang/kalah, atau bercanda. "
            f"Singkat, 1-2 kalimat."
        )

    # ── CODING IDLE ──────────────────────────────────────────────────────────
    elif event.event_type == "CODING_IDLE":
        min_idle = ctx.get("silence_min", 0)
        return (
            f"Lo udah {min_idle} menit diem di {app} (window: '{title}'). {vision_hint}"
            f"NAIRA boleh nyeletuk — nanya progress, ngeledek lo stuck, "
            f"atau semangatin dengan cara tsundere. "
            f"Gaya: 'eh masih hidup?', 'projectnya jalan?', 'gw bosen nunggu tau'. "
            f"1 kalimat natural."
        )

    # ── GAMING IDLE ──────────────────────────────────────────────────────────
    elif event.event_type == "GAMING_IDLE":
        min_idle = ctx.get("silence_min", 0)
        return (
            f"Lo {min_idle} menit main {app} tanpa ngobrol sama gw. {vision_hint}"
            f"NAIRA boleh nanya progress game, ikut excited, "
            f"atau pura-pura cemburu diignore. 1-2 kalimat kasual."
        )

    # ── BROWSING IDLE ────────────────────────────────────────────────────────
    elif event.event_type == "BROWSING_IDLE":
        min_idle = ctx.get("silence_min", 0)
        return (
            f"Lo {min_idle} menit scrolling di {app} (window: '{title}'). {vision_hint}"
            f"NAIRA boleh nanya lagi ngapain atau komentar iseng. 1 kalimat."
        )

    # ── LONG SILENCE / GENERAL IDLE ──────────────────────────────────────────
    elif event.event_type in ("LONG_SILENCE", "GENERAL_IDLE"):
        min_idle = ctx.get("silence_min", 0)
        current_app = ctx.get("app", ws.active_application or "?")
        return (
            f"Lo udah {min_idle} menit nggak ada kabar, terakhir di {current_app}. {vision_hint}"
            f"NAIRA boleh nyapa, ngajak ngobrol, nanya kemana, "
            f"atau nyeletuk random/curhat bosen ditinggal. 1-2 kalimat, personality NAIRA."
        )

    # ── ACTIVITY CHANGED (generic) ────────────────────────────────────────────
    elif event.event_type == "ACTIVITY_CHANGED":
        from_act = ctx.get('from', '?')
        to_act   = ctx.get('to', '?')
        app_name = ctx.get('app', '?')
        if not vision_hint:
            return ""
        return (
            f"Aktivitas lo berubah dari {from_act} ke {to_act} di {app_name}. {vision_hint}"
            f"Komentar singkat kalau ada yang menarik."
        )

    else:
        if not vision_hint:
            return ""
        return (
            f"Event: {event.event_type}. {vision_hint}"
            f"Reaksi singkat kalau relevan."
        )




# ── Screen Vision handler (Fase 9) ───────────────────────────────────────────
async def _handle_screen_vision() -> None:
    """
    Capture layar -> Vision LLM -> NAIRA bereaksi berdasarkan apa yang dilihat.
    Dipanggil sebagai background task setiap ~45 detik (dikontrol oleh can_capture()).

    Flow:
      1. Coba capture screenshot -> kirim ke vision LLM untuk deskripsi visual
      2. Jika capture gagal: fallback ke text context (window title + activity)
      3. Kirim deskripsi ke LLM untuk generate reaksi NAIRA
    """
    global _rate_limit_until  # deklarasi di awal agar tidak UnboundLocalError

    # Skip jika sedang dalam rate limit backoff
    if time.time() < _rate_limit_until:
        logger.debug("[Vision] Dalam rate limit backoff, skip")
        return

    # Skip jika NAIRA sedang generate response atau user baru aktif
    if _naira_llm_busy or time.time() < _user_active_until:
        logger.debug("[Vision] LLM busy / user active, skip vision spontan")
        return

    try:
        import asyncio as _asyncio
        from backend.ai.vision_client import describe_screen
        from backend.ai.llm_client import generate_response
        from backend.memory.short_term import get_session_memory
        from backend.voice.tts import get_tts

        title    = _world_state.active_window_title or ""
        activity = _world_state.user_activity or "unknown"
        app      = _world_state.active_application or ""

        # ── Step 1: Coba capture screenshot ──────────────────────────────────
        loop = _asyncio.get_event_loop()
        image_b64 = await loop.run_in_executor(None, capture_screen_b64)

        if not image_b64:
            # Screenshot gagal (non-interactive session) — log WARNING sekali
            logger.warning(
                "[Vision] Screenshot tidak bisa diambil (non-interactive session). "
                "Pastikan start_naira.bat dijalankan langsung dari CMD/Explorer, "
                "bukan dari terminal IDE. Fallback ke context-only mode."
            )
            # Fallback: gunakan text context saja (window title + activity)
            # Ini tetap berguna karena NAIRA bisa nyeletuk sesuai aktivitas
            screen_desc = None
        else:
            # ── Step 2: Kirim ke vision LLM untuk deskripsi visual ────────────
            screen_desc = await describe_screen(image_b64, window_title=title, activity=activity)
            if screen_desc and "tidak terbaca" in screen_desc:
                logger.debug(f"[Vision] Deskripsi tidak berguna: {screen_desc!r}")
                screen_desc = None
            elif screen_desc:
                logger.info(f"[Vision] Screenshot dianalisa: {screen_desc[:100]}")

        # ── Step 3: Buat context untuk LLM ───────────────────────────────────
        # Kalau ada deskripsi visual, pakai itu. Kalau tidak, pakai window title.
        if screen_desc:
            # Vision berhasil — NAIRA punya info visual yang kaya
            screen_event_msg = (
                f"[SYSTEM-VISION: NAIRA melihat layar user secara langsung. "
                f"Deskripsi visual: {screen_desc}. "
                f"App: '{app}'. Window: '{title}'. Aktivitas: {activity}. "
                f"Bereaksi natural berdasarkan apa yang NAIRA lihat — 1 kalimat."
                f"Jika tidak ada yang menarik, balas: {{\"reply\": \"\", \"emotion\": \"neutral\"}}.]"
            )
            extra_sys = (
                "NAIRA bisa melihat layar user secara langsung. "
                "Bereaksi natural terhadap apa yang dia lihat — comment spontan, "
                "tanya soal apa yang user lagi kerjain, atau komentar iseng. "
                "Jangan bilang 'gw lihat di layar lo...' — langsung nyeletuk natural saja. "
                "Jika tidak ada yang menarik, balas: {\"reply\": \"\", \"emotion\": \"neutral\"}."
            )
        else:
            # Fallback text-only — hanya pakai window title + activity
            # Hanya trigger kalau ada info yang cukup spesifik (bukan 'unknown')
            if activity == "unknown" and not title:
                logger.debug("[Vision] Tidak ada cukup context untuk text-only mode, skip")
                return

            # Buat context yang lebih kaya dari window title
            title_hint = f"(window: '{title}')" if title else ""
            screen_event_msg = (
                f"[SYSTEM-KONTEKS: NAIRA tidak bisa lihat layar langsung saat ini. "
                f"Tapi dari sistem, user terdeteksi sedang {activity} {title_hint}. "
                f"App aktif: '{app}'. "
                f"Nyeletuk sesuai aktivitas itu — singkat, 1 kalimat, personality NAIRA. "
                f"Jika tidak relevan, balas: {{\"reply\": \"\", \"emotion\": \"neutral\"}}.]"
            )
            extra_sys = (
                "NAIRA sekarang punya info aktivitas user dari sistem (bukan pesan user). "
                "Bereaksi natural sesuai aktivitas — tsundere, gaul, singkat. "
                "Jika tidak ada yang relevan untuk dikomentari, DIAM SAJA "
                "(balas: {\"reply\": \"\", \"emotion\": \"neutral\"}). "
                "JANGAN paksa nyeletuk kalau nggak relevan."
            )
            logger.debug(f"[Vision] Text-only context: activity={activity} app={app} title={title[:50]}")

        # ── Step 4: Generate reaksi NAIRA via LLM ────────────────────────────
        memory  = get_session_memory()
        history = memory.get_history()

        temp_messages = history + [{"role": "user", "content": screen_event_msg}]
        llm_result    = await generate_response(temp_messages, extra_system=extra_sys)

        reply   = (llm_result.get("reply") or "").strip()
        emotion = llm_result.get("emotion", "neutral")

        if not reply:
            logger.debug("[Vision] NAIRA memilih diam")
            return

        # Anti-duplicate check
        if _attention_manager.is_duplicate_reply(reply):
            logger.debug(f"[Vision] Duplicate reply, skip: {reply[:40]!r}")
            return

        mode = 'vision' if screen_desc else 'context'
        logger.info(f"[Vision/{mode}] NAIRA: {reply[:80]} | emotion={emotion}")

        # ── Step 5: TTS + Broadcast ───────────────────────────────────────────
        audio_url = None
        try:
            tts = get_tts()
            if tts.is_available:
                audio_path = await tts.synthesize(reply, emotion=emotion)
                if audio_path:
                    audio_url = tts.get_audio_url(audio_path)
        except Exception as tts_err:
            logger.warning(f"[Vision] TTS gagal: {tts_err}")

        await _broadcast_speak(reply, emotion, audio_url=audio_url)
        update_conversation_state(naira_msg=reply, naira_mood=emotion)
        memory.add_assistant_message(reply)

        import asyncio as _aio
        _aio.create_task(_trigger_vts_for_proactive(reply, emotion, audio_url))

    except (ConnectionError, TimeoutError) as net_err:
        if "429" in str(net_err) or "Too Many Requests" in str(net_err):
            _rate_limit_until = time.time() + _RATE_LIMIT_BACKOFF
            logger.warning(f"[Vision] Rate limit (429) — backoff {_RATE_LIMIT_BACKOFF}s")
        else:
            logger.debug(f"[Vision] API tidak tersedia: {net_err}")
    except Exception as e:
        logger.debug(f"[Vision] Error (non-fatal): {e}")


# ── Main perception loop ──────────────────────────────────────────────────────
async def perception_loop(interval_seconds: float = 3.0) -> None:
    """
    Background loop utama — jalan setiap interval_seconds.
    Tidak dipanggil dari main.py secara langsung, tapi via asyncio.create_task().
    """
    global _world_state, _previous_state, _is_running
    _is_running = True
    logger.info(f"[Perception] Loop started (interval={interval_seconds}s)")

    while True:
        try:
            if not _enabled:
                await asyncio.sleep(interval_seconds)
                continue

            # ── OBSERVE ───────────────────────────────────────────────────────
            obs = await get_active_window_async()
            logger.debug(
                f"[PERCEPTION] app={obs.application!r} "
                f"title={obs.window_title!r} proc={obs.process!r}"
            )

            # ── UPDATE WORLD STATE ────────────────────────────────────────────
            if obs.application:
                _world_state.update("active_application", obs.application, "window")
            if obs.window_title:
                _world_state.update("active_window_title", obs.window_title, "window")
            if obs.process:
                _world_state.update("active_process", obs.process, "process")

            activity = infer_activity(obs.process)
            _world_state.update("user_activity", activity, "process")

            # ── DETECT EVENTS ─────────────────────────────────────────────────
            events = _event_detector.detect(_previous_state, _world_state)

            # ── PRIVACY CHECK — skip jika window sensitif ──────────────────────
            title   = _world_state.active_window_title
            process = _world_state.active_process
            if is_sensitive_context(title, process):
                reason = get_privacy_reason(title, process)
                logger.debug(f"[Perception] Privacy mode aktif ({reason}) — skip semua event")
                _previous_state = _world_state.copy()
                await asyncio.sleep(interval_seconds)
                continue

            # ── RATE LIMIT CHECK — backoff saat kena 429 ──────────────────────
            if time.time() < _rate_limit_until:
                remaining = round(_rate_limit_until - time.time())
                logger.debug(f"[Perception] Rate limit backoff, sisa {remaining}s")
                _previous_state = _world_state.copy()
                await asyncio.sleep(interval_seconds)
                continue

            # ── USER ACTIVE GATE — jangan nyerocos saat user lagi interact ──────
            if time.time() < _user_active_until:
                remaining = round(_user_active_until - time.time())
                logger.debug(f"[Perception] User active, pause proactive sisa {remaining}s")
                _previous_state = _world_state.copy()
                await asyncio.sleep(interval_seconds)
                continue

            # ── LLM BUSY GATE — jangan tabrakan saat NAIRA lagi generate ─────────
            if _naira_llm_busy:
                logger.debug("[Perception] NAIRA sedang generate response, skip spontan")
                _previous_state = _world_state.copy()
                await asyncio.sleep(interval_seconds)
                continue

            # ── PROCESS EVENTS (attention → LLM → speak) ──────────────────────
            for event in events:
                await _handle_event(event)

            # ── SCREEN VISION (Fase 9) ──────────────────────────────────────────
            # Hanya jalan saat user tidak aktif (jangan tabrakan dengan chat)
            if _screen_enabled and can_capture() and time.time() >= _user_active_until:
                asyncio.create_task(_handle_screen_vision())

            _previous_state = _world_state.copy()

        except asyncio.CancelledError:
            logger.info("[Perception] Loop dihentikan.")
            _is_running = False
            return
        except Exception as e:
            logger.error(f"[Perception] Unexpected error: {e}")

        await asyncio.sleep(interval_seconds)
