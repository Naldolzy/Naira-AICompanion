"""
Camera Vision API — NAIRA bisa lihat dunia nyata via webcam.

Phase 11: POST /api/vision/camera
Body: { image_b64: str, question: str }
Return: { reply, emotion, audio_url }

Mode:
- Cloud (Gemini): capture saat kirim pesan saja (hemat quota)
- Local (Ollama): bisa stream lebih sering
"""
from __future__ import annotations
import base64
import logging
import time
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

logger = logging.getLogger(__name__)

router = APIRouter()


class CameraVisionRequest(BaseModel):
    image_b64:  str
    question:   str
    mime_type:  str = "image/jpeg"


@router.post("/vision/camera", tags=["Vision"])
async def camera_vision(req: CameraVisionRequest):
    """
    POST /api/vision/camera
    NAIRA melihat frame kamera user dan menjawab pertanyaan tentang apa yang dilihat.
    
    Body:
        image_b64: JPEG frame dalam base64
        question: Pertanyaan user tentang apa yang dilihat kamera
        mime_type: default "image/jpeg"
    
    Return:
        reply: Jawaban NAIRA
        emotion: Emosi yang terdeteksi
        audio_url: URL audio TTS (opsional)
    """
    start = time.time()
    if not req.image_b64:
        raise HTTPException(status_code=400, detail="image_b64 kosong")
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="question kosong")

    try:
        reply, emotion = await _analyze_camera_frame(
            image_b64=req.image_b64,
            question=req.question,
            mime_type=req.mime_type,
        )
    except Exception as e:
        logger.error(f"[CameraVision] Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    # Generate TTS audio
    audio_url = None
    try:
        from backend.voice.tts import get_tts
        tts = get_tts()
        if tts.is_available and reply:
            audio_path = await tts.synthesize(reply, emotion=emotion)
            if audio_path:
                audio_url = tts.get_audio_url(audio_path)
    except Exception as tts_err:
        logger.warning(f"[CameraVision] TTS error: {tts_err}")

    ms = int((time.time() - start) * 1000)
    logger.info(f"[CameraVision] Done in {ms}ms: '{reply[:60]}'")
    return {
        "reply":              reply,
        "emotion":            emotion,
        "audio_url":          audio_url,
        "processing_time_ms": ms,
    }


async def _analyze_camera_frame(
    image_b64: str,
    question: str,
    mime_type: str = "image/jpeg",
) -> tuple[str, str]:
    """
    Kirim frame kamera ke Vision LLM → generate reply NAIRA.
    Priority: Ollama (lokal, gratis) → OpenRouter vision → Gemini → text fallback.
    """
    from backend.config import settings

    # 1. Ollama lokal (paling cepat, tidak butuh internet)
    if settings.OLLAMA_VISION_MODEL:
        result = await _try_ollama_camera(image_b64, question, mime_type)
        if result:
            logger.info("[CameraVision] Pakai Ollama lokal ✅")
            return result

    # 2. 9Router lokal (combo model, Capacity auto-switch)
    if settings.NINEROUTER_API_KEY:
        result = await _try_ninerouter_camera(image_b64, question, mime_type)
        if result:
            logger.info("[CameraVision] Pakai 9Router ✅")
            return result

    # 3. OpenRouter vision (free tier cloud)
    if settings.OPENROUTER_API_KEY:
        result = await _try_openrouter_camera(image_b64, question, mime_type)
        if result:
            logger.info("[CameraVision] Pakai OpenRouter ✅")
            return result

    # 4. Gemini cloud (fallback terakhir)
    if settings.GEMINI_API_KEY:
        result = await _try_gemini_camera(image_b64, question, mime_type)
        if result:
            logger.info("[CameraVision] Pakai Gemini ✅")
            return result

    # Text-only fallback (tanpa gambar)
    return await _camera_text_fallback(question)


async def _try_ninerouter_camera(
    image_b64: str,
    question: str,
    mime_type: str,
) -> Optional[tuple[str, str]]:
    """
    Kirim frame ke 9Router vision combo.
    Gunakan 'Capacity auto-switch' agar otomatis pilih model yang support gambar.
    """
    try:
        import httpx, re as _re
        from backend.config import settings
        from backend.memory.short_term import get_session_memory

        api_key  = settings.NINEROUTER_API_KEY
        base_url = settings.NINEROUTER_BASE_URL
        model    = settings.NINEROUTER_VISION_COMBO
        if not api_key:
            return None

        memory  = get_session_memory()
        history = memory.get_history()[-3:]

        system_msg = (
            "Kamu adalah NAIRA, AI companion yang sedang melihat lewat kamera webcam user. "
            "Kepribadian: tsundere-friendly, casual, bahasa Indonesia gaul (gw/lo). "
            "Jawab pertanyaan singkat, natural, in-character berdasarkan apa yang terlihat."
        )

        msgs = [{"role": "system", "content": system_msg}]
        for h in history:
            msgs.append({"role": h["role"], "content": h["content"]})
        msgs.append({
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_b64}"}},
                {"type": "text", "text": question},
            ],
        })

        logger.info(f"[CameraVision-9Router] Kirim ke combo '{model}'...")
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": model, "messages": msgs, "max_tokens": 200, "temperature": 0.7},
            )

        if r.status_code in (429, 502, 503, 504):
            logger.warning(f"[CameraVision-9Router] HTTP {r.status_code}, skip")
            return None
        if r.status_code != 200:
            logger.warning(f"[CameraVision-9Router] HTTP {r.status_code}: {r.text[:120]}")
            return None

        reply = r.json()["choices"][0]["message"]["content"].strip()
        reply = _re.sub(r"<think>.*?</think>", "", reply, flags=_re.DOTALL).strip()
        if not reply:
            return None

        logger.info(f"[CameraVision-9Router] OK: {reply[:80]}")
        low = reply.lower()
        emotion = "caring" if any(w in low for w in ["maaf", "kasihan", "sedih"]) else \
                  "excited" if any(w in low for w in ["wow", "serius", "beneran"]) else "playful"
        return reply, emotion

    except Exception as e:
        logger.warning(f"[CameraVision-9Router] Error: {e}")
        return None


