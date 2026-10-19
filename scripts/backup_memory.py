"""
scripts/backup_memory.py -- Backup & Restore Memory NAIRA AI
Menyimpan database SQLite (naira.db), user_profile.json, token VTS, dan vector_store.

Penggunaan:
  # Buat backup:
  python scripts/backup_memory.py

  # Buat backup ke nama file custom:
  python scripts/backup_memory.py --output my_backup.zip

  # Restore backup:
  python scripts/backup_memory.py --restore naira_memory_backup_20260909_120000.zip
"""

import os
import sys
import time
import zipfile
import argparse
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"

def backup_memory(output_zip: str = None) -> Path:
    """Export file-file memory ke ZIP archive."""
    if not output_zip:
        ts = time.strftime("%Y%m%d_%H%M%S")
        output_path = ROOT_DIR / f"naira_memory_backup_{ts}.zip"
    else:
        output_path = Path(output_zip)
        if not output_path.is_absolute():
            output_path = ROOT_DIR / output_path

    print(f"[*] Membuat backup memory ke: {output_path.name} ...")
    file_count = 0

    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        # 1. Database SQLite
        db_file = DATA_DIR / "naira.db"
        if db_file.exists():
            zf.write(db_file, arcname="data/naira.db")
            print(f"  [+] data/naira.db ({db_file.stat().st_size / 1024:.1f} KB)")
            file_count += 1
        else:
            print("  [-] data/naira.db tidak ditemukan (belum ada chat)")

        # 2. User Profile
        prof_file = DATA_DIR / "user_profile.json"
        if prof_file.exists():
            zf.write(prof_file, arcname="data/user_profile.json")
            print(f"  [+] data/user_profile.json")
            file_count += 1

        # 3. VTS Token
        vts_file = DATA_DIR / ".vts_token"
        if vts_file.exists():
            zf.write(vts_file, arcname="data/.vts_token")
            print(f"  [+] data/.vts_token")
            file_count += 1

        # 4. Chroma Vector Store
        vstore_dir = DATA_DIR / "vector_store"
        if vstore_dir.exists():
            for f in vstore_dir.rglob("*"):
                if f.is_file():
                    rel = f.relative_to(ROOT_DIR)
                    zf.write(f, arcname=str(rel).replace("\\", "/"))
                    file_count += 1
            print(f"  [+] data/vector_store/")

    if file_count == 0:
        print("[!] Tidak ada file memory yang ditemukan untuk di-backup.")
        output_path.unlink(missing_ok=True)
        return None

    print(f"[OK] Backup berhasil dibuat! ({output_path.stat().st_size / 1024:.1f} KB, {file_count} files)")
    return output_path


def restore_memory(zip_path_str: str) -> bool:
    """Restore memory dari file ZIP archive ke folder data/."""
    zip_path = Path(zip_path_str)
    if not zip_path.is_absolute():
        zip_path = ROOT_DIR / zip_path

    if not zip_path.exists():
        print(f"[ERROR] File backup tidak ditemukan: {zip_path}")
        return False

    print(f"[*] Melakukan restore memory dari: {zip_path.name} ...")
    restored = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        for name in zf.namelist():
            if ".." in name or name.startswith("/"):
                print(f"  [!] Skipped unsafe path: {name}")
                continue
            if not name.startswith("data/"):
                continue

            target = ROOT_DIR / name
            target.parent.mkdir(parents=True, exist_ok=True)
            zf.extract(name, str(ROOT_DIR))
            print(f"  [+] Restored: {name}")
            restored += 1

    print(f"[OK] Restore selesai! Total {restored} files berhasil dipulihkan.")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backup & Restore Memory NAIRA AI")
    parser.add_argument("--output", "-o", help="Nama file output zip untuk backup", default=None)
    parser.add_argument("--restore", "-r", help="Path file zip untuk di-restore", default=None)

    args = parser.parse_args()

    if args.restore:
        restore_memory(args.restore)
    else:
        backup_memory(args.output)
