import asyncio, sys, httpx, json
sys.path.insert(0, '.')
from backend.config import settings

async def main():
    # --- Test raw API dulu ---
    print(f"9Router: {settings.NINEROUTER_BASE_URL}")
    print(f"Combo chat: {settings.NINEROUTER_CHAT_COMBO}")
    msgs = [
        {"role": "system", "content": 'Kamu NAIRA. Balas JSON: {"reply": "...", "emotion": "neutral"}'},
        {"role": "user",   "content": "halo!"}
    ]
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(
            f"{settings.NINEROUTER_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {settings.NINEROUTER_API_KEY}", "Content-Type": "application/json"},
            json={"model": settings.NINEROUTER_CHAT_COMBO, "messages": msgs, "max_tokens": 1024, "stream": False}
        )
    print(f"Status: {r.status_code}, CT: {r.headers.get('content-type','?')[:40]}")

    if r.status_code == 200:
        data = r.json()
        finish = data["choices"][0].get("finish_reason")
        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        print(f"finish_reason: {finish}")
        print(f"usage: {usage}")
        print(f"content: {repr(content[:200])}")
    else:
        print(f"GAGAL: {r.text[:300]}")

    # --- Test via call_llm_ninerouter ---
    print("\n--- Test call_llm_ninerouter() ---")
    from backend.ai.llm_client import call_llm_ninerouter
    try:
        result = await call_llm_ninerouter([{"role": "user", "content": "halo naira!"}])
        print(f"reply: {result.get('reply', '')[:100]}")
        print(f"emotion: {result.get('emotion')}")
    except Exception as e:
        print(f"ERROR: {e}")

asyncio.run(main())