async def _try_openrouter_camera(
    image_b64: str,
    question: str,
    mime_type: str,
) -> Optional[tuple[str, str]]:
    """
    Kirim frame ke OpenRouter vision model (gratis tier tersedia).
    Model default: qwen/qwen2.5-vl-72b-instruct:free
    Pakai OpenAI-compatible API dengan image_url format.
    """
    try:
        import httpx, re as _re
        from backend.config import settings
        from backend.memory.short_term import get_session_memory

        api_key = settings.OPENROUTER_API_KEY
        model   = settings.OPENROUTER_VISION_MODEL
        if not api_key or not model:
            return None

        memory  = get_session_memory()
        history = memory.get_history()[-3:]

        system_msg = (
            "Kamu adalah NAIRA, AI companion yang sedang melihat lewat kamera webcam user. "
            "Kepribadian: tsundere-friendly, casual, bahasa Indonesia gaul (gw/lo). "
            "Jawab pertanyaan singkat, natural, in-character berdasarkan apa yang terlihat di kamera."
        )

        msgs = [{"role": "system", "content": system_msg}]
        for h in history:
            msgs.append({"role": h["role"], "content": h["content"]})

        # Format multimodal OpenAI image_url
        msgs.append({
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{image_b64}"},
                },
                {"type": "text", "text": question},
            ],
        })

        logger.info(f"[CameraVision-OpenRouter] Kirim ke {model}...")
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type":  "application/json",
                    "HTTP-Referer":  "https://github.com/naira-ai-companion",
                    "X-Title":       "NAIRA AI Companion",
                },
                json={
                    "model":       model,
                    "messages":    msgs,
                    "max_tokens":  200,
                    "temperature": 0.7,
                },
            )

        if r.status_code == 429:
            logger.warning("[CameraVision-OpenRouter] Rate limit 429, skip")
            return None
        if r.status_code != 200:
            logger.warning(f"[CameraVision-OpenRouter] HTTP {r.status_code}: {r.text[:120]}")
            return None

        reply = r.json()["choices"][0]["message"]["content"].strip()
        reply = _re.sub(r"<think>.*?</think>", "", reply, flags=_re.DOTALL).strip()
        if not reply:
            return None

        logger.info(f"[CameraVision-OpenRouter] OK: {reply[:80]}")

        low = reply.lower()
        if any(w in low for w in ["maaf", "kasihan", "sedih"]):
            emotion = "caring"
        elif any(w in low for w in ["haha", "wkwk", "lucu", "kocak"]):
            emotion = "playful"
        elif any(w in low for w in ["wow", "serius", "beneran"]):
            emotion = "excited"
        else:
            emotion = "playful"

        return reply, emotion

    except Exception as e:
        logger.warning(f"[CameraVision-OpenRouter] Error: {e}")
        return None


