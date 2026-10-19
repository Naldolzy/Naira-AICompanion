"""
fact_extractor.py — Auto-extract fakta penting dari percakapan via LLM
Dipanggil secara periodik (misal setiap 5 turn) untuk mengisi long-term memory
"""

import json
import httpx
from typing import Optional
from pathlib import Path

from backend.config import settings

# Prompt untuk minta LLM extract fakta dari percakapan
EXTRACT_PROMPT = """Kamu adalah sistem ekstraksi fakta. Baca percakapan berikut antara user dan NAIRA.
Identifikasi maksimal 3 fakta STABIL tentang user yang layak diingat jangka panjang.

Contoh fakta yang LAYAK disimpan:
- Nama user
- Pekerjaan/kuliah
- Kota tinggal
- Hobi utama
- Preferensi penting (tidak suka X, suka Y)

Contoh yang TIDAK layak disimpan:
- Mood sesaat ("lagi sedih hari ini")
- Kejadian sekali ("tadi makan nasi")
- Info sensitif tanpa konteks jelas

Kembalikan HANYA JSON array, tanpa teks lain:
["fakta 1", "fakta 2"]
atau [] jika tidak ada fakta baru yang layak disimpan.
"""


async def extract_facts_from_conversation(conversation_history: list[dict]) -> list[str]:
    """
    Minta LLM mengekstrak fakta penting dari riwayat percakapan.
    Hanya dipanggil setiap N turn untuk hemat token.
    
    Return: list string fakta yang sudah diekstrak.
    """
    if not conversation_history or len(conversation_history) < 4:
        # Butuh minimal 2 turn (4 message) untuk ada fakta bermakna
        return []

    if not settings.LLM_API_KEY:
        return []

    # Buat ringkasan percakapan untuk dikirim ke LLM
    convo_text = "\n".join(
        f"{'User' if m['role'] == 'user' else 'NAIRA'}: {m['content']}"
        for m in conversation_history[-10:]  # Ambil 10 message terakhir saja
    )

    model = settings.LLM_MODEL

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            # === Claude ===
            if "claude" in model.lower():
                response = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": settings.LLM_API_KEY,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": model,
                        "max_tokens": 256,
                        "system": EXTRACT_PROMPT,
                        "messages": [{"role": "user", "content": f"Percakapan:\n{convo_text}"}],
                    },
                )
                response.raise_for_status()
                raw = response.json()["content"][0]["text"]

            # === OpenAI ===
            elif "gpt" in model.lower():
                base_url = settings.LLM_BASE_URL or "https://api.openai.com/v1"
                response = await client.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {settings.LLM_API_KEY}"},
                    json={
                        "model": model,
                        "max_tokens": 256,
                        "messages": [
                            {"role": "system", "content": EXTRACT_PROMPT},
                            {"role": "user", "content": f"Percakapan:\n{convo_text}"},
                        ],
                    },
                )
                response.raise_for_status()
                raw = response.json()["choices"][0]["message"]["content"]

            # === Gemini ===
            elif "gemini" in model.lower():
                response = await client.post(
                    f"https://generativelanguage.googleapis.com/v1/models/{model}:generateContent",
                    params={"key": settings.LLM_API_KEY},
                    json={
                        "system_instruction": {"parts": [{"text": EXTRACT_PROMPT}]},
                        "contents": [{"role": "user", "parts": [{"text": f"Percakapan:\n{convo_text}"}]}],
                        "generationConfig": {"maxOutputTokens": 256},
                    },
                )
                response.raise_for_status()
                raw = response.json()["candidates"][0]["content"]["parts"][0]["text"]

            # === Groq / OpenAI-compatible (llama, mistral, dsb) ===
            else:
                base_url = settings.LLM_BASE_URL or "https://api.groq.com/openai/v1"
                response = await client.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {settings.LLM_API_KEY}"},
                    json={
                        "model": model,
                        "max_tokens": 256,
                        "temperature": 0,
                        "messages": [
                            {"role": "system", "content": EXTRACT_PROMPT},
                            {"role": "user", "content": f"Percakapan:\n{convo_text}"},
                        ],
                    },
                )
                response.raise_for_status()
                raw = response.json()["choices"][0]["message"]["content"]

        # Parse JSON array dari response
        raw = raw.strip()
        # Bersihkan jika ada markdown code block
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        facts = json.loads(raw)
        if isinstance(facts, list):
            # Filter: hanya string, max 200 char per fakta
            return [f for f in facts if isinstance(f, str) and 5 < len(f) < 200]
        return []

    except Exception as e:
        print(f"[FactExtractor] Gagal ekstrak fakta: {e}")
        return []


# Counter untuk track kapan extract berikutnya
_turn_counter = 0
EXTRACT_EVERY_N_TURNS = 5  # Extract fakta setiap 5 turn


def should_extract_now() -> bool:
    """Cek apakah sekarang waktunya extract fakta."""
    global _turn_counter
    _turn_counter += 1
    return _turn_counter % EXTRACT_EVERY_N_TURNS == 0


def reset_counter():
    """Reset counter (saat sesi baru)."""
    global _turn_counter
    _turn_counter = 0
