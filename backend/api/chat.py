"""
chat.py -- Route handler untuk endpoint chat NAIRA AI
Handles: REST POST /api/chat dan WebSocket /ws/chat
"""

import json
import time
import asyncio
import os
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend.ai.llm_client import generate_response
from backend.ai.response_parser import format_for_websocket
from backend.ai.fact_extractor import extract_facts_from_conversation, should_extract_now
from backend.memory.short_term import get_session_memory
from backend.memory.long_term import get_long_term_memory
from backend.emotion.emotion_engine import get_emotion_engine
from backend.voice.tts import get_tts
from backend.voice.stt import get_stt
from backend.memory.user_profile import get_user_profile
from backend.database.db import get_db_session
from backend.database.models import ChatSession, ChatMessage

# Perception Layer
try:
    from backend.perception import perception_loop as _perc
    _PERCEPTION_AVAILABLE = True
except ImportError:
    _PERCEPTION_AVAILABLE = False
    _perc = None

# Import VTS bridge -- pakai sys.path yang sudah diset di main.py
try:
    from vts_bridge import get_vts_bridge
    _VTS_AVAILABLE = True
except ImportError:
    _VTS_AVAILABLE = False
    def get_vts_bridge(): return None

router = APIRouter()


# === Database Helpers ===

def _get_or_create_active_session(db) -> int:
    """Ambil ID sesi aktif atau buat sesi baru jika belum ada."""
    session = db.query(ChatSession).filter(ChatSession.is_active == True).order_by(ChatSession.started_at.desc()).first()
    if not session:
        session = ChatSession(is_active=True, message_count=0)
        db.add(session)
        db.flush()
    return session.id


def _save_chat_turn_to_db(user_text: str, assistant_text: str, emotion: str = "neutral", audio_path: str = None) -> None:
    """Simpan satu turn percakapan (user + assistant) ke database SQLite."""
    with get_db_session() as db:
        session_id = _get_or_create_active_session(db)

        msg_user = ChatMessage(
            session_id=session_id,
            role="user",
            content=user_text,
            created_at=datetime.utcnow()
        )
        db.add(msg_user)

        msg_asst = ChatMessage(
            session_id=session_id,
            role="assistant",
            content=assistant_text,
            emotion=emotion,
            audio_path=audio_path,
            created_at=datetime.utcnow()
        )
        db.add(msg_asst)

        session = db.query(ChatSession).filter(ChatSession.id == session_id).first()
        if session:
            session.message_count = (session.message_count or 0) + 2


# === Pydantic Models ===

class ChatRequest(BaseModel):
    """Schema request untuk POST /api/chat (teks saja, tanpa audio)."""
    text: str
    session_id: Optional[str] = None


class ChatResponse(BaseModel):
    """Schema response untuk POST /api/chat."""
    reply: str
    emotion: str
    audio_url: Optional[str] = None
    emotion_params: dict = {}
    processing_time_ms: int = 0


# === Helper Functions ===

async def process_user_input(text: str) -> dict:
    """
    Proses satu pesan user: context -> LLM -> parse -> emotion.
    Digunakan oleh REST dan WebSocket handler.
    """
    start_time = time.time()

    memory        = get_session_memory()
    ltm           = get_long_term_memory()
    emotion_engine = get_emotion_engine()
    profile       = get_user_profile()

    # 0. Deteksi nama user secara real-time (tanpa LLM)
    detected_name = profile.try_detect_name(text)
    if detected_name:
        print(f"[Profile] Nama user terdeteksi: {detected_name}")

    # 1. Ambil fakta relevan dari long-term memory
    relevant_facts = ltm.retrieve_relevant_facts(text, n_results=3)

    # 2. Buat context: profil user + fakta LTM disisipkan ke pesan
    augmented_text = text
    context_parts = []
    if not profile.is_empty():
        context_parts.append(profile.format_for_prompt())
    if relevant_facts:
        context_parts.append(ltm.format_context_injection(relevant_facts))
    if context_parts:
        augmented_text = "".join(context_parts) + "\nUser berkata: " + text

    # 3. Ambil riwayat short-term memory
    history = memory.get_history()

    # 4. Tambah pesan user ke history (teks asli, bukan augmented)
    memory.add_user_message(text)

    # 5. Panggil LLM dengan history + pesan augmented
    llm_messages = history + [{"role": "user", "content": augmented_text}]
    try:
        # Signal ke perception loop: NAIRA sedang mikir, blokir spontan
        from backend.perception.perception_loop import set_llm_busy
        set_llm_busy(True)
        llm_result = await generate_response(llm_messages)
    except (ConnectionError, TimeoutError) as llm_err:
        err_str = str(llm_err)
        if "429" in err_str or "rate limit" in err_str.lower():
            # 429 rate limit — kembalikan pesan fallback in-character
            print(f"[Chat] 429 rate limit hit — returning fallback response")
            return {
                "reply": "eh bentar deh, gw lagi overload nih. coba lagi sebentar ya?",
                "emotion": "pouty",
                "emotion_params": {},
                "audio_url": None,
                "processing_time_ms": 0,
            }
        raise  # re-raise untuk error lain
    finally:
        # Selalu release busy flag setelah LLM selesai (sukses/gagal)
        try:
            from backend.perception.perception_loop import set_llm_busy
            set_llm_busy(False)
        except Exception:
            pass

    reply_text  = llm_result.get("reply", "")
    emotion_tag = llm_result.get("emotion", "neutral")

    # 6. Simpan response NAIRA ke short-term memory
    memory.add_assistant_message(reply_text)

    # 7. Update emotion engine
    emotion_state = emotion_engine.set_emotion(emotion_tag, text_context=text)

    # 8. Generate audio TTS + analisis amplitudo untuk lip-sync
    audio_url      = None
    amplitude_curve = []
    try:
        tts = get_tts()
        if tts.is_available and reply_text:
            audio_path = await tts.synthesize(reply_text, emotion=emotion_tag)
            if audio_path:
                audio_url       = tts.get_audio_url(audio_path)
                amplitude_curve = tts.get_amplitude_curve(audio_path)
    except Exception as e:
        print(f"[TTS] Error saat generate audio: {e}")

    # 9. Auto-extract fakta ke long-term memory (setiap N turn, background)
    if should_extract_now():
        asyncio.create_task(_extract_and_save_facts(memory.get_history(), ltm, profile))

    # 10. Kirim ekspresi + lipsync ke VTube Studio (background, non-blocking)
    if _VTS_AVAILABLE:
        vts = get_vts_bridge()
        if vts and vts.is_connected and emotion_state.get("live2d_params"):
            # Gunakan panjang audio curve untuk durasi yang lebih akurat
            if amplitude_curve:
                speak_duration = max(2.0, len(amplitude_curve) / 30.0 + 0.5)
            else:
                word_count     = len(reply_text.split())
                speak_duration = max(2.5, word_count / 2.2)
            # Cancel task sebelumnya — finally block di animate_speaking TETAP berjalan
            # (set face_hold_end) sehingga ekspresi terakhir masih bertahan sebentar
            global _current_vts_task
            if _current_vts_task and not _current_vts_task.done():
                _current_vts_task.cancel()
            _current_vts_task = asyncio.create_task(_trigger_vts_emotion(
                vts, emotion_tag, emotion_state["live2d_params"],
                speak_duration, amplitude_curve
            ))

    # 11. Simpan turn percakapan ke SQLite database (chat_messages)
    try:
        _save_chat_turn_to_db(user_text=text, assistant_text=reply_text, emotion=emotion_tag, audio_path=audio_url)
    except Exception as db_err:
        print(f"[DB] Gagal simpan pesan ke database: {db_err}")

    processing_ms = int((time.time() - start_time) * 1000)

    return {
        "reply":              reply_text,
        "emotion":            emotion_tag,
        "emotion_params":     emotion_state,
        "audio_url":          audio_url,
        "processing_time_ms": processing_ms,
    }