async def _try_gemini_camera(
    image_b64: str,
    question: str,
    mime_type: str,
) -> Optional[tuple[str, str]]:
    """Kirim frame ke Gemini Vision dan hasilkan reply NAIRA."""
    try:
        import httpx
        from backend.config import settings
        from backend.ai.llm_client import generate_response
        from backend.memory.short_term import get_session_memory

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.GEMINI_VISION_MODEL}:generateContent"
            f"?key={settings.GEMINI_API_KEY}"
        )
        # Describe apa yang dilihat kamera
        describe_prompt = (
            f"Ini adalah frame dari kamera webcam user. "
            f"User bertanya: '{question}'\n"
            f"Deskripsikan secara singkat dan akurat apa yang terlihat di gambar "
            f"yang relevan dengan pertanyaan user. "
            f"Jawab dalam bahasa Indonesia, 1-2 kalimat saja."
        )
        payload = {
            "contents": [{"parts": [
                {"text": describe_prompt},
                {"inline_data": {"mime_type": mime_type, "data": image_b64}},
            ]}],
            "generationConfig": {"maxOutputTokens": 150, "temperature": 0.3},
        }
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(url, json=payload)
        if r.status_code != 200:
            logger.warning(f"[CameraVision-Gemini] HTTP {r.status_code}: {r.text[:100]}")
            return None

        data = r.json()
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        vision_desc = " ".join(p.get("text", "") for p in parts).strip()

        if not vision_desc:
            return None

        logger.info(f"[CameraVision-Gemini] Vision desc: {vision_desc[:80]}")

        # Sekarang minta NAIRA balas pertanyaan user berdasarkan deskripsi
        memory   = get_session_memory()
        history  = memory.get_history()
        camera_ctx = (
            f"[KAMERA AKTIF] NAIRA melihat lewat webcam user. "
            f"Yang terlihat di kamera: {vision_desc}. "
            f"User bertanya: '{question}'. "
            f"Jawab sebagai NAIRA — natural, casual, bisa bercanda tapi akurat."
        )
        messages = history + [{"role": "user", "content": camera_ctx}]
        llm_result = await generate_response(messages)
        reply   = (llm_result.get("reply") or "").strip()
        emotion = llm_result.get("emotion", "playful")
        return reply or None, emotion

    except Exception as e:
        logger.warning(f"[CameraVision-Gemini] Error: {e}")
        return None


