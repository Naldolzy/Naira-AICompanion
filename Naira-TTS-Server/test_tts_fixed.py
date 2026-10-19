"""
test_tts.py — Script benchmark manual untuk PC.

Jalankan SEBELUM mengintegrasikan ke Naira laptop.
Hasilkan audio dan DENGARKAN setiap file untuk menilai:
  - Kejelasan bahasa Indonesia
  - Naturalness dan intonasi
  - Kualitas ekspresi / emosi
  - Latency (waktu generasi)
  - Apakah ada artefak, suara robotik, atau accent asing

JANGAN menandai engine sebagai "mendukung bahasa Indonesia" hanya karena
file audio berhasil dibuat. Dengarkan sendiri dan nilai hasilnya.
"""

import time
import sys
from pathlib import Path

# ─────────────────────────────────────────────
# Cek CUDA terlebih dahulu
# ─────────────────────────────────────────────
try:
    import torch
    cuda_ok = torch.cuda.is_available()
    print(f"PyTorch: {torch.__version__}")
    print(f"CUDA available: {cuda_ok}")
    if cuda_ok:
        print(f"GPU: {torch.cuda.get_device_name(0)}")
        mem = torch.cuda.get_device_properties(0).total_memory / 1024**3
        print(f"VRAM: {mem:.1f} GB")
    else:
        print("PERINGATAN: CUDA tidak tersedia. Synthesis akan SANGAT lambat di CPU.")
        print("Perbaiki instalasi PyTorch/GPU sebelum melanjutkan.")
        print("Referensi: https://pytorch.org/get-started/locally/")
        sys.exit(1)
except ImportError:
    print("ERROR: PyTorch tidak terinstal.")
    print("Instal dulu: pip install torch --index-url https://download.pytorch.org/whl/cu121")
    sys.exit(1)

# ─────────────────────────────────────────────
# Kalimat benchmark Bahasa Indonesia
# ─────────────────────────────────────────────
BENCHMARK_LINES = [
    ("neutral",      "Hai, aku Naira. Hari ini kamu mau ngapain?"),
    ("playful",      "Hehe, kamu yakin banget bisa menang?"),
    ("surprised",    "HAH?! Lah, kok bisa begitu?!"),
    ("excited",      "WAAAAH, KEREN BANGET! Coba lagi, coba lagi!"),
    ("laughing",     "WKWKWKWK! Ya ampun, kamu ngapain coba?!"),
    ("mock_annoyed", "Ih! Curang banget sih kamu!"),
    ("gentle",       "Tenang aja, aku temenin di sini, ya."),
    ("sarcastic",    "Oke, let's go! Kita coba sekali lagi."),
    ("neutral",      "Kita mulai jam tujuh lewat tiga puluh, lalu tunggu dua puluh lima menit."),
    ("playful",      "Tadi aku kira semuanya bakal berjalan lancar, eh ternyata malah muncul masalah baru."),
]

# ─────────────────────────────────────────────
# Load Chatterbox
# ─────────────────────────────────────────────
print("\nLoading Chatterbox TTS...")
print("(Model akan diunduh pertama kali — bisa butuh waktu beberapa menit)")
print("Referensi API: https://github.com/resemble-ai/chatterbox")

try:
    # === VERIFIKASI API ===
    # Cek README di versi terinstal untuk import yang benar.
    # Varian standar: chatterbox.tts.ChatterboxTTS
    # Varian multilingual: chatterbox.mtl_tts.ChatterboxMultilingualTTS
    # Kode di bawah memakai varian standar.

    try:
        import perth as _p
        if not callable(getattr(_p, "PerthImplicitWatermarker", None)):
            class _N:
                def apply_watermark(self, wav, **kw): return wav
            _p.PerthImplicitWatermarker = _N
    except Exception:
        pass

    from chatterbox.tts import ChatterboxTTS
    model = ChatterboxTTS.from_pretrained(device="cuda")
    sr = getattr(model, "sr", 22050)
    print(f"Model loaded! sr={sr}")

except ImportError as e:
    print(f"ERROR: Chatterbox tidak terinstal atau import gagal: {e}")
    print("Instal dengan: pip install chatterbox-tts")
    print("Kemudian jalankan script ini lagi.")
    sys.exit(1)
except Exception as e:
    print(f"ERROR saat load model: {e}")
    import traceback; traceback.print_exc()
    sys.exit(1)

# ─────────────────────────────────────────────
# Benchmark
# ─────────────────────────────────────────────
out_dir = Path("benchmark_audio")
out_dir.mkdir(exist_ok=True)

print(f"\nMulai benchmark — {len(BENCHMARK_LINES)} kalimat")
print(f"Output: {out_dir.resolve()}")
print("-" * 60)

results = []
for i, (style, text) in enumerate(BENCHMARK_LINES, 1):
    print(f"\n[{i}/{len(BENCHMARK_LINES)}] style={style}")
    print(f"  Teks: {text}")

    t0 = time.perf_counter()
    try:
        # Exaggeration berdasarkan style (eksplorasi saja)
        exag = {
            "neutral": 0.3, "gentle": 0.35, "playful": 0.65,
            "excited": 0.85, "surprised": 0.75, "laughing": 0.80,
            "mock_annoyed": 0.60, "sarcastic": 0.55,
        }.get(style, 0.4)

        wav = model.generate(text, exaggeration=exag, cfg_weight=0.5)
        elapsed = time.perf_counter() - t0

        out_file = out_dir / f"{i:02d}_{style}.wav"
        import soundfile as sf

        if isinstance(wav, tuple):
            wav_tensor, wav_sr = wav
        else:
            wav_tensor = wav
            wav_sr = sr

        # SoundFile writes WAV directly and avoids TorchAudio/TorchCodec dependency.
        audio = wav_tensor.detach().float().cpu().squeeze().numpy()
        sf.write(str(out_file), audio, int(wav_sr), subtype="PCM_16")
        size_kb = out_file.stat().st_size // 1024
        print(f"  ✓ Disimpan: {out_file.name} ({size_kb} KB) | {elapsed:.2f}s")
        results.append((i, style, "OK", elapsed, str(out_file)))

    except Exception as e:
        elapsed = time.perf_counter() - t0
        print(f"  ✗ GAGAL ({elapsed:.2f}s): {e}")
        results.append((i, style, f"GAGAL: {e}", elapsed, ""))

print("\n" + "=" * 60)
print("HASIL BENCHMARK:")
print("=" * 60)
for i, style, status, elapsed, path in results:
    mark = "✓" if status == "OK" else "✗"
    print(f"  {mark} [{i:02d}] {style:<14} {elapsed:6.2f}s  {status}")

print(f"\nFile audio tersimpan di: {out_dir.resolve()}")
print("\nLANGKAH BERIKUTNYA:")
print("  1. Buka folder benchmark_audio/ dan dengarkan setiap file.")
print("  2. Nilai: kejelasan bahasa Indonesia, intonasi, naturalness, latency.")
print("  3. JANGAN lanjut ke produksi jika kualitas tidak memuaskan.")
print("  4. Catat hasil di docs/TTS_BENCHMARK_RESULTS.md untuk referensi.")
print("\nJika kualitas buruk:")
print("  - Coba Chatterbox Multilingual V3 (ganti import ke chatterbox.mtl_tts)")
print("  - Atau pertahankan Edge TTS sebagai fallback")
print("  - Adapter HTTP service sudah dibuat — engine bisa diganti tanpa ubah kontrak API")