async def _extract_and_save_facts(history: list[dict], ltm, profile=None) -> None:
    """
    Background task: ekstrak fakta dari percakapan, simpan ke LTM,
    dan update profil user jika ada info baru.
    """
    try:
        facts = await extract_facts_from_conversation(history)
        for fact in facts:
            saved = ltm.save_fact(fact)
            if saved:
                print(f"[Memory] Fakta baru disimpan: {fact}")
            # Coba update profil user dari fakta yang diekstrak
            if profile:
                profile.update_from_fact(fact)
    except Exception as e:
        print(f"[Memory] Gagal extract/simpan fakta: {e}")


# Task VTS yang sedang berjalan (untuk di-cancel saat pesan baru tiba)
_current_vts_task: asyncio.Task = None


async def _trigger_vts_emotion(vts, emotion: str, live2d_params: dict,
                               speak_duration: float,
                               audio_curve: list = None) -> None:
    """
    Background task: animasi avatar (ekspresi + lipsync) via VTube Studio.
    Meneruskan audio_curve ke animate_speaking untuk lip-sync audio-driven.
    """
    try:
        print(f"[VTS] Mulai animasi: emotion={emotion}, durasi={speak_duration:.1f}s, "
              f"curve={'✓' if audio_curve else '✗ (sine fallback)'}")
        await vts.animate_speaking(
            emotion=emotion,
            face_params=live2d_params,
            duration=speak_duration,
            amplitude=0.85,
            audio_curve=audio_curve or [],
            priority=2,
        )
        print(f"[VTS] Animasi selesai ({speak_duration:.1f}s)")
    except Exception as e:
        print(f"[VTS] Error trigger emotion/lipsync: {e}")
        import traceback
        traceback.print_exc()


# === REST Endpoint ===

@router.post("/chat", response_model=ChatResponse)
async def chat_rest(request: ChatRequest):
    """
    POST /api/chat -- Endpoint teks sederhana untuk testing tanpa audio/avatar.
    Cocok untuk uji cepat via Postman atau CLI.
    """
    if not request.text.strip():
        raise HTTPException(status_code=400, detail="Teks tidak boleh kosong")

    result = await process_user_input(request.text)

    # Sync world state dengan percakapan yang baru terjadi
    if _PERCEPTION_AVAILABLE and _perc:
        _perc.update_conversation_state(
            user_msg=request.text,
            naira_msg=result.get("reply"),
            naira_mood=result.get("emotion"),
        )

    return ChatResponse(**result)


@router.post("/stt", tags=["Voice"])
async def transcribe_audio(file: UploadFile = File(...)):
    """
    POST /api/stt -- Upload file audio, dapatkan transkripsi teks.
    Digunakan oleh tombol mic di frontend.
    Mendukung format: webm, wav, mp3, ogg, m4a.
    """
    stt = get_stt()
    if not stt.is_available:
        raise HTTPException(status_code=503, detail="STT tidak tersedia (faster-whisper belum terinstall)")

    # Baca bytes dari upload
    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="File audio kosong")

    # Tentukan format dari content type atau filename
    content_type = file.content_type or ""
    filename = file.filename or ""
    if "webm" in content_type or filename.endswith(".webm"):
        fmt = "webm"
    elif "wav" in content_type or filename.endswith(".wav"):
        fmt = "wav"
    elif "mp3" in content_type or filename.endswith(".mp3"):
        fmt = "mp3"
    elif "ogg" in content_type or filename.endswith(".ogg"):
        fmt = "ogg"
    else:
        fmt = "webm"  # default browser recording

    try:
        text = await stt.transcribe_bytes(audio_bytes, format=fmt)
        if not text or not text.strip():
            return {"status": "empty", "text": "", "message": "Tidak ada suara yang terdeteksi"}
        print(f"[STT] Transkripsi: {text!r}")
        return {"status": "ok", "text": text.strip()}
    except Exception as e:
        print(f"[STT] Error: {e}")
        raise HTTPException(status_code=500, detail=f"STT error: {str(e)}")


