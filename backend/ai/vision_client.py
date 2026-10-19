"""
Vision LLM Client — routing multi-provider untuk analisa layar.

Priority chain:
  1. Groq vision (llama-4-scout) — jika model tersedia di plan
  2. Gemini Vision (gemini-2.0-flash) — via Google AI API (GEMINI_API_KEY)
  3. Ollama vision (moondream/llava) — jika server jalan & model diset di env
  4. Text-only fallback — window title + activity (selalu tersedia)
"""
from __future__ import annotations
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Groq vision models (butuh plan berbeda dari free tier)
GROQ_VISION_MODELS = [
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "meta-llama/llama-4-maverick-17b-128e-instruct",
]

_VISION_SYSTEM_PROMPT = (
    "Kamu adalah modul analisis layar untuk AI companion NAIRA. "
    "Deskripsikan apa yang terlihat di layar secara singkat dan factual. "
    "Fokus pada: aplikasi aktif, konten utama, aktivitas yang sedang dilakukan user. "
    "PENTING: Jika yang terlihat adalah antarmuka chat NAIRA sendiri (localhost:8000/ui), "
    "deskripsikan AKTIVITAS user (apakah sedang chat, membaca history, dll) — "
    "JANGAN deskripsikan elemen UI NAIRA (avatar emoji, tombol, parameter bar) karena "
    "itu hanya tampilan aplikasi, bukan aktivitas real user. "
    "Abaikan: password, kartu kredit, data personal sensitif. "
    "Output: 1-2 kalimat singkat Bahasa Indonesia. "
    "Jika tidak jelas: tulis 'layar tidak terbaca dengan jelas'."
)


async def describe_screen(
    image_b64: str,
    window_title: str = "",
    activity: str = "",
) -> Optional[str]:
    """
    Analisa konteks layar. Chain: 9Router → Groq → Gemini → Ollama → text fallback.
    Return None hanya jika semua gagal total.
    """
    # 0. 9Router vision (primary — pake combo AI-Companion yang sudah support vision)
    if image_b64:
        result = await _try_ninerouter_vision(image_b64, window_title, activity)
        if result:
            return result

    # 1. Groq vision (jika plan support)
    if image_b64:
        result = await _try_groq_vision(image_b64, window_title, activity)
        if result:
            return result

    # 2. Gemini vision (key tersedia di .env)
    if image_b64:
        result = await _try_gemini_vision(image_b64, window_title, activity)
        if result:
            return result

    # 3. Ollama vision lokal (jika OLLAMA_VISION_MODEL diset)
    if image_b64:
        result = await _try_ollama_vision(image_b64, window_title, activity)
        if result:
            return result

    # 4. Text-only fallback (selalu berhasil jika ada window title)
    if window_title or activity:
        return _text_only_context(window_title, activity)

    return None


# ── Provider 0: 9Router Vision ────────────────────────────────────────────

async def _try_ninerouter_vision(
    image_b64: str,
    window_title: str = "",
    activity: str = "",
) -> Optional[str]:
    """
    Coba 9Router vision (combo AI-Companion yang support multimodal).
    9Router otomatis pilih model vision yang tersedia (Gemini, Claude, dll).
    """
    # Model-model yang memang TIDAK bisa vision sama sekali
    # Catatan: gemini-3-flash di 9Router BISA vision via Vision Adapter — jangan masukkan!
    NON_VISION_MODELS: set = set()  # kosongkan, biarkan 9Router yang handle routing

    try:
        import httpx
        from backend.config import settings

        api_key  = settings.NINEROUTER_API_KEY
        base_url = settings.NINEROUTER_BASE_URL  # http://localhost:20128/v1
        combo    = getattr(settings, 'NINEROUTER_VISION_COMBO', '') or getattr(settings, 'NINEROUTER_CHAT_COMBO', '')

        if not api_key or not base_url or not combo:
            return None

        ctx = f" Window aktif: '{window_title}'." if window_title else ""
        # Tambah /no_think hint untuk model thinking agar tidak habis di reasoning
        prompt = (
            f"/no_think Deskripsikan layar ini dalam 1-2 kalimat singkat Bahasa Indonesia. "
            f"Fokus: aplikasi aktif dan aktivitas user yang terlihat.{ctx}"
        )

        async with httpx.AsyncClient(timeout=httpx.Timeout(40.0, connect=5.0)) as client:
            r = await client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model":       combo,
                    "max_tokens":  800,   # ← reasoning model butuh ~200 token thinking dulu
                    "temperature": 0.3,
                    "stream":      False,  # ← WAJIB: jangan SSE streaming
                    "messages": [
                        {"role": "system", "content": _VISION_SYSTEM_PROMPT},
                        {"role": "user", "content": [
                            {"type": "image_url", "image_url": {
                                "url": f"data:image/jpeg;base64,{image_b64}",
                                "detail": "low",
                            }},
                            {"type": "text", "text": prompt},
                        ]},
                    ],
                },
            )

        if r.status_code == 200:
            content_type = r.headers.get("content-type", "")

            # Jika masih SSE meski sudah stream=False, parse baris data
            if "text/event-stream" in content_type:
                import json as _json
                text_parts = []
                for line in r.text.splitlines():
                    if line.startswith("data:") and "[DONE]" not in line:
                        try:
                            chunk = _json.loads(line[5:].strip())
                            model_used = chunk.get("model", "")
                            # Cek apakah model yang dipilih 9Router support vision
                            if model_used in NON_VISION_MODELS:
                                logger.warning(
                                    f"[Vision:9Router] Model {model_used!r} tidak support vision. "
                                    f"Set combo vision ke model multimodal di 9Router dashboard."
                                )
                                return None
                            delta = chunk.get("choices", [{}])[0].get("delta", {}).get("content", "")
                            if delta:
                                text_parts.append(delta)
                        except Exception:
                            pass
                desc = "".join(text_parts).strip()
            else:
                # JSON biasa
                try:
                    data = r.json()
                    model_used = data.get("model", "")
                    if model_used in NON_VISION_MODELS:
                        logger.warning(
                            f"[Vision:9Router] Model {model_used!r} tidak support vision. "
                            f"Set combo vision ke model multimodal di 9Router dashboard."
                        )
                        return None
                    desc = data["choices"][0]["message"]["content"].strip()
                except Exception as e:
                    logger.debug(f"[Vision:9Router] Gagal parse JSON: {e}")
                    return None

            if desc and len(desc) > 5:
                logger.info(f"[Vision:9Router] {desc[:80]}")
                return desc
            else:
                logger.debug(f"[Vision:9Router] Response kosong atau terlalu pendek: {desc!r}")

        elif r.status_code == 400:
            logger.debug(f"[Vision:9Router] 400 (combo tidak support vision): {r.text[:80]}")
        else:
            logger.debug(f"[Vision:9Router] HTTP {r.status_code}: {r.text[:80]}")

    except (httpx.ConnectError, httpx.TimeoutException) as e:
        logger.debug(f"[Vision:9Router] Koneksi gagal (9Router tidak jalan?): {e}")
    except Exception as e:
        logger.debug(f"[Vision:9Router] error: {e}")
    return None



