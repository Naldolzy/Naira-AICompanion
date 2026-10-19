"""
llm_client.py — Wrapper pemanggilan LLM untuk NAIRA AI
Mendukung mode 'cloud' (Claude/GPT/Gemini) dan 'local' (Ollama)
"""

import json
import re
import httpx
from pathlib import Path
from typing import Optional

from backend.config import settings


# Baca system prompt personality dari file .md
PERSONALITY_PROMPT_PATH = Path(__file__).parent / "prompt_templates" / "personality.md"
_SYSTEM_PROMPT_CACHE: Optional[str] = None
_FULL_SYSTEM_PROMPT_CACHE: Optional[str] = None


def get_system_prompt() -> str:
    """Baca system prompt dari file personality.md (di-cache setelah pertama kali baca)."""
    global _SYSTEM_PROMPT_CACHE
    if _SYSTEM_PROMPT_CACHE is None:
        if PERSONALITY_PROMPT_PATH.exists():
            _SYSTEM_PROMPT_CACHE = PERSONALITY_PROMPT_PATH.read_text(encoding="utf-8")
        else:
            _SYSTEM_PROMPT_CACHE = (
                "Kamu adalah NAIRA, AI companion ceria dan jahil. "
                'Selalu balas dalam JSON: {"reply": "...", "emotion": "neutral"}'
            )
    return _SYSTEM_PROMPT_CACHE


def get_full_system_prompt() -> str:
    """
    System prompt lengkap: personality + daftar tools yang tersedia.
    Di-cache terpisah agar bisa di-invalidate jika tools berubah.
    """
    global _FULL_SYSTEM_PROMPT_CACHE
    if _FULL_SYSTEM_PROMPT_CACHE is None:
        try:
            # Import lazy agar tidak circular
            from backend.tools import get_tool_prompt_block
            # Pastikan tools sudah diload
            import backend.tools.browser_tools  # noqa: F401
            tool_block = get_tool_prompt_block()
        except Exception:
            tool_block = ""
        base = get_system_prompt()
        _FULL_SYSTEM_PROMPT_CACHE = base + ("\n\n" + tool_block if tool_block else "")
    return _FULL_SYSTEM_PROMPT_CACHE


def _extract_json_balanced(text: str) -> Optional[dict]:
    r"""
    Ekstrak JSON pertama yang valid dari teks menggunakan balanced-bracket scanner.
    Lebih akurat dari greedy regex \{.*\} yang bisa match terlalu banyak.
    """
    start = text.find('{')
    if start == -1:
        return None

    depth = 0
    in_string = False
    escape = False

    for i, ch in enumerate(text[start:], start=start):
        if escape:
            escape = False
            continue
        if ch == '\\' and in_string:
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if not in_string:
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    candidate = text[start:i+1]
                    try:
                        return json.loads(candidate)
                    except json.JSONDecodeError:
                        # Coba lanjut cari JSON berikutnya
                        nxt = text.find('{', i + 1)
                        if nxt == -1:
                            return None
                        start = nxt
                        depth = 0
                        continue
    return None


