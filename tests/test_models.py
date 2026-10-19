import httpx, asyncio, json

async def test():
    print("=== Test Chat (Edge TTS fallback) ===")
    r = await httpx.AsyncClient(timeout=30).post(
        'http://localhost:8000/api/chat',
        json={'text': 'halo! ceritain sesuatu dong'}
    )
    print(f"Status: {r.status_code}")
    if r.status_code == 200:
        d = r.json()
        print(f"Reply  : {d.get('reply','')[:100]}")
        print(f"Emotion: {d.get('emotion')}")
        print(f"Audio  : {d.get('audio_url')}")
    else:
        print(f"Error: {r.text[:200]}")

asyncio.run(test())