async def _try_ollama_camera(
    image_b64: str,
    question: str,
    mime_type: str,
) -> Optional[tuple[str, str]]:
    """
    Kirim frame ke Ollama vision model lokal (qwen3-vl:4b).
    Coba /api/generate dulu (lebih simpel), fallback ke /api/chat.
    Timeout 90s untuk CPU inference.
    """
    try:
        import httpx, re
        from backend.config import settings
        from backend.memory.short_term import get_session_memory

        base_url  = settings.OLLAMA_BASE_URL
        model     = settings.OLLAMA_VISION_MODEL
        timeout   = 90  # CPU inference butuh waktu

        # ── System personality prompt ────────────────────────────────
        system_msg = (
            "Kamu adalah NAIRA, AI companion yang sedang melihat lewat kamera webcam user. "
            "Kepribadian: tsundere-friendly, casual, bahasa Indonesia gaul (gw/lo). "
            "Jawab pertanyaan singkat, natural, in-character. Tidak perlu menjelaskan bahwa kamu AI."
        )
        full_prompt = f"{system_msg}\n\nUser bertanya: {question}\nJawab singkat dan langsung."

        reply = None

        # ── Format 1: /api/generate (lebih universal) ─────────────────
        try:
            logger.info(f"[CameraVision-Ollama] Format /generate → {model}")
            async with httpx.AsyncClient(timeout=timeout) as c:
                r = await c.post(f"{base_url}/api/generate", json={
                    "model":  model,
                    # /no_think: instruksi qwen3 untuk skip chain-of-thought
                    "prompt": f"/no_think\n{full_prompt}",
                    "images": [image_b64],
                    "stream": False,
                    "think":  False,
                    "options": {
                        # qwen3-vl thinking ~500-700 token, jawaban ~200 → total 2000 aman
                        "num_predict": 2000,
                        "temperature": 0.7,
                    },
                })
            if r.status_code == 200:
                data = r.json()
                resp_raw = data.get("response", "").strip()
                # Strip <think>...</think> dari response (qwen3 embed thinking di sini juga)
                import re as _re
                reply = _re.sub(r"<think>.*?</think>", "", resp_raw, flags=_re.DOTALL).strip()
                logger.info(f"[CameraVision-Ollama] /generate OK, response={len(reply)}, thinking={len(data.get('thinking',''))}")
            else:
                logger.warning(f"[CameraVision-Ollama] /generate HTTP {r.status_code}: {r.text[:150]}")
        except Exception as e1:
            logger.warning(f"[CameraVision-Ollama] /generate error: {e1}")

        # ── Format 2: /api/chat fallback ──────────────────────────────
        if not reply:
            try:
                logger.info(f"[CameraVision-Ollama] Format /chat → {model}")
                memory  = get_session_memory()
                history = memory.get_history()[-3:]
                msgs    = [{"role": "system", "content": system_msg}]
                for h in history:
                    msgs.append({"role": h["role"], "content": h["content"]})
                msgs.append({
                    "role":    "user",
                    # /no_think di content: skip thinking untuk qwen3-vl
                    "content": f"/no_think\n{question}",
                    "images":  [image_b64],
                })
                async with httpx.AsyncClient(timeout=timeout) as c:
                    r = await c.post(f"{base_url}/api/chat", json={
                        "model":    model,
                        "messages": msgs,
                        "stream":   False,
                        "think":    False,
                        "options":  {"num_predict": 2000, "temperature": 0.7},
                    })
                if r.status_code == 200:
                    import re as _re2
                    data  = r.json()
                    raw   = data.get("message", {}).get("content", "").strip()
                    reply = _re2.sub(r"<think>.*?</think>", "", raw, flags=_re2.DOTALL).strip()
                    logger.info(f"[CameraVision-Ollama] /chat OK, len={len(reply)}")
                else:
                    logger.warning(f"[CameraVision-Ollama] /chat HTTP {r.status_code}: {r.text[:150]}")
            except Exception as e2:
                logger.warning(f"[CameraVision-Ollama] /chat error: {e2}")

        if not reply:
            return None

        # Strip <think>...</think> (qwen3 models)
        reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.DOTALL).strip()
        if not reply:
            return None

        logger.info(f"[CameraVision-Ollama] Final reply: {reply[:100]}")

        # Simple emotion detection
        low = reply.lower()
        if any(w in low for w in ["maaf", "kasihan", "sedih"]):
            emotion = "caring"
        elif any(w in low for w in ["haha", "wkwk", "lucu", "kocak", "anjir"]):
            emotion = "playful"
        elif any(w in low for w in ["wow", "serius", "beneran", "interesting"]):
            emotion = "excited"
        else:
            emotion = "playful"

        return reply, emotion

    except Exception as e:
        logger.error(f"[CameraVision-Ollama] Unexpected error: {e}", exc_info=True)
        return None


async def _camera_text_fallback(question: str) -> tuple[str, str]:
    """Fallback saat vision tidak tersedia — NAIRA jujur nggak bisa lihat."""
    try:
        from backend.ai.llm_client import generate_response
        from backend.memory.short_term import get_session_memory
        memory  = get_session_memory()
        history = memory.get_history()
        ctx = (
            f"User mencoba menunjukkan sesuatu ke kamera dan bertanya: '{question}'. "
            f"Sayangnya sistem vision NAIRA sedang tidak tersedia. "
            f"Beritahu user dengan cara NAIRA yang khas — bisa sedikit lebay atau lucu."
        )
        messages = history + [{"role": "user", "content": ctx}]
        llm_result = await generate_response(messages)
        return (llm_result.get("reply") or "aduh, kameranya lagi error nih gw nggak keliatan apa-apa 😩"), "pouty"
    except Exception:
        return "aduh, kameranya lagi error nih 😩", "pouty"