def parse_llm_response(raw_text: str) -> dict:
    """
    Parse output mentah LLM menjadi {"reply": str, "emotion": str}.
    Multi-strategy: XML strip → langsung → balanced bracket → fallback.
    Juga forward field 'tool' dan 'tool_args' jika ada.
    """
    valid_emotions = {"neutral", "playful", "smug", "caring", "pouty", "excited", "flustered"}

    text = raw_text.strip()

    # Strip <think>...</think> blocks (Qwen3 reasoning models)
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()

    # ── Strategy 0: Strip XML tool_call blocks ────────────────────────────────
    # Beberapa versi Qwen/Groq emit: <tool_call><function=X>{args}</function></tool_call>
    # Ini BUKAN format kita — strip dulu, coba ambil sisa teks / JSON-nya
    xml_tool_pattern = re.compile(
        r'<tool_call>.*?</tool_call>', re.DOTALL | re.IGNORECASE
    )
    if xml_tool_pattern.search(text):
        # Coba extract nama tool dan args dari XML format
        fn_match   = re.search(r'<function=([^>]+)>', text, re.IGNORECASE)
        args_match = re.search(r'<function[^>]*>\s*(\{.*?\})\s*</function>', text, re.DOTALL)
        fn_name    = fn_match.group(1).strip() if fn_match else None
        fn_args    = {}
        if args_match:
            try:
                fn_args = json.loads(args_match.group(1))
            except Exception:
                pass

        # Strip semua XML tags dari teks
        text_clean = xml_tool_pattern.sub('', text).strip()
        text_clean = re.sub(r'<[^>]+>', '', text_clean).strip()

        # Kalau tool yang diminta ada di registry kita → forward
        if fn_name:
            from backend.tools import _TOOLS
            if fn_name in _TOOLS:
                print(f"[Parser] XML tool_call detected: {fn_name}({fn_args})")
                return {
                    "reply":     text_clean or f"Oke, gw {fn_name.replace('_', ' ')} sekarang!",
                    "emotion":   "excited",
                    "tool":      fn_name,
                    "tool_args": fn_args,
                }
            else:
                # Tool tidak dikenal → strip XML, lanjut parse sisa teks
                print(f"[Parser] XML tool_call unknown tool: {fn_name!r}, stripped.")

        # Selalu update `text` ke versi bersih setelah strip XML
        text = text_clean if text_clean else ""

    def _build_result(data: dict) -> dict:
        """Helper: build result dict dari parsed JSON, termasuk tool fields."""
        emotion = data.get("emotion", "neutral")
        if emotion not in valid_emotions:
            emotion = "neutral"
        result = {
            "reply":   str(data.get("reply", "")).strip(),
            "emotion": emotion,
        }
        # Forward tool fields agar execute_tool bisa jalan
        if data.get("tool"):
            result["tool"]      = data["tool"]
            result["tool_args"] = data.get("tool_args", {})
        return result

    # Strategy 1: langsung parse JSON
    try:
        data = json.loads(text)
        if isinstance(data, dict) and "reply" in data:
            return _build_result(data)
    except json.JSONDecodeError:
        pass

    # Strategy 2: balanced-bracket JSON extractor
    data = _extract_json_balanced(text)
    if data and isinstance(data, dict) and "reply" in data:
        r = _build_result(data)
        if not r["reply"]:
            r["reply"] = text
        return r

    # Strategy 3: cari key "reply" secara manual dengan regex
    try:
        reply_match   = re.search(r'"reply"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
        emotion_match = re.search(r'"emotion"\s*:\s*"([^"]+)"', text)
        if reply_match:
            reply   = reply_match.group(1).replace('\\n', ' ').replace('\\"', '"')
            emotion = emotion_match.group(1) if emotion_match else "neutral"
            if emotion not in valid_emotions:
                emotion = "neutral"
            return {"reply": reply.strip(), "emotion": emotion}
    except Exception:
        pass

    # Fallback: kembalikan teks mentah (sudah ter-strip dari XML)
    print(f"[Parser] Gagal parse JSON, pakai raw text. Preview: {text[:80]}")
    return {"reply": text, "emotion": "neutral"}




async def call_llm_cloud(messages: list[dict], extra_system: str = "") -> dict:
    """
    Panggil LLM cloud (Anthropic Claude / OpenAI / Gemini).
    Otomatis detect provider dari LLM_MODEL.
    extra_system: teks tambahan yang di-append ke system prompt (untuk perception context).
    """
    model = settings.LLM_MODEL
    api_key = settings.LLM_API_KEY

    if not api_key:
        raise ValueError("LLM_API_KEY tidak di-set di environment. Cek file .env kamu!")

    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        # === Anthropic Claude ===
        if "claude" in model.lower():
            system_prompt = get_system_prompt()
            # Pisahkan system message dari history
            user_messages = [m for m in messages if m["role"] != "system"]

            response = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model,
                    "max_tokens": 512,
                    "system": system_prompt,
                    "messages": user_messages,
                },
            )
            response.raise_for_status()
            raw_text = response.json()["content"][0]["text"]
            return parse_llm_response(raw_text)

        # === OpenAI / Groq / OpenRouter / OpenAI-compatible ===
        elif (
            "gpt" in model.lower()
            or "openai" in model.lower()
            or api_key.startswith("gsk_")           # Groq key
            or "groq.com" in (settings.LLM_BASE_URL or "")
            or "openrouter.ai" in (settings.LLM_BASE_URL or "")
            or (settings.LLM_BASE_URL and "llama" in model.lower())
            or (settings.LLM_BASE_URL and "mixtral" in model.lower())
            or (settings.LLM_BASE_URL and "gemma" in model.lower())
            or (settings.LLM_BASE_URL and "qwen" in model.lower())
        ):
            base_url = settings.LLM_BASE_URL or "https://api.openai.com/v1"
            system_prompt = get_full_system_prompt()  # personality + tools
            if extra_system:
                system_prompt = system_prompt + "\n\n" + extra_system
            full_messages = [{"role": "system", "content": system_prompt}] + messages

            # Catatan: response_format json_object TIDAK didukung oleh semua model
            # (misal: Qwen di Groq). JSON output dijamin oleh system prompt.
            # Untuk model OpenAI asli, bisa ditambahkan kembali jika diperlukan.
            request_body = {
                "model": model,
                "messages": full_messages,
                "max_tokens": 512,
                "temperature": 0.85,
            }

            response = await client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=request_body,
            )
            response.raise_for_status()
            raw_text = response.json()["choices"][0]["message"]["content"]
            return parse_llm_response(raw_text)

        # === Google Gemini ===
        elif "gemini" in model.lower():
            system_prompt = get_system_prompt()
            # Format pesan untuk Gemini API v1
            contents = []
            for m in messages:
                role = "user" if m["role"] == "user" else "model"
                contents.append({"role": role, "parts": [{"text": m["content"]}]})

            # Pastikan tidak dimulai dengan 'model' role
            if contents and contents[0]["role"] == "model":
                contents = contents[1:]

            response = await client.post(
                f"https://generativelanguage.googleapis.com/v1/models/{model}:generateContent",
                params={"key": api_key},
                json={
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                    "generationConfig": {"maxOutputTokens": 512},
                },
            )
            response.raise_for_status()
            raw_text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
            return parse_llm_response(raw_text)

        else:
            raise ValueError(f"Provider tidak dikenali dari model: {model}. Set LLM_MODEL dengan benar.")


