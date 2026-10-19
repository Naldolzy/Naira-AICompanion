"""
test_f5_worker.py — Test langsung F5-TTS Worker Microservice di http://127.0.0.1:8766
"""
import time
import urllib.request
import json
from pathlib import Path

URL = "http://127.0.0.1:8766"

def test_worker():
    print(f"Menguji F5-TTS Worker di {URL} ...")
    
    # 1. Health check
    try:
        req = urllib.request.Request(f"{URL}/health")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode())
            print(f"Health Status: {data}")
            if not data.get("model_loaded"):
                print("Model belum terload di worker! Cek log f5_service.")
                return
    except Exception as e:
        print(f"Gagal konek ke F5-TTS Worker: {e}")
        print("Pastikan start-f5-worker.bat sudah dijalankan!")
        return

    # 2. Synthesize
    payload = {
        "text": "Halo! Ini adalah tes langsung dari model F5 TTS Indonesia versi kedua. Suaranya ekspresif banget kan?",
        "style": "excited",
        "speed": 0.75,
    }
    print(f"Mengirim teks: {payload['text']}")
    t0 = time.perf_counter()
    req = urllib.request.Request(
        f"{URL}/synthesize",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        wav_bytes = resp.read()
    dur = time.perf_counter() - t0

    out_file = Path("test_f5_output.wav")
    out_file.write_bytes(wav_bytes)
    print(f"✓ Berhasil! Output disimpan ke {out_file.absolute()}")
    print(f"  Durasi inferensi: {dur:.2f} detik")
    print(f"  Ukuran audio    : {len(wav_bytes)} bytes")

if __name__ == "__main__":
    test_worker()