@router.post("/naira/idle", tags=["Neuro-sama Features"])
async def naira_idle_thought():
    """
    POST /api/naira/idle -- NAIRA mengirim komentar/pikiran spontan tanpa trigger dari user.
    Neuro-sama feature: NAIRA kadang nyeletuk sendiri, ngomong random stuff, ngelantur.
    Dipanggil oleh frontend timer (misal setiap 3-5 menit tidak ada aktivitas).
    """
    import random
    from backend.perception.perception_loop import is_llm_busy

    # GUARD: jangan spontan kalau LLM sedang busy (user lagi nunggu response)
    if is_llm_busy():
        return {"status": "skip", "message": "LLM sedang busy, skip spontan"}

    idle_prompts = [
        "Kamu lagi nggak ngapa-ngapain. Celetuk sesuatu yang random, lucu, atau iseng. Bisa ngelantur soal apa aja.",
        "Kamu bosen nunggu. Ungkapkan pikiran acak — bisa soal game, makanan, atau filosofi receh.",
        "Kamu pengen ngobrol. Lempar pertanyaan iseng atau komentar absurd ke user.",
        "Kamu baru mikirin sesuatu yang aneh. Ceritain dengan gaya khas lo.",
        "Kamu mau curhat hal random yang tiba-tiba kepikiran.",
    ]

    trigger = random.choice(idle_prompts)

    # Inject sebagai pesan internal — bukan dari user
    from backend.ai.llm_client import generate_response
    from backend.memory.short_term import get_session_memory
    from backend.voice.tts import get_tts
    from backend.emotion.emotion_engine import get_emotion_engine

    memory = get_session_memory()
    history = memory.get_history()

    # Buat pesan sistem khusus untuk idle
    idle_messages = history + [{"role": "user", "content": f"[SISTEM INTERNAL - jangan sebut ini]: {trigger}"}]

    # Set busy agar user message tidak tabrakan
    from backend.perception.perception_loop import set_llm_busy
    set_llm_busy(True)
    try:
        llm_result = await generate_response(idle_messages)
    finally:
        set_llm_busy(False)

    reply_text  = llm_result.get("reply", "")
    emotion_tag = llm_result.get("emotion", "playful")

    if not reply_text:
        return {"status": "skip", "message": "Tidak ada respons idle"}

    # Simpan ke memory sebagai giliran NAIRA (bukan user)
    memory.add_assistant_message(f"[idle] {reply_text}")

    # Generate TTS
    audio_url = None
    try:
        tts = get_tts()
        if tts.is_available:
            audio_path = await tts.synthesize(reply_text, emotion=emotion_tag)
            if audio_path:
                audio_url = tts.get_audio_url(audio_path)
    except Exception:
        pass

    # Trigger VTS emotion
    emotion_engine = get_emotion_engine()
    emotion_state  = emotion_engine.set_emotion(emotion_tag)
    if _VTS_AVAILABLE:
        vts = get_vts_bridge()
        if vts and vts.is_connected and emotion_state.get("live2d_params"):
            duration = max(2.5, len(reply_text.split()) / 2.2)
            global _current_vts_task
            if _current_vts_task and not _current_vts_task.done():
                _current_vts_task.cancel()
            _current_vts_task = asyncio.create_task(_trigger_vts_emotion(
                vts, emotion_tag, emotion_state["live2d_params"], duration, []
            ))

    print(f"[NAIRA-Idle] {emotion_tag}: {reply_text}")
    return {
        "status":    "ok",
        "reply":     reply_text,
        "emotion":   emotion_tag,
        "audio_url": audio_url,
        "type":      "idle_thought",
    }


@router.post("/naira/react-screen", tags=["Neuro-sama Features"])
async def react_to_screen(file: UploadFile = File(...)):
    """
    POST /api/naira/react-screen -- Upload screenshot, NAIRA bereaksi terhadap isi layar.
    Neuro-sama feature: NAIRA bisa lihat dan komentar layar user.
    Butuh LLM dengan vision support (Groq vision / OpenAI GPT-4o / Gemini).
    """
    import base64

    img_bytes = await file.read()
    if not img_bytes:
        raise HTTPException(status_code=400, detail="Gambar kosong")

    img_b64 = base64.b64encode(img_bytes).decode()
    content_type = file.content_type or "image/png"

    from backend.ai.llm_client import generate_response
    from backend.voice.tts import get_tts
    from backend.emotion.emotion_engine import get_emotion_engine
    from backend.memory.short_term import get_session_memory

    # Kirim ke LLM dengan gambar (vision)
    vision_message = {
        "role": "user",
        "content": [
            {
                "type": "image_url",
                "image_url": {"url": f"data:{content_type};base64,{img_b64}"}
            },
            {
                "type": "text",
                "text": "Ini screenshot layar gw. Komentar dong soal apa yang lo lihat — jujur, iseng, atau lucu boleh."
            }
        ]
    }

    memory   = get_session_memory()
    history  = memory.get_history()
    messages = history + [vision_message]

    try:
        llm_result  = await generate_response(messages)
        reply_text  = llm_result.get("reply", "Hmm, gw nggak bisa lihat gambarnya dengan jelas.")
        emotion_tag = llm_result.get("emotion", "neutral")
    except Exception as e:
        # Fallback jika LLM tidak support vision
        reply_text  = "Eh, gw belum bisa lihat layar lo. Nanti kalau udah diupgrade bisa deh!"
        emotion_tag = "flustered"
        print(f"[ScreenReact] Vision error: {e}")

    memory.add_assistant_message(reply_text)

    audio_url = None
    try:
        tts = get_tts()
        if tts.is_available:
            audio_path = await tts.synthesize(reply_text, emotion=emotion_tag)
            if audio_path:
                audio_url = tts.get_audio_url(audio_path)
    except Exception:
        pass

    emotion_engine = get_emotion_engine()
    emotion_state  = emotion_engine.set_emotion(emotion_tag)
    if _VTS_AVAILABLE:
        vts = get_vts_bridge()
        if vts and vts.is_connected and emotion_state.get("live2d_params"):
            duration = max(2.5, len(reply_text.split()) / 2.2)
            global _current_vts_task
            if _current_vts_task and not _current_vts_task.done():
                _current_vts_task.cancel()
            _current_vts_task = asyncio.create_task(_trigger_vts_emotion(
                vts, emotion_tag, emotion_state["live2d_params"], duration, []
            ))

    return {
        "status":    "ok",
        "reply":     reply_text,
        "emotion":   emotion_tag,
        "audio_url": audio_url,
        "type":      "screen_reaction",
    }



@router.get("/chat/history")
async def get_chat_history(limit: int = 50):
    """
    GET /api/chat/history -- Ambil riwayat chat tersimpan dari SQLite.
    Hanya mengembalikan pesan dari sesi AKTIF saat ini.
    Jika tidak ada sesi aktif (misalnya tepat setelah clear), kembalikan list kosong.
    """
    try:
        with get_db_session() as db:
            # Cari sesi aktif — HANYA sesi yang is_active=True
            session = db.query(ChatSession).filter(
                ChatSession.is_active == True
            ).order_by(ChatSession.started_at.desc()).first()

            # Tidak ada sesi aktif → kembalikan kosong (bukan dump semua sesi lama!)
            if not session:
                return {"status": "ok", "session_id": None, "count": 0, "messages": []}

            messages = db.query(ChatMessage).filter(
                ChatMessage.session_id == session.id
            ).order_by(ChatMessage.created_at.asc()).limit(limit).all()

            return {
                "status": "ok",
                "session_id": session.id,
                "count": len(messages),
                "messages": [
                    {
                        "id": m.id,
                        "role": m.role,
                        "content": m.content,
                        "emotion": m.emotion or "neutral",
                        "audio_url": m.audio_path,
                        "created_at": m.created_at.isoformat() if m.created_at else None
                    }
                    for m in messages
                ]
            }
    except Exception as e:
        print(f"[ChatHistory] Error: {e}")
        return {"status": "error", "message": str(e), "messages": []}