async def call_llm_local(messages: list[dict], extra_system: str = "") -> dict:
    """
    Panggil LLM lokal via Ollama (untuk deployment).
    Pastikan Ollama sudah running di localhost:11434.
    """
    base_url = settings.LLM_BASE_URL or "http://localhost:11434"
    system_prompt = get_full_system_prompt()  # personality + tools
    if extra_system:
        system_prompt = system_prompt + "\n\n" + extra_system
    full_messages = [{"role": "system", "content": system_prompt}] + messages

    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(
            f"{base_url}/api/chat",
            json={
                "model": settings.LLM_MODEL,
                "messages": full_messages,
                "stream": False,
                "options": {"num_predict": 512},
            },
        )
        response.raise_for_status()
        raw_text = response.json()["message"]["content"]
        return parse_llm_response(raw_text)


async def call_llm_openrouter(
    messages: list[dict],
    extra_system: str = "",
    vision_image_b64: str | None = None,
    vision_mime: str = "image/jpeg",
) -> dict:
    """
    Panggil model via OpenRouter (https://openrouter.ai).
    OpenRouter = agregator — satu API key untuk ratusan model (Llama, Gemini, Claude, dll.)
    API 100% OpenAI-compatible, cukup beda base URL + 2 header tambahan.

    Mendukung vision (multimodal) jika vision_image_b64 diisi.
    Model gratis: meta-llama/llama-3.3-70b-instruct:free
                  qwen/qwen3-235b-a22b:free
                  qwen/qwen2.5-vl-72b-instruct:free  (vision)
    """
    api_key = settings.OPENROUTER_API_KEY
    if not api_key:
        raise ValueError("OPENROUTER_API_KEY tidak di-set. Isi di .env!")

    model = (
        settings.OPENROUTER_VISION_MODEL
        if vision_image_b64
        else settings.OPENROUTER_CHAT_MODEL
    )

    system_prompt = get_full_system_prompt()
    if extra_system:
        system_prompt = system_prompt + "\n\n" + extra_system

    # Build pesan — embed gambar jika vision
    if vision_image_b64:
        history_msgs = messages[:-1] if messages else []
        last_text    = messages[-1].get("content", "") if messages else "lihat gambar ini"
        user_content = [
            {
                "type": "image_url",
                "image_url": {"url": f"data:{vision_mime};base64,{vision_image_b64}"},
            },
            {"type": "text", "text": last_text},
        ]
        full_messages = (
            [{"role": "system", "content": system_prompt}]
            + history_msgs
            + [{"role": "user", "content": user_content}]
        )
    else:
        full_messages = [{"role": "system", "content": system_prompt}] + messages

    import logging as _logging
    _logging.getLogger(__name__).info(
        f"[LLM-OpenRouter] model={model} vision={'yes' if vision_image_b64 else 'no'}"
    )

    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
        response = await client.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                # Header yang direkomendasikan OpenRouter
                "HTTP-Referer": "https://github.com/naira-ai-companion",
                "X-Title": "NAIRA AI Companion",
            },
            json={
                "model":       model,
                "messages":    full_messages,
                "max_tokens":  512,
                "temperature": 0.85,
            },
        )

    if response.status_code == 429:
        raise ConnectionError("429 Too Many Requests — OpenRouter rate limit.")
    response.raise_for_status()

    raw_text = response.json()["choices"][0]["message"]["content"]
    return parse_llm_response(raw_text)


