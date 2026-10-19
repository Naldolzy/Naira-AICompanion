import asyncio, sys, base64, io, re
sys.path.insert(0, '.')

from PIL import Image
img = Image.new('RGB', (320, 240), color=(80, 120, 200))
buf = io.BytesIO()
img.save(buf, format='JPEG', quality=85)
img_b64 = base64.b64encode(buf.getvalue()).decode()

prompt = (
    "Kamu adalah NAIRA, AI companion yang sedang melihat kamera user. "
    "Jawab singkat dan langsung dalam Bahasa Indonesia.\n\n"
    "User bertanya: warna gambar ini apa?\nJawab singkat dan langsung."
)

async def main():
    import httpx
    print("Test /api/generate dengan /no_think + num_predict=2000...")
    try:
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post('http://localhost:11434/api/generate', json={
                'model': 'qwen3-vl:4b',
                'prompt': '/no_think\n' + prompt,
                'images': [img_b64],
                'stream': False,
                'think': False,
                'options': {'num_predict': 2000, 'temperature': 0.7}
            })
        print("Status:", r.status_code)
        data = r.json()
        resp_raw = data.get("response", "").strip()
        thinking = data.get("thinking", "")
        done = data.get("done_reason", "")
        reply = re.sub(r"<think>.*?</think>", "", resp_raw, flags=re.DOTALL).strip()
        print("done_reason:", done)
        print("thinking tokens:", len(thinking))
        print("response raw:", repr(resp_raw[:200]))
        print("reply cleaned:", repr(reply[:200]))
    except Exception as e:
        print("Exception:", e)

asyncio.run(main())
