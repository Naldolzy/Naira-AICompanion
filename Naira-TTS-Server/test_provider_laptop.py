"""
test_provider_laptop.py — Verifikasi bahwa RvcTtsProvider di Naira-TTS-Server
berfungsi dengan baik, mengenali F5 worker config, dan dapat fallback ke Edge-TTS.
"""
import sys
from pathlib import Path

# Tambahkan Naira-TTS-Server ke sys.path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

def test_provider():
    print("==================================================")
    print(" Test RvcTtsProvider (Worker Config & Fallback)")
    print("==================================================")

    from app.providers.rvc_provider import RvcTtsProvider

    prov = RvcTtsProvider(
        device="cpu",
        voice_dir=BASE_DIR / "voices",
        output_dir=BASE_DIR / "runtime" / "audio",
    )

    print("1. Calling load_model()...")
    prov.load_model()

    print("2. Checking health()...")
    h = prov.health()
    print(f"Health: {h}")

    assert h["base_engine"] == "f5"
    assert "f5_worker_url" in h
    print(f"  [OK] F5 Worker URL: {h['f5_worker_url']}")
    print(f"  [OK] F5 Worker Active: {h['f5_worker_active']}")

    print("3. Testing synthesize() with F5 worker offline (should fallback to Edge-TTS)...")
    text = "Halo! Ini adalah tes suara Naira."
    wav_bytes = prov.synthesize(text, voice_id="naira", style="playful")

    assert len(wav_bytes) > 0, "Audio bytes should not be empty"
    assert wav_bytes.startswith(b"RIFF"), "Output should be valid WAV"
    print(f"  [OK] Synthesize sukses! Ukuran audio: {len(wav_bytes)} bytes")

    out_file = BASE_DIR / "runtime" / "audio" / "test_fallback_output.wav"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_bytes(wav_bytes)
    print(f"  [OK] File tersimpan di: {out_file}")
    print("\n[ALL TESTS PASSED] Provider siap digunakan di PC!")

if __name__ == "__main__":
    test_provider()