@router.post("/chat/clear")
async def clear_chat_history():
    """
    POST /api/chat/clear -- Selesaikan sesi aktif & reset short-term memory.
    Sesi lama diarsipkan di DB, sesi baru dimulai.
    Juga hapus file audio temp yang tidak diperlukan lagi.
    """
    import glob, os
    from backend.config import settings
    try:
        with get_db_session() as db:
            active_sessions = db.query(ChatSession).filter(ChatSession.is_active == True).all()
            for s in active_sessions:
                s.is_active = False
                s.ended_at = datetime.utcnow()
        memory = get_session_memory()
        memory.reset()

        # Hapus semua file audio temp (response_*.mp3 / response_*.wav)
        audio_dir = getattr(settings, 'AUDIO_OUTPUT_DIR', 'data/audio_temp')
        deleted = 0
        for pattern in ['response_*.mp3', 'response_*.wav', 'response_*.ogg']:
            for f in glob.glob(os.path.join(audio_dir, pattern)):
                try:
                    os.remove(f)
                    deleted += 1
                except Exception:
                    pass
        print(f"[Chat/Clear] Hapus {deleted} file audio temp")

        return {"status": "ok", "message": f"Riwayat chat diselesaikan. {deleted} audio temp dihapus. Sesi baru dimulai."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/memory/export")
async def export_memory():
    """
    GET /api/memory/export -- Download file ZIP backup seluruh memory NAIRA.
    Mencakup SQLite DB, user profile, VTS token, dan Chroma vector store.
    """
    import zipfile
    import io
    from pathlib import Path

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        db_file = Path("data/naira.db")
        if db_file.exists():
            zf.write(db_file, arcname="data/naira.db")
        profile_file = Path("data/user_profile.json")
        if profile_file.exists():
            zf.write(profile_file, arcname="data/user_profile.json")
        token_file = Path("data/.vts_token")
        if token_file.exists():
            zf.write(token_file, arcname="data/.vts_token")
        vstore_dir = Path("data/vector_store")
        if vstore_dir.exists():
            for f in vstore_dir.rglob("*"):
                if f.is_file():
                    zf.write(f, arcname=str(f).replace("\\", "/"))

    zip_buffer.seek(0)
    filename = f"naira_memory_backup_{time.strftime('%Y%m%d_%H%M%S')}.zip"
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@router.post("/memory/import")
async def import_memory(file: UploadFile = File(...)):
    """
    POST /api/memory/import -- Restore memory NAIRA dari file ZIP backup.
    """
    import zipfile
    import io
    from pathlib import Path

    contents = await file.read()
    zip_buffer = io.BytesIO(contents)

    try:
        restored = []
        with zipfile.ZipFile(zip_buffer, "r") as zf:
            for name in zf.namelist():
                if ".." in name or name.startswith("/"):
                    continue
                if not name.startswith("data/"):
                    continue
                target = Path(name)
                target.parent.mkdir(parents=True, exist_ok=True)
                zf.extract(name, ".")
                restored.append(name)

        # Reload memory
        get_session_memory().reset()
        get_user_profile()._load()
        get_long_term_memory()._initialize_db()

        return {"status": "ok", "message": "Memory berhasil di-restore!", "files_restored": restored}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gagal restore memory: {str(e)}")


@router.get("/memory/summary")
async def get_memory_summary():
    """GET /api/memory/summary -- Lihat isi memory saat ini (untuk debug)."""
    memory = get_session_memory()
    ltm = get_long_term_memory()

    return {
        "short_term": {
            "message_count": memory.message_count(),
            "max_messages": memory.max_messages,
            "history": memory.get_history(),
        },
        "long_term": {
            "available": ltm.is_available,
            "fact_count": ltm.fact_count(),
            "facts": ltm.get_all_facts(),
        },
    }


@router.post("/memory/reset")
async def reset_memory():
    """POST /api/memory/reset -- Reset short-term memory (mulai sesi baru)."""
    from backend.ai.fact_extractor import reset_counter
    memory = get_session_memory()
    memory.reset()
    reset_counter()  # Reset juga counter extract fakta
    return {"status": "ok", "message": "Short-term memory direset. Sesi baru dimulai."}


@router.post("/memory/facts")
async def save_fact(body: dict):
    """POST /api/memory/facts -- Simpan fakta baru ke long-term memory secara manual."""
    fact = body.get("fact", "").strip()
    if not fact:
        raise HTTPException(status_code=400, detail="Fact tidak boleh kosong")

    ltm = get_long_term_memory()
    success = ltm.save_fact(fact)
    return {"status": "ok" if success else "error", "fact": fact}


# === User Profile Endpoints ===

@router.get("/profile")
async def get_profile():
    """GET /api/profile -- Lihat profil user yang tersimpan."""
    profile = get_user_profile()
    return {"status": "ok", "profile": profile.get_all()}

@router.post("/profile")
async def update_profile(body: dict):
    """POST /api/profile -- Update satu field profil user. Body: {key, value}"""
    key   = body.get("key", "").strip()
    value = body.get("value", "").strip()
    if not key or not value:
        raise HTTPException(status_code=400, detail="key dan value wajib diisi")
    profile = get_user_profile()
    changed = profile.update(key, value)
    return {"status": "ok", "changed": changed, "profile": profile.get_all()}

@router.delete("/profile")
async def reset_profile():
    """DELETE /api/profile -- Hapus semua data profil user."""
    import json
    from pathlib import Path
    profile_path = Path("data/user_profile.json")
    if profile_path.exists():
        profile_path.unlink()
    # Reset singleton in-memory
    profile = get_user_profile()
    profile._data = {}
    return {"status": "ok", "message": "Profil user dihapus"}


# === VTube Studio Endpoints ===

@router.get("/vts/status")
async def vts_status():
    """GET /api/vts/status -- Cek status koneksi VTube Studio."""
    if not _VTS_AVAILABLE:
        return {"connected": False, "reason": "vts_bridge tidak tersedia"}
    vts = get_vts_bridge()
    return {
        "connected": vts.is_connected if vts else False,
        "api_url": "ws://localhost:8001",
        "plugin_name": "NAIRA AI Bridge",
    }


@router.post("/vts/reconnect")
async def vts_reconnect():
    """POST /api/vts/reconnect -- Reconnect ke VTube Studio tanpa restart server."""
    if not _VTS_AVAILABLE:
        raise HTTPException(status_code=503, detail="vts_bridge tidak tersedia")

    vts = get_vts_bridge()
    if vts.is_connected:
        await vts.disconnect()

    ok = await vts.connect()
    return {
        "status": "connected" if ok else "failed",
        "message": "Terhubung ke VTube Studio!" if ok else
                   "Gagal konek. Pastikan VTube Studio buka dan WebSocket API aktif di port 8001."
    }


@router.get("/vts/idle")
async def get_vts_idle():
    """GET /api/vts/idle -- Cek status idle animation loop."""
    if not _VTS_AVAILABLE:
        return {"active": False, "reason": "vts_bridge tidak tersedia"}
    vts = get_vts_bridge()
    return {
        "active": vts._idle_enabled if vts else False,
        "is_speaking": vts._is_speaking if vts else False,
        "connected": vts.is_connected if vts else False,
    }


@router.post("/vts/idle")
async def toggle_vts_idle(body: dict):
    """POST /api/vts/idle -- Aktifkan/nonaktifkan idle animation loop. Body: {"active": true/false}"""
    if not _VTS_AVAILABLE:
        raise HTTPException(status_code=503, detail="vts_bridge tidak tersedia")
    vts = get_vts_bridge()
    if not vts or not vts.is_connected:
        raise HTTPException(status_code=503, detail="VTube Studio tidak terhubung.")
    active = bool(body.get("active", True))
    if active:
        vts.start_idle_loop()
    else:
        vts.stop_idle_loop()
    return {"status": "ok", "active": vts._idle_enabled}


@router.post("/vts/replay")
async def vts_replay(body: dict):
    """
    POST /api/vts/replay -- Animasikan avatar VTS saat user replay audio lama dari UI.
    Body: {"audio_url": "/audio/xxx.mp3", "emotion": "pouty"}
    """
    if not _VTS_AVAILABLE:
        return {"status": "skipped", "reason": "vts_bridge tidak tersedia"}
    vts = get_vts_bridge()
    if not vts or not vts.is_connected:
        return {"status": "skipped", "reason": "VTS tidak terhubung"}

    from pathlib import Path as _P
    emotion = str(body.get("emotion") or "neutral")
    audio_url = str(body.get("audio_url") or "")
    curve = []
    audio_file = _P("./data/audio_temp") / _P(audio_url).name
    if audio_url and audio_file.exists():
        try:
            loop = asyncio.get_running_loop()
            curve = await loop.run_in_executor(None, get_tts().get_amplitude_curve, str(audio_file))
        except Exception as e:
            print(f"[VTS-Replay] Gagal analisis audio: {e}")

    emotion_state = get_emotion_engine().set_emotion(emotion)
    params = emotion_state.get("live2d_params", {})
    duration = (len(curve) / 30.0 + 0.4) if curve else 3.0

    global _current_vts_task
    if _current_vts_task and not _current_vts_task.done():
        _current_vts_task.cancel()
    _current_vts_task = asyncio.create_task(
        _trigger_vts_emotion(vts, emotion, params, duration, curve)
    )
    return {"status": "ok", "emotion": emotion, "duration": round(duration, 2), "curve": bool(curve)}



@router.post("/vts/test")
async def vts_test():
    """POST /api/vts/test -- Test kirim ekspresi 'excited' ke avatar."""
    if not _VTS_AVAILABLE:
        raise HTTPException(status_code=503, detail="vts_bridge tidak tersedia")

    vts = get_vts_bridge()
    if not vts or not vts.is_connected:
        raise HTTPException(status_code=503, detail="VTube Studio tidak terhubung. Panggil /api/vts/reconnect dulu.")

    import asyncio

    # Sequence: neutral -> excited -> back to neutral
    # Step 1: excited expression
    excited_params = {
        "EyeOpenLeft": 1.0,
        "EyeOpenRight": 1.0,
        "MouthSmile": 1.0,
        "MouthOpen": 0.8,
        "BrowLeftY": 0.9,
        "BrowRightY": 0.9,
        "CheekPuff": 0.3,
        "FaceAngry": 0.0,
    }
    await vts.set_emotion_params(excited_params)

    # Lipsync 2 detik
    asyncio.create_task(vts.animate_lipsync(2.0))

    # Setelah 2 detik, kembali ke neutral
    async def return_to_neutral():
        await asyncio.sleep(2.5)
        neutral = {
            "EyeOpenLeft": 1.0, "EyeOpenRight": 1.0,
            "MouthSmile": 0.0, "MouthOpen": 0.0,
            "BrowLeftY": 0.5, "BrowRightY": 0.5,
            "CheekPuff": 0.0, "FaceAngry": 0.0,
        }
        await vts.set_emotion_params(neutral)

    asyncio.create_task(return_to_neutral())
    return {"status": "ok", "message": "Test: ekspresi excited 2 detik lalu kembali neutral. Cek VTube Studio!"}


@router.get("/vts/params")
async def vts_get_params():
    """GET /api/vts/params -- List semua parameter model yang tersedia di VTube Studio."""
    if not _VTS_AVAILABLE:
        raise HTTPException(status_code=503, detail="vts_bridge tidak tersedia")

    vts = get_vts_bridge()
    if not vts or not vts.is_connected:
        raise HTTPException(status_code=503, detail="VTube Studio tidak terhubung.")

    # Coba beberapa request type
    results = {}
    for req_type in ["InputParameterListRequest", "ParameterListRequest"]:
        resp = await vts._send_request(req_type)
        if resp:
            results[req_type] = resp.get("data", {})

    # Ambil parameter dari semua possible keys
    all_params = []
    for req_type, data in results.items():
        for key in ["parameters", "defaultParameters", "customParameters",
                    "liveParameterList", "parameterList"]:
            params = data.get(key, [])
            if params:
                all_params.extend([{"source": req_type, "key": key, **p} for p in params])

    return {
        "total": len(all_params),
        "parameters": all_params,
        "raw_data": results  # Full debug info
    }


@router.post("/vts/inject")
async def vts_inject(body: dict):
    """POST /api/vts/inject -- Inject parameter langsung ke VTS untuk testing.
    Body: {"param": "ParamMouthOpenY", "value": 0.8}
    """
    if not _VTS_AVAILABLE:
        raise HTTPException(status_code=503, detail="vts_bridge tidak tersedia")

    vts = get_vts_bridge()
    if not vts or not vts.is_connected:
        raise HTTPException(status_code=503, detail="VTube Studio tidak terhubung.")

    param = body.get("param", "ParamMouthOpenY")
    value = float(body.get("value", 0.5))
    face_found = body.get("faceFound", True)

    resp = await vts._send_request("InjectParameterDataRequest", {
        "faceFound": face_found,
        "mode": "set",
        "parameterValues": [{"id": param, "value": value}]
    })
    return {"param": param, "value": value, "response": resp}


@router.get("/vts/diagnostics")
async def vts_diagnostics():
    """
    GET /api/vts/diagnostics -- Ambil SEMUA info model dari VTube Studio:
    hotkeys, expressions, dan Live2D parameters yang tersedia.
    Gunakan ini untuk tahu apa saja yang bisa dikontrol di model kamu.
    """
    if not _VTS_AVAILABLE:
        raise HTTPException(status_code=503, detail="vts_bridge tidak tersedia")

    vts = get_vts_bridge()
    if not vts or not vts.is_connected:
        raise HTTPException(status_code=503, detail="VTube Studio tidak terhubung.")

    hotkeys     = await vts.get_hotkey_list()
    expressions = await vts.get_expression_list()
    params      = await vts.get_input_parameters()
    live2d_params = await vts.get_live2d_parameters()

    return {
        "connected": True,
        "hotkeys": [
            {"id": h.get("hotkeyID"), "name": h.get("name"), "type": h.get("type")}
            for h in hotkeys
        ],
        "expressions": [
            {"file": e.get("file"), "name": e.get("name"), "active": e.get("active")}
            for e in expressions
        ],
        "input_parameters": [
            {"name": p.get("name"), "min": p.get("min"), "max": p.get("max"),
             "default": p.get("defaultValue"), "value": p.get("value")}
            for p in params
        ],
        "live2d_parameters": [
            {"name": p.get("name"), "min": p.get("min"), "max": p.get("max"),
             "value": p.get("value")}
            for p in live2d_params
        ],
        "summary": {
            "hotkey_count": len(hotkeys),
            "expression_count": len(expressions),
            "input_param_count": len(params),
            "live2d_param_count": len(live2d_params),
        }
    }


@router.get("/vts/debug-mouse")
async def vts_debug_mouse():
    """GET /api/vts/debug-mouse -- Cek state mouse tracking VTS saat ini."""
    import sys as _sys
    _vts_mod = _sys.modules.get("vts_bridge")
    if not _vts_mod:
        return {"error": "vts_bridge not loaded"}
    vts = _vts_mod.get_vts_bridge()
    if not vts:
        return {"error": "no bridge instance"}
    import time
    return {
        "connected":   vts.is_connected,
        "mouse_dx":    getattr(vts, "_mouse_dx", None),
        "mouse_dy":    getattr(vts, "_mouse_dy", None),
        "mouse_ts":    getattr(vts, "_mouse_ts", None),
        "mouse_age_s": round(time.time() - getattr(vts, "_mouse_ts", 0), 2),
        "mouse_active": (time.time() - getattr(vts, "_mouse_ts", 0)) < 3.0,
        "dbg_frame":   getattr(vts, "_dbg_frame", 0),
        "idle_enabled": getattr(vts, "_idle_enabled", None),
    }

@router.post("/vts/test-sweep")
async def vts_test_sweep():
    """POST /api/vts/test-sweep -- Paksa NairaAngleX sweep -30..30 untuk verifikasi binding VTS."""
    import sys as _sys, asyncio
    _vts_mod = _sys.modules.get("vts_bridge")
    if not _vts_mod:
        return {"error": "vts_bridge not loaded"}
    vts = _vts_mod.get_vts_bridge()
    if not vts or not vts.is_connected:
        return {"error": "VTS tidak terhubung"}

    results = []
    for val in [0, 15, 30, 15, 0, -15, -30, -15, 0]:
        resp = await vts._inject_and_check([
            {"id": "NairaAngleX",  "value": float(val)},
            {"id": "NairaEyeBallX","value": float(val) / 30.0},
        ])
        results.append({"NairaAngleX": val, "resp": str(resp)[:80]})
        await asyncio.sleep(0.4)

    return {"sweep": results, "note": "Jika model bergerak = binding OK"}

@router.post("/vts/expression")
async def vts_toggle_expression(body: dict):
    """
    POST /api/vts/expression -- Aktifkan/nonaktifkan expression.
    Body: {"file": "blush.exp3.json", "active": true}
    """
    if not _VTS_AVAILABLE:
        raise HTTPException(status_code=503, detail="vts_bridge tidak tersedia")

    vts = get_vts_bridge()
    if not vts or not vts.is_connected:
        raise HTTPException(status_code=503, detail="VTube Studio tidak terhubung.")

    file_name = body.get("file", "")
    active    = bool(body.get("active", True))

    if not file_name:
        raise HTTPException(status_code=400, detail="'file' harus diisi (nama file expression)")

    ok = await vts.activate_expression(file_name, active)
    return {"expression": file_name, "active": active, "success": ok}


@router.post("/vts/hotkey")
async def vts_trigger_hotkey(body: dict):
    """
    POST /api/vts/hotkey -- Trigger hotkey VTube Studio.
    Body: {"id": "hotkeyID_disini"}
    """
    if not _VTS_AVAILABLE:
        raise HTTPException(status_code=503, detail="vts_bridge tidak tersedia")

    vts = get_vts_bridge()
    if not vts or not vts.is_connected:
        raise HTTPException(status_code=503, detail="VTube Studio tidak terhubung.")

    hotkey_id = body.get("id", "")
    if not hotkey_id:
        raise HTTPException(status_code=400, detail="'id' hotkey harus diisi")

    ok = await vts.trigger_hotkey(hotkey_id)
    return {"hotkey_id": hotkey_id, "triggered": ok}




# Daftar semua WS client yang aktif (untuk broadcast system mouse)
_ws_clients: set = set()


@router.websocket("/ws/chat")
async def websocket_chat(websocket: WebSocket):
    """
    WebSocket /ws/chat -- Real-time chat dengan NAIRA.
    Format pesan mengikuti schema di API Architecture doc.
    """
    await websocket.accept()
    _ws_clients.add(websocket)
    print(f"[WebSocket] Koneksi baru dari {websocket.client}")

    # Daftarkan ke perception loop agar bisa menerima proactive messages
    if _PERCEPTION_AVAILABLE and _perc:
        _perc.register_ws_client(websocket)

    try:
        while True:
            # Terima pesan dari client
            raw_data = await websocket.receive_text()

            try:
                message = json.loads(raw_data)
            except json.JSONDecodeError:
                await websocket.send_text(json.dumps({
                    "type": "error",
                    "payload": {"message": "Format JSON tidak valid"}
                }))
                continue

            msg_type = message.get("type")
            payload = message.get("payload", {})

            if msg_type == "user_input":
                input_mode = payload.get("input_mode", "text")
                text        = payload.get("text", "")

                # === VOICE INPUT (Fase 2 STT) ===
                if input_mode == "voice":
                    audio_b64 = payload.get("audio_base64", "")
                    audio_fmt = payload.get("audio_format", "webm")

                    if not audio_b64:
                        await websocket.send_text(json.dumps({
                            "type": "error",
                            "payload": {"message": "Audio kosong — coba rekam ulang"}
                        }))
                        continue

                    # Notify: lagi dengerin
                    await websocket.send_text(json.dumps({
                        "type": "thinking",
                        "payload": {"message": "NAIRA lagi dengerin suara kamu..."}
                    }))

                    # Jalankan STT
                    stt = get_stt()
                    transcribed = await stt.transcribe_base64(audio_b64, format=audio_fmt)
                    print(f"[STT] Transkripsi: {transcribed!r}")

                    if not transcribed or not transcribed.strip():
                        await websocket.send_text(json.dumps({
                            "type": "error",
                            "payload": {"message": "Maaf, gw nggak denger jelas 😅 Coba lagi?"}
                        }))
                        continue

                    # Echo balik ke frontend apa yang didengar
                    await websocket.send_text(json.dumps({
                        "type": "voice_transcribed",
                        "payload": {"text": transcribed}
                    }))
                    text = transcribed  # proses seperti teks biasa

                # === VALIDASI TEKS (text & voice setelah transkripsi) ===
                if not text or not text.strip():
                    await websocket.send_text(json.dumps({
                        "type": "error",
                        "payload": {"message": "Teks tidak boleh kosong"}
                    }))
                    continue

                # Kirim status "sedang berpikir"
                await websocket.send_text(json.dumps({
                    "type": "thinking",
                    "payload": {"message": "NAIRA lagi mikir..."}
                }))

                # Proses input
                result = await process_user_input(text)

                # Kirim response sesuai schema WebSocket spec
                ws_message = format_for_websocket(
                    parsed_response=result,
                    audio_url=result.get("audio_url"),
                    duration_ms=result.get("processing_time_ms", 0),
                )
                ws_message["payload"]["emotion_params"]      = result.get("emotion_params", {})
                ws_message["payload"]["audio_url"]            = result.get("audio_url")
                ws_message["payload"]["processing_time_ms"]   = result.get("processing_time_ms", 0)

                await websocket.send_text(json.dumps(ws_message))

            elif msg_type == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))

            elif msg_type == "vts_mouse":
                # Update mouse state — idle loop inject ke VTS setiap frame
                # 'payload' sudah di-parse di line 1014: payload = message.get("payload", {})
                try:
                    dx = float(payload.get("dx", 0.0))
                    dy = float(payload.get("dy", 0.0))

                    _cnt = getattr(websocket, '_mc', 0) + 1
                    websocket._mc = _cnt
                    if _cnt <= 3 or _cnt % 150 == 0:
                        print(f"[VTS-Mouse] #{_cnt} dx={dx:.3f} dy={dy:.3f}")

                    import sys as _sys
                    _vts_mod = _sys.modules.get("vts_bridge")
                    if _vts_mod:
                        _vts_mod.get_vts_bridge().set_mouse(dx, dy)
                    else:
                        print("[VTS-Mouse] ERROR: vts_bridge not in sys.modules!")
                except Exception as _vts_mouse_err:
                    print(f"[VTS-Mouse] EXCEPTION: {_vts_mouse_err}")

            else:
                await websocket.send_text(json.dumps({
                    "type": "error",
                    "payload": {"message": f"Tipe pesan tidak dikenali: {msg_type}"}
                }))

    except WebSocketDisconnect:
        print(f"[WebSocket] Client disconnect")
    except (ConnectionError, TimeoutError) as net_err:
        msg = str(net_err) or "Koneksi ke LLM API gagal. Cek internet atau coba lagi."
        print(f"[WebSocket] Network error: {msg}")
        try:
            await websocket.send_text(json.dumps({
                "type": "error",
                "payload": {"message": f"⚠️ {msg}"}
            }))
        except Exception:
            pass
    except Exception as e:
        err_msg = str(e) or type(e).__name__
        print(f"[WebSocket] Error: {err_msg}")
        try:
            await websocket.send_text(json.dumps({
                "type": "error",
                "payload": {"message": f"Server error: {err_msg}"}
            }))
        except Exception:
            pass
    finally:
        # Cabut registrasi WS client
        _ws_clients.discard(websocket)
        if _PERCEPTION_AVAILABLE and _perc:
            _perc.unregister_ws_client(websocket)


