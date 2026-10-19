r"""
download_models.py — Script otomatis untuk mengunduh bobot dasar RVC v2
(hubert_base.pt dan rmvpe.pt) ke folder voices/ atau assets/.

Jalankan di PC:
  .venv\Scripts\python.exe download_models.py
"""

import os
import sys
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
VOICE_DIR = BASE_DIR / "voices"
ASSETS_DIR = BASE_DIR / "assets"

MODELS = [
    {
        "name": "hubert_base.pt",
        "url": "https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/hubert_base.pt",
        "destinations": [
            VOICE_DIR / "hubert_base.pt",
            ASSETS_DIR / "hubert" / "hubert_base.pt",
        ],
        "desc": "HuBERT Base (Feature Extractor RVC)",
    },
    {
        "name": "rmvpe.pt",
        "url": "https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/rmvpe.pt",
        "destinations": [
            VOICE_DIR / "rmvpe.pt",
            ASSETS_DIR / "rmvpe" / "rmvpe.pt",
        ],
        "desc": "RMVPE (Robust Vocal Pitch Estimator)",
    },
]


def download_with_progress(url: str, dest_path: Path, desc: str) -> bool:
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    if dest_path.exists() and dest_path.stat().st_size > 10 * 1024 * 1024:
        size_mb = dest_path.stat().st_size / (1024 * 1024)
        print(f"  ✓ {dest_path.name} sudah ada ({size_mb:.1f} MB) — Lewati.")
        return True

    print(f"\n[Unduh] {desc}...")
    print(f"  URL : {url}")
    print(f"  Tujuan : {dest_path}")

    try:
        def reporthook(block_num, block_size, total_size):
            downloaded = block_num * block_size
            if total_size > 0:
                percent = min(100.0, downloaded * 100.0 / total_size)
                mb_down = downloaded / (1024 * 1024)
                mb_total = total_size / (1024 * 1024)
                sys.stdout.write(f"\r  Progress: [{percent:5.1f}%] {mb_down:.1f} MB / {mb_total:.1f} MB")
                sys.stdout.flush()

        temp_dest = dest_path.with_suffix(".tmp")
        urllib.request.urlretrieve(url, temp_dest, reporthook=reporthook)
        print()  # newline after progress

        # Rename temp file to final destination
        if temp_dest.exists():
            if dest_path.exists():
                dest_path.unlink()
            temp_dest.rename(dest_path)

        size_mb = dest_path.stat().st_size / (1024 * 1024)
        print(f"  ✓ Berhasil disimpan: {dest_path.name} ({size_mb:.1f} MB)")
        return True
    except Exception as e:
        print(f"\n  ✗ Gagal mengunduh {dest_path.name}: {e}")
        return False


def main():
    print("=" * 60)
    print("  Naira TTS Service — Pengunduh Bobot Dasar RVC v2")
    print("=" * 60)
    print("Script ini mengunduh hubert_base.pt dan rmvpe.pt dari HuggingFace.\n")

    VOICE_DIR.mkdir(parents=True, exist_ok=True)

    all_ok = True
    for m in MODELS:
        primary_dest = m["destinations"][0]
        ok = download_with_progress(m["url"], primary_dest, m["desc"])
        if not ok:
            all_ok = False
            continue

        # Buat symlink / hardlink / copy ke assets/ jika diperlukan oleh struktur RVC standar
        for secondary_dest in m["destinations"][1:]:
            secondary_dest.parent.mkdir(parents=True, exist_ok=True)
            if not secondary_dest.exists():
                try:
                    import shutil
                    shutil.copyfile(primary_dest, secondary_dest)
                    print(f"  ✓ Duplikasi ke struktur aset: {secondary_dest}")
                except Exception:
                    pass

    print("\n" + "=" * 60)
    if all_ok:
        print("✓ SEMUA BOBOT DASAR RVC BERHASIL DISIAPKAN!")
        print("\nLangkah selanjutnya:")
        print("1. Unduh bobot suara karakter cewek imut (.pth & .index) dari:")
        print("   https://weights.gg/ (misal: Kobo Kanaeru, Furina, Anya, dsb.)")
        print(f"2. Simpan file model ke: {VOICE_DIR.resolve()}\\naira.pth")
        print(f"3. Simpan file index ke: {VOICE_DIR.resolve()}\\naira.index (opsional)")
        print("4. Jalankan pengujian: python test_rvc.py")
    else:
        print("⚠ Beberapa file gagal diunduh. Coba periksa koneksi internet Anda.")
    print("=" * 60)


if __name__ == "__main__":
    main()
