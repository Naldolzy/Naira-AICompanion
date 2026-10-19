"""
response_parser.py -- Parser output LLM untuk NAIRA AI
Memisahkan teks balasan dan tag emosi dari response LLM
"""

import json
import re
from typing import Optional

# Daftar emotion state yang valid (sesuai Personality Bible)
VALID_EMOTIONS = {
    "neutral",
    "playful",
    "smug",
    "caring",
    "pouty",
    "excited",
    "flustered",
}

# Emotion default jika parsing gagal
DEFAULT_EMOTION = "neutral"


def extract_json_from_text(text: str) -> Optional[dict]:
    """
    Cari dan parse blok JSON dari teks.
    Handles: JSON murni, JSON dalam markdown code block, JSON campur teks lain.
    """
    # Coba langsung parse full teks
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass

    # Cari JSON dalam markdown code block ```json ... ```
    markdown_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if markdown_match:
        try:
            return json.loads(markdown_match.group(1))
        except json.JSONDecodeError:
            pass

    # Cari JSON object mana pun dalam teks
    json_match = re.search(r"\{[^{}]*\}", text, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass

    return None


def validate_emotion(emotion: str) -> str:
    """Validasi emotion tag -- kembalikan DEFAULT_EMOTION jika tidak valid."""
    if isinstance(emotion, str) and emotion.lower() in VALID_EMOTIONS:
        return emotion.lower()
    return DEFAULT_EMOTION


def parse_response(raw_output: str) -> dict:
    """
    Parse output mentah LLM menjadi dict terstruktur:
    {"reply": str, "emotion": str, "tool": str|None, "tool_args": dict|None}

    Selalu berhasil (dengan fallback) -- tidak pernah raise exception.
    """
    if not raw_output or not raw_output.strip():
        return {"reply": "...", "emotion": DEFAULT_EMOTION}

    parsed = extract_json_from_text(raw_output)

    if parsed and isinstance(parsed, dict):
        reply = parsed.get("reply") or parsed.get("text") or parsed.get("response", "")
        emotion = parsed.get("emotion", DEFAULT_EMOTION)

        if not isinstance(reply, str):
            reply = str(reply)

        result = {
            "reply":     reply.strip() or raw_output.strip(),
            "emotion":   validate_emotion(emotion),
        }
        # Teruskan tool fields jika ada
        if parsed.get("tool"):
            result["tool"]      = parsed["tool"]
            result["tool_args"] = parsed.get("tool_args", {})
        return result

    # Fallback: kembalikan teks mentah dengan emotion neutral
    clean_text = raw_output.strip().replace("\n", " ")
    return {"reply": clean_text, "emotion": DEFAULT_EMOTION}


def format_for_websocket(
    parsed_response: dict,
    audio_url: Optional[str] = None,
    duration_ms: int = 0,
) -> dict:
    """
    Format response ke schema WebSocket Backend -> Frontend.
    Sesuai spec di API Architecture doc.
    """
    payload = {
        "text":              parsed_response.get("reply", ""),
        "emotion":           parsed_response.get("emotion", DEFAULT_EMOTION),
        "audio_url":         audio_url,
        "duration_ms":       duration_ms,
    }
    # Sertakan tool execution info jika ada
    if parsed_response.get("tool_executed"):
        payload["tool_executed"] = parsed_response["tool_executed"]
        payload["tool_result"]   = parsed_response.get("tool_result", "")
        payload["tool_success"]  = parsed_response.get("tool_success", False)
    return {"type": "speak", "payload": payload}