# Daftarkan system mouse broadcast ke vts_bridge
def _setup_mouse_broadcast():
    """Register async callback ke vts_bridge untuk broadcast sistem mouse ke browser."""
    import sys as _sys
    import json as _json
    _vts_mod = _sys.modules.get("vts_bridge")
    if not _vts_mod or not hasattr(_vts_mod, "set_mouse_ws_broadcast"):
        return

    async def _broadcast_mouse_to_browsers(dx: float, dy: float):
        msg = _json.dumps({"type": "system_mouse", "payload": {"dx": dx, "dy": dy}})
        dead = set()
        for ws in list(_ws_clients):
            try:
                await ws.send_text(msg)
            except Exception:
                dead.add(ws)
        _ws_clients.difference_update(dead)

    _vts_mod.set_mouse_ws_broadcast(_broadcast_mouse_to_browsers)
    print("[SysMouse] WS broadcast ke browser terdaftar.")


# Panggil setup saat module diload (akan diretry saat pertama kali vts_bridge ready)
_setup_mouse_broadcast()


# ═══════════════════════════════════════════════════════════
# PERCEPTION ENDPOINTS (Fase 7 — Autonomous Companion)
# ═══════════════════════════════════════════════════════════

@router.get("/perception/world-state", tags=["Perception"])
async def get_world_state():
    """
    GET /api/perception/world-state -- Lihat snapshot World State saat ini.
    Debug endpoint sesuai spec §13 observability.
    """
    if not _PERCEPTION_AVAILABLE or not _perc:
        raise HTTPException(status_code=503, detail="Perception layer tidak tersedia")
    return _perc.get_world_state().to_dict()