# ── Provider 1: Groq Vision ────────────────────────────────────────────────────

async def _try_groq_vision(
    image_b64: str,
    window_title: str = "",
    activity: str = "",
) -> Optional[str]:
    """Coba Groq vision models. Return None jika tidak tersedia."""
    try:
        import httpx
        from backend.config import settings

        api_key  = settings.LLM_API_KEY
        base_url = settings.LLM_BASE_URL or "https://api.groq.com/openai/v1"
        if not api_key:
            return None

        ctx = f" Window: '{window_title}'." if window_title else ""

        for model in GROQ_VISION_MODELS:
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=8.0)) as client:
                    r = await client.post(
                        f"{base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {api_key}"},
                        json={
                            "model": model,
                            "max_tokens": 120,
                            "temperature": 0.3,
                            "messages": [
                                {"role": "system", "content": _VISION_SYSTEM_PROMPT},
                                {"role": "user", "content": [
                                    {"type": "image_url", "image_url": {
                                        "url": f"data:image/jpeg;base64,{image_b64}",
                                        "detail": "low",
                                    }},
                                    {"type": "text", "text": f"Deskripsikan layar ini.{ctx}"},
                                ]},
                            ],
                        },
                    )
                    if r.status_code == 200:
                        desc = r.json()["choices"][0]["message"]["content"].strip()
                        logger.info(f"[Vision:Groq] {desc[:80]}")
                        return desc
                    elif r.status_code in (400, 404, 410):
                        logger.debug(f"[Vision:Groq] {model} tidak tersedia")
                        continue
                    elif r.status_code == 429:
                        logger.warning("[Vision:Groq] Rate limit — lanjut ke Gemini")
                        return None
            except (httpx.ConnectError, httpx.TimeoutException):
                continue
    except Exception as e:
        logger.debug(f"[Vision:Groq] error: {e}")
    return None


# ── Provider 2: Gemini Vision ──────────────────────────────────────────────────