async def call_llm_ninerouter(
    messages: list[dict],
    extra_system: str = "",
    vision_image_b64: str | None = None,
    vision_mime: str = "image/jpeg",
) -> dict:
    """
    Panggil model via 9Router (http://localhost:20128).
    9Router adalah local proxy yang support Combos:
    - Fallback: coba model berikutnya jika gagal
    - Round Robin: rotasi antar model
    - Fusion: gabungkan output semua model
    - Capacity auto-switch: pilih model yang support format (image, PDF, dll)

    Model = nama Combo yang dibuat di dashboard 9Router.
    API 100% OpenAI-compatible.
    """
    api_key  = settings.NINEROUTER_API_KEY
    base_url = settings.NINEROUTER_BASE_URL
    model    = (
        settings.NINEROUTER_VISION_COMBO
        if vision_image_b64
        else settings.NINEROUTER_CHAT_COMBO
    )

    if not api_key:
        raise ValueError("NINEROUTER_API_KEY tidak di-set. Isi di .env!")

    # Pakai compact personality — full personality.md ~2715 token
    # tidak muat di model dengan context 4k setelah ditambah history + output
    _compact_path = Path(__file__).parent / "prompt_templates" / "personality_compact.md"
    if _compact_path.exists():
        system_prompt = _compact_path.read_text(encoding="utf-8")
    else:
        # Fallback: potong full system prompt ke 800 char
        system_prompt = get_system_prompt()[:800]
    if extra_system:
        # Tambahkan extra_system (perception context) tapi batasi panjangnya
        system_prompt += "\n\n" + extra_system[:400]

    # Build messages — embed gambar jika vision
    if vision_image_b64:
        history_msgs = messages[:-1] if messages else []
        last_text    = messages[-1].get("content", "") if messages else "lihat gambar ini"
        user_content = [
            {
                "type": "image_url",
                "image_url": {"url": f"data:{vision_mime};base64,{vision_image_b64}"},
            },
            {"type": "text", "text": last_text},
        ]
        full_messages = (
            [{"role": "system", "content": system_prompt}]
            + history_msgs
            + [{"role": "user", "content": user_content}]
        )
    else:
        full_messages = [{"role": "system", "content": system_prompt}] + messages

    import logging as _logging
    _logging.getLogger(__name__).info(
        f"[LLM-9Router] combo={model} vision={'yes' if vision_image_b64 else 'no'}"
    )

    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
        response = await client.post(
            f"{base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type":  "application/json",
            },
            json={
                "model":       model,
                "messages":    full_messages,
                "max_tokens":  1024,   # system prompt ~2750 token, output butuh lebih
                "temperature": 0.85,
                "stream":      False,
            },
        )

    if response.status_code == 429:
        raise ConnectionError("429 Too Many Requests — 9Router / upstream rate limit.")
    if response.status_code in (502, 503, 504):
        raise ConnectionError(f"9Router tidak bisa reach upstream model (HTTP {response.status_code}).")
    response.raise_for_status()

    ct = response.headers.get("content-type", "")
    if "event-stream" in ct:
        # 9Router kirim SSE meski diminta non-streaming — parse manual
        import json as _json
        full_text = ""
        for line in response.text.splitlines():
            if line.startswith("data: ") and "[DONE]" not in line:
                try:
                    chunk = _json.loads(line[6:])
                    full_text += chunk["choices"][0]["delta"].get("content", "")
                except Exception:
                    pass
        raw_text = full_text
    else:
        raw_text = response.json()["choices"][0]["message"]["content"]

    return parse_llm_response(raw_text)