@router.get("/perception/status", tags=["Perception"])
async def get_perception_status():
    """GET /api/perception/status -- Apakah perception loop aktif."""
    if not _PERCEPTION_AVAILABLE or not _perc:
        return {"available": False, "enabled": False}
    ws = _perc.get_world_state()
    return {
        "available": True,
        "enabled":   _perc.is_enabled(),
        "active_app":    ws.active_application,
        "active_window": ws.active_window_title,
        "user_activity": ws.user_activity,
        "naira_mood":    ws.naira_mood,
    }


@router.post("/perception/toggle", tags=["Perception"])
async def toggle_perception(enabled: bool = True):
    """
    POST /api/perception/toggle?enabled=true|false
    Aktifkan atau nonaktifkan perception loop.
    """
    if not _PERCEPTION_AVAILABLE or not _perc:
        raise HTTPException(status_code=503, detail="Perception layer tidak tersedia")
    _perc.set_enabled(enabled)
    return {"status": "ok", "enabled": enabled}


@router.post("/perception/screen", tags=["Perception"])
async def toggle_screen_vision(enabled: bool = True):
    """
    POST /api/perception/screen?enabled=true|false
    Aktifkan atau nonaktifkan screen capture + vision LLM (Fase 9).
    """
    if not _PERCEPTION_AVAILABLE or not _perc:
        raise HTTPException(status_code=503, detail="Perception layer tidak tersedia")
    _perc.set_screen_enabled(enabled)
    return {"status": "ok", "screen_vision": enabled}


