"""
conftest.py — Konfigurasi pytest untuk NAIRA AI
Menambahkan root proyek ke Python path agar import 'backend' bisa bekerja
"""
import sys
from pathlib import Path

# Tambah root proyek ke sys.path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