async def _try_gemini_vision(
    image_b64: str,
    window_title: str = "",
    activity: str = "",
) -> Optional[str]:
    """Coba Gemini Vision API (gemini-2.0-flash). Return None jika gagal."""
    try:
        import httpx
        from backend.config import settings

        api_key = settings.GEMINI_API_KEY
        # Validasi format key — Gemini key valid dimulai dengan 'AIza'
        if not api_key:
            return None
        if not api_key.startswith("AIza"):
            logger.warning(f"[Vision:Gemini] API key mungkin tidak valid (format: '{api_key[:6]}...'). Harus dimulai dengan 'AIza'. Dapatkan key baru di aistudio.google.com")
            return None
        # Utamakan gemini-2.0-flash (lebih baru, stabil, gratis tier cukup)
        model   = settings.GEMINI_VISION_MODEL or "gemini-2.0-flash"

        ctx = f" Window aktif: '{window_title}'." if window_title else ""
        prompt = f"Deskripsikan apa yang kamu lihat di layar ini.{ctx}"

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={api_key}"
        )

        payload = {
            "contents": [{
                "parts": [
                    {"text": _VISION_SYSTEM_PROMPT + "\n\n" + prompt},
                    {"inline_data": {
                        "mime_type": "image/jpeg",
                        "data": image_b64,
                    }},
                ]
            }],
            "generationConfig": {
                "maxOutputTokens": 120,
                "temperature": 0.3,
            },
        }

        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=8.0)) as client:
            r = await client.post(url, json=payload)

            if r.status_code == 200:
                candidates = r.json().get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if parts:
                        desc = parts[0].get("text", "").strip()
                        if desc:
                            logger.info(f"[Vision:Gemini] {desc[:80]}")
                            return desc
                        else:
                            logger.warning("[Vision:Gemini] Response OK tapi text kosong")
                    else:
                        logger.warning(f"[Vision:Gemini] Candidates ada tapi parts kosong: {candidates[0]}")
                else:
                    logger.warning(f"[Vision:Gemini] Response 200 tapi candidates kosong: {r.json()}")
            elif r.status_code == 429:
                logger.warning("[Vision:Gemini] Rate limit")
            elif r.status_code == 400:
                logger.warning(f"[Vision:Gemini] 400 Bad Request: {r.text[:200]}")
            elif r.status_code == 404:
                logger.warning(f"[Vision:Gemini] 404 Model tidak ditemukan: {model} — coba fallback")
                # Fallback urutan: gemini-2.0-flash → gemini-1.5-flash → gemini-2.0-flash-lite
                for fallback_model in ["gemini-2.0-flash", "gemini-1.5-flash", "gemini-2.0-flash-lite"]:
                    if fallback_model == model:
                        continue
                    url2 = (
                        f"https://generativelanguage.googleapis.com/v1beta/models/"
                        f"{fallback_model}:generateContent?key={api_key}"
                    )
                    try:
                        r2 = await client.post(url2, json=payload)
                        if r2.status_code == 200:
                            candidates2 = r2.json().get("candidates", [])
                            if candidates2:
                                parts2 = candidates2[0].get("content", {}).get("parts", [])
                                if parts2:
                                    desc2 = parts2[0].get("text", "").strip()
                                    if desc2:
                                        logger.info(f"[Vision:Gemini/{fallback_model}] {desc2[:80]}")
                                        return desc2
                    except Exception:
                        continue
            else:
                logger.warning(f"[Vision:Gemini] HTTP {r.status_code}: {r.text[:150]}")

    except (ImportError, Exception) as e:
        logger.debug(f"[Vision:Gemini] error: {e}")
    return None


# ── Provider 3: Ollama Vision (lokal) ─────────────────────────────────────────

async def _try_ollama_vision(
    image_b64: str,
    window_title: str = "",
    activity: str = "",
) -> Optional[str]:
    """
    Coba Ollama vision lokal (moondream, llava, dll).
    Aktif hanya jika OLLAMA_VISION_MODEL diisi di .env.
    """
    try:
        import httpx
        from backend.config import settings

        model    = settings.OLLAMA_VISION_MODEL
        base_url = settings.OLLAMA_BASE_URL or "http://localhost:11434"
        if not model:
            return None  # disabled, skip

        ctx = f" Window: '{window_title}'." if window_title else ""
        prompt = f"Deskripsikan apa yang kamu lihat di layar ini secara singkat.{ctx}"

        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0)) as client:
            r = await client.post(
                f"{base_url}/api/generate",
                json={
                    "model":  model,
                    "prompt": prompt,
                    "images": [image_b64],
                    "stream": False,
                    "options": {"num_predict": 100, "temperature": 0.3},
                },
            )

        if r.status_code == 200:
            desc = r.json().get("response", "").strip()
            if desc:
                logger.info(f"[Vision:Ollama/{model}] {desc[:80]}")
                return desc
        elif r.status_code == 404:
            logger.warning(f"[Vision:Ollama] Model '{model}' belum diinstall. "
                           f"Jalankan: ollama pull {model}")
        else:
            logger.debug(f"[Vision:Ollama] HTTP {r.status_code}: {r.text[:80]}")

    except httpx.ConnectError:
        logger.debug("[Vision:Ollama] Server tidak jalan (ConnectError)")
    except Exception as e:
        logger.debug(f"[Vision:Ollama] error: {e}")
    return None


# ── Provider 4: Text-only fallback ────────────────────────────────────────────

def _text_only_context(window_title: str, activity: str) -> str:
    """
    Fallback tanpa gambar — buat deskripsi dari window title + aktivitas.
    Selalu berhasil selama ada salah satu data.
    """
    act_map = {
        "coding":   "sedang coding",
        "gaming":   "sedang main game",
        "browsing": "sedang browsing",
        "media":    "sedang nonton/dengerin musik",
        "chatting": "sedang chat",
    }
    act_desc = act_map.get(activity, "lagi di komputer")
    desc = f"User {act_desc}. Window aktif: '{window_title}'." if window_title else f"User {act_desc}."
    logger.debug(f"[Vision:TextFallback] {desc}")
    return desc
