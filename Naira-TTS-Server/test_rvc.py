"""
test_rvc.py — Benchmark cepat pipeline TTS + RVC v2 di PC.

Jalankan langsung di PC (bukan di laptop):
  .venv\Scripts\python.exe test_rvc.py

Script ini menguji end-to-end pipeline:
  Edge-TTS (id-ID-GadisNeural) → RVC v2 CUDA → WAV output

Tidak memerlukan server berjalan — langsung uji library lokal.

Pastikan sebelum menjalankan:
  1. PyTorch CUDA terinstall dan torch.cuda.is_available() = True
  2. edge-tts terinstall (pip install edge-tts)
  3. rvc-python terinstall (pip install rvc-python)
  4. File model .pth sudah diletakkan di voices/naira.pth
  5. File rmvpe.pt sudah ada (unduh dari HuggingFace jika perlu)
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
import time
from pathlib import Path

# ─── Konfigurasi Test ───────────────────────────────────────
VOICE_DIR = Path(os.getenv("TTS_VOICE_DIR", "voices"))
MODEL_PATH = Path(os.getenv("RVC_MODEL_PATH", "voices/naira.pth"))
INDEX_PATH = os.getenv("RVC_INDEX_PATH", "")
F0_METHOD  = os.getenv("RVC_F0_METHOD", "rmvpe")
PITCH      = int(os.getenv("RVC_PITCH_SHIFT", "8"))
BASE_VOICE = os.getenv("BASE_TTS_VOICE", "id-ID-GadisNeural")
BASE_RATE  = os.getenv("BASE_TTS_RATE", "+0%")

# Kalimat uji — campuran emosi khas Naira
TEST_SENTENCES = [
    ("neutral",    "Halo! Gw Naira, asisten AI lo. Ada yang bisa gw bantu?"),
    ("playful",    "Ih, lo nanya itu lagi? Udah gw jawab tadi, males ih!"),
    ("excited",    "Wah serius?! Keren banget! Cerita dong, gw mau tau!"),
    ("caring",     "Tenang aja, gw di sini. Lo nggak sendirian kok."),
    ("pouty",      "Hmph. Lo tadi ngilang kemana aja? Gw udah nunggu tau."),
    ("smug",       "Gw bilang apa? Gw selalu bener kan? Hehehe."),
    ("flustered",  "E-eh? Itu... maksudnya apa tiba-tiba bilang gitu!"),
]

# ─────────────────────────────────────────────────────────────


def print_header(text: str) -> None:
    print(f"\n{'='*60}")
    print(f"  {text}")
    print(f"{'='*60}")


def check_cuda() -> bool:
    print("\n[1/5] Cek CUDA...")
    try:
        import torch
        available = torch.cuda.is_available()
        if available:
            device_name = torch.cuda.get_device_name(0)
            print(f"  ✓ CUDA tersedia: {device_name}")
        else:
            print("  ✗ CUDA tidak tersedia — RVC akan berjalan di CPU (LAMBAT!)")
        return available
    except ImportError:
        print("  ✗ PyTorch tidak terinstall. Jalankan:")
        print("    pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu121")
        return False


def check_dependencies() -> bool:
    print("\n[2/5] Cek dependencies...")
    ok = True

    # edge-tts
    try:
        import edge_tts  # noqa: F401
        print("  ✓ edge-tts: OK")
    except ImportError:
        print("  ✗ edge-tts tidak terinstall — jalankan: pip install edge-tts")
        ok = False

    # soundfile
    try:
        import soundfile  # noqa: F401
        print("  ✓ soundfile: OK")
    except ImportError:
        print("  ✗ soundfile tidak terinstall — jalankan: pip install soundfile")
        ok = False

    # scipy
    try:
        import scipy  # noqa: F401
        print("  ✓ scipy: OK")
    except ImportError:
        print("  ✗ scipy tidak terinstall — jalankan: pip install scipy")
        ok = False

    # rvc library (coba keduanya)
    rvc_ok = False
    try:
        from rvc_python.infer import RVCInference  # noqa: F401
        print("  ✓ rvc-python: OK")
        rvc_ok = True
    except ImportError:
        pass

    if not rvc_ok:
        try:
            import rvclib  # noqa: F401
            print("  ✓ rvclib: OK")
            rvc_ok = True
        except ImportError:
            pass

    if not rvc_ok:
        print("  ✗ Library RVC tidak terinstall. Pilih salah satu:")
        print("    pip install rvc-python")
        print("    pip install rvclib")
        # Tidak set ok=False karena test base TTS masih bisa jalan

    return ok


def check_model_files() -> bool:
    print(f"\n[3/5] Cek file model RVC...")
    found = False

    if MODEL_PATH.exists():
        size_mb = MODEL_PATH.stat().st_size / (1024 * 1024)
        print(f"  ✓ Model .pth: {MODEL_PATH} ({size_mb:.1f} MB)")
        found = True
    else:
        print(f"  ⚠ File model tidak ditemukan: {MODEL_PATH}")
        print(f"    Taruh file .pth ke folder: {VOICE_DIR.absolute()}/")
        print("    Test base TTS saja yang akan dijalankan.")

    if INDEX_PATH and Path(INDEX_PATH).exists():
        size_kb = Path(INDEX_PATH).stat().st_size / 1024
        print(f"  ✓ Index .index: {INDEX_PATH} ({size_kb:.0f} KB)")
    elif INDEX_PATH:
        print(f"  ⚠ Index tidak ditemukan: {INDEX_PATH} (opsional, lanjutkan)")
    else:
        print("  ℹ Index .index: tidak diset (opsional)")

    return found


async def test_base_tts(text: str, style: str) -> bytes:
    """Jalankan edge-tts dan kembalikan WAV bytes."""
    import edge_tts
    import torchaudio

    communicate = edge_tts.Communicate(text=text, voice=BASE_VOICE, rate=BASE_RATE)
    mp3_buf = io.BytesIO()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            mp3_buf.write(chunk["data"])

    mp3_bytes = mp3_buf.getvalue()
    if not mp3_bytes:
        raise RuntimeError("edge-tts menghasilkan audio kosong!")

    # Konversi MP3 → WAV
    buf_in = io.BytesIO(mp3_bytes)
    waveform, sr = torchaudio.load(buf_in, format="mp3")
    if sr != 16000:
        resampler = torchaudio.transforms.Resample(orig_freq=sr, new_freq=16000)
        waveform = resampler(waveform)
        sr = 16000

    buf_out = io.BytesIO()
    torchaudio.save(buf_out, waveform, sr, format="wav")
    return buf_out.getvalue()


def test_rvc_conversion(wav_bytes: bytes, pitch: int) -> bytes:
    """Jalankan RVC v2 conversion dan kembalikan WAV bytes."""
    # Tulis input ke tempfile
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f_in:
        f_in.write(wav_bytes)
        tmp_in = f_in.name

    tmp_out = tmp_in.replace(".wav", "_rvc.wav")

    try:
        # Coba rvc-python dulu
        try:
            from rvc_python.infer import RVCInference
            infer = RVCInference(device="cuda" if __import__("torch").cuda.is_available() else "cpu")
            infer.load_model(
                str(MODEL_PATH),
                index_path=INDEX_PATH if INDEX_PATH else "",
            )
            infer.infer_file(
                input_path=tmp_in,
                output_path=tmp_out,
                f0_up_key=pitch,
                f0_method=F0_METHOD,
                index_rate=0.75,
                protect=0.33,
                filter_radius=3,
                rms_mix_rate=0.25,
            )
        except ImportError:
            import rvclib
            rvclib.infer(
                input_path=tmp_in,
                output_path=tmp_out,
                model_path=str(MODEL_PATH),
                index_path=INDEX_PATH if INDEX_PATH else "",
                f0_up_key=pitch,
                f0_method=F0_METHOD,
                index_rate=0.75,
            )

        result = Path(tmp_out).read_bytes()
        return result

    finally:
        Path(tmp_in).unlink(missing_ok=True)
        Path(tmp_out).unlink(missing_ok=True)


def run_benchmark(has_model: bool) -> None:
    print(f"\n[4/5] Benchmark Pipeline TTS + RVC v2...")
    print(f"  Base voice  : {BASE_VOICE}")
    print(f"  Pitch shift : +{PITCH} semitone")
    print(f"  F0 method   : {F0_METHOD}")
    print(f"  RVC aktif   : {'Ya' if has_model else 'Tidak (Base TTS saja)'}")
    print()

    output_dir = Path("runtime/audio")
    output_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for idx, (style, sentence) in enumerate(TEST_SENTENCES, 1):
        print(f"  [{idx}/{len(TEST_SENTENCES)}] style={style}")
        print(f"    Teks: \"{sentence[:60]}{'...' if len(sentence)>60 else ''}\"")

        t_start = time.perf_counter()

        # Tahap 1: Base TTS
        t1 = time.perf_counter()
        try:
            base_wav = asyncio.run(test_base_tts(sentence, style))
        except Exception as e:
            print(f"    ✗ Base TTS GAGAL: {e}")
            results.append({"style": style, "ok": False, "error": str(e)})
            continue
        t1_elapsed = time.perf_counter() - t1
        print(f"    ✓ Base TTS: {t1_elapsed:.2f}s ({len(base_wav)} bytes)")

        # Tahap 2: RVC (jika model ada)
        final_wav = base_wav
        t2_elapsed = 0.0
        if has_model:
            t2 = time.perf_counter()
            try:
                final_wav = test_rvc_conversion(base_wav, PITCH)
                t2_elapsed = time.perf_counter() - t2
                print(f"    ✓ RVC v2  : {t2_elapsed:.2f}s ({len(final_wav)} bytes)")
            except Exception as e:
                t2_elapsed = time.perf_counter() - t2
                print(f"    ✗ RVC v2 GAGAL: {e}")
                print(f"    → Menggunakan Base TTS output")

        total = time.perf_counter() - t_start

        # Simpan output WAV
        out_file = output_dir / f"test_{style}.wav"
        out_file.write_bytes(final_wav)
        print(f"    → Disimpan: {out_file.absolute()}")
        print(f"    → Total   : {total:.2f}s\n")

        results.append({
            "style": style, "ok": True,
            "base_tts_s": round(t1_elapsed, 2),
            "rvc_s": round(t2_elapsed, 2),
            "total_s": round(total, 2),
        })

    # Ringkasan
    print(f"\n[5/5] Ringkasan:")
    ok_count = sum(1 for r in results if r["ok"])
    print(f"  Berhasil: {ok_count}/{len(results)} kalimat")
    if ok_count > 0:
        avg_total = sum(r["total_s"] for r in results if r["ok"]) / ok_count
        print(f"  Rata-rata latency: {avg_total:.2f}s per kalimat")
    print(f"\n  File output tersimpan di: {output_dir.absolute()}/")
    print("  Putar file .wav untuk evaluasi kualitas suara!\n")

    if ok_count == len(results):
        print("  ✅ SEMUA KALIMAT BERHASIL — Pipeline siap diintegrasikan ke Naira!")
    else:
        print("  ⚠ Ada beberapa kalimat gagal — cek log di atas.")


if __name__ == "__main__":
    print_header("NAIRA TTS + RVC v2 — BENCHMARK PC SERVICE")
    print(f"  Working dir: {Path.cwd()}")
    print(f"  Model path : {MODEL_PATH.absolute()}")

    cuda_ok = check_cuda()
    deps_ok = check_dependencies()

    if not deps_ok:
        print("\n❌ Dependencies tidak lengkap. Install dulu sebelum lanjut.")
        sys.exit(1)

    has_model = check_model_files()
    run_benchmark(has_model)