@router.get("/perception/screen", tags=["Perception"])
async def get_screen_vision_status():
    """GET /api/perception/screen -- Status screen capture saat ini."""
    if not _PERCEPTION_AVAILABLE or not _perc:
        return {"screen_vision": False, "reason": "perception tidak tersedia"}
    return {
        "screen_vision": _perc.is_screen_enabled(),
        "capture_interval_s": 45,
    }


@router.get("/perception/config", tags=["Perception"])
async def get_perception_config():
    """
    GET /api/perception/config
    Lihat konfigurasi attention manager saat ini
    (session limit, cooldown, dll).
    """
    if not _PERCEPTION_AVAILABLE or not _perc:
        return {"error": "perception tidak tersedia"}
    return _perc.get_attention_config()


@router.post("/perception/config", tags=["Perception"])
async def update_perception_config(
    session_limit: Optional[int] = None,
    min_speak_interval: Optional[float] = None,
    event_cooldown: Optional[float] = None,
):
    """
    POST /api/perception/config
    Update konfigurasi spontan NAIRA tanpa restart server.

    Contoh:
      POST /api/perception/config?session_limit=2
      POST /api/perception/config?min_speak_interval=300&event_cooldown=600
    """
    if not _PERCEPTION_AVAILABLE or not _perc:
        raise HTTPException(status_code=503, detail="Perception tidak tersedia")

    updated = _perc.set_attention_config(
        session_limit=session_limit,
        min_speak_interval=min_speak_interval,
        event_cooldown=event_cooldown,
    )
    return {"status": "ok", "config": updated}