async def generate_response(
    conversation_history: list[dict],
    extra_system: str = "",
) -> dict:
    """
    Entry point utama: panggil LLM, execute tool jika diminta, return hasil.
    Response: {"reply": str, "emotion": str, "tool_executed": str|None, "tool_result": str|None}
    """
    import httpx as _httpx
    try:
        if settings.LLM_PROVIDER == "local":
            result = await call_llm_local(conversation_history, extra_system=extra_system)
        elif settings.LLM_PROVIDER == "openrouter":
            result = await call_llm_openrouter(conversation_history, extra_system=extra_system)
        elif settings.LLM_PROVIDER == "9router":
            result = await call_llm_ninerouter(conversation_history, extra_system=extra_system)
        else:
            result = await call_llm_cloud(conversation_history, extra_system=extra_system)
    except _httpx.HTTPStatusError as http_err:
        if http_err.response.status_code == 429:
            raise ConnectionError("429 Too Many Requests — Groq rate limit. Backoff aktif.")
        raise ConnectionError(f"LLM API error HTTP {http_err.response.status_code}: {http_err}")
    except _httpx.ConnectError:
        raise ConnectionError(
            f"Tidak bisa konek ke LLM API. Cek koneksi internet atau status Groq API."
        )
    except _httpx.TimeoutException:
        raise TimeoutError("LLM API timeout (>60s). Coba lagi sebentar.")

    # ── Cek apakah LLM minta jalankan tool ───────────────────────────────────
    tool_name = result.get("tool")
    tool_args = result.get("tool_args", {})
    if tool_name:
        import asyncio as _asyncio
        from backend.tools import execute_tool
        import backend.tools.browser_tools  # noqa: F401 ensure registered
        tool_result = await execute_tool(tool_name, tool_args or {})
        result["tool_executed"] = tool_name
        result["tool_result"]   = tool_result.get("result", "")
        result["tool_success"]  = tool_result.get("success", False)
        print(f"[Tool] Executed '{tool_name}': success={tool_result['success']} "
              f"result={tool_result['result']!r}")

    return result