@router.get("/perception/screen-test", tags=["Perception"])
async def test_screen_capture():
    """
    GET /api/perception/screen-test
    Test apakah screen capture bisa jalan di session server saat ini.
    Kalau hasilnya 'ok', vision akan bisa lihat layar. Kalau 'gagal', jalankan
    start_naira.bat langsung dari CMD/Windows Explorer (bukan dari terminal IDE).
    """
    import asyncio as _aio
    from backend.perception.screen_capture import capture_screen_b64, get_image_size_kb

    loop = _aio.get_event_loop()
    b64 = await loop.run_in_executor(None, capture_screen_b64)

    if b64:
        return {
            "status": "ok",
            "message": "Screen capture BERHASIL! Vision LLM bisa lihat layar.",
            "size_kb": round(get_image_size_kb(b64), 1),
        }
    else:
        return {
            "status": "gagal",
            "message": (
                "Screen capture GAGAL. Server berjalan di non-interactive session. "
                "Pastikan start_naira.bat dijalankan langsung dari CMD atau Windows Explorer, "
                "BUKAN dari terminal IDE/VS Code."
            ),
        }


@router.post("/perception/trigger-vision", tags=["Perception"])
async def trigger_vision_debug():
    """
    POST /api/perception/trigger-vision
    Trigger screen vision secara manual untuk debug.
    Return deskripsi layar dari tiap provider vision LLM yang dicoba.
    """
    import asyncio as _aio
    from backend.perception.screen_capture import capture_screen_b64, get_image_size_kb
    from backend.ai.vision_client import (
        describe_screen, _try_groq_vision, _try_gemini_vision, _try_ollama_vision
    )

    loop = _aio.get_event_loop()
    b64 = await loop.run_in_executor(None, capture_screen_b64)

    if not b64:
        return {"status": "gagal", "reason": "Screen capture gagal"}

    size_kb = round(get_image_size_kb(b64), 1)
    title   = ""
    activity = "other"
    if _PERCEPTION_AVAILABLE and _perc:
        ws = _perc.get_world_state()
        title    = ws.active_window_title or ""
        activity = ws.user_activity or "other"

    results = {}

    # 9Router (primary) — test dulu sebelum yang lain
    from backend.ai.vision_client import _try_ninerouter_vision
    r = await _try_ninerouter_vision(b64, title, activity)
    results["9router"] = r or "gagal/tidak tersedia"

    r = await _try_groq_vision(b64, title, activity)
    results["groq"]   = r or "gagal/tidak tersedia"

    r = await _try_gemini_vision(b64, title, activity)
    results["gemini"] = r or "gagal/tidak tersedia"

    r = await _try_ollama_vision(b64, title, activity)
    results["ollama"] = r or "gagal/tidak tersedia"

    final = await describe_screen(b64, title, activity)

    return {
        "status":       "ok",
        "size_kb":      size_kb,
        "window_title": title,
        "activity":     activity,
        "providers":    results,
        "final_desc":   final or "gagal semua provider",
        "note":         "final_desc diambil dari provider pertama yang berhasil (priority: 9router > groq > gemini > ollama > text)",
    }


# ── Inner State & Behavior State (Phase 10) ───────────────────────────────────

@router.get("/naira/inner-state", tags=["Inner State"])
async def get_naira_inner_state():
    """
    GET /api/naira/inner-state
    State internal NAIRA saat ini: mood, energy, curiosity, dll.
    Digunakan UI untuk menampilkan indikator mood.
    """
    try:
        from backend.emotion.inner_state import get_inner_state
        return get_inner_state().to_dict()
    except Exception as e:
        return {"mood": "neutral", "energy": 0.7, "error": str(e)}


@router.get("/naira/behavior", tags=["Inner State"])
async def get_naira_behavior():
    """
    GET /api/naira/behavior
    Behavior state NAIRA saat ini (OBSERVING, PLAYING, HELPING, dll.)
    """
    try:
        from backend.perception.behavior_state import get_behavior_manager
        return get_behavior_manager().to_dict()
    except Exception as e:
        return {"current": "observing", "error": str(e)}


@router.get("/naira/state-summary", tags=["Inner State"])
async def get_naira_state_summary():
    """
    GET /api/naira/state-summary
    Combined: inner state + behavior + world state activity.
    Digunakan UI untuk single endpoint polling.
    """
    try:
        from backend.emotion.inner_state import get_inner_state
        from backend.perception.behavior_state import get_behavior_manager
        inner    = get_inner_state().to_dict()
        behavior = get_behavior_manager().to_dict()
        activity = "unknown"
        if _PERCEPTION_AVAILABLE and _perc:
            ws = _perc.get_world_state()
            activity = getattr(ws, "user_activity", "unknown")
        return {
            "inner_state": inner,
            "behavior":    behavior,
            "activity":    activity,
        }
    except Exception as e:
        return {"inner_state": {}, "behavior": {}, "activity": "unknown", "error": str(e)}
