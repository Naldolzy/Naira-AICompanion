# Naira TTS PC Service (Pipeline TTS + RVC v2)

Service TTS & Voice Conversion lokal berkecepatan tinggi untuk PC desktop (NVIDIA RTX 5060) yang diakses Naira dari laptop via LAN.

---

## 🎙️ Arsitektur: Pipeline TTS + RVC v2

```
LAPTOP (Naira Backend)
  └─ NairaPCTTSClient ──HTTP/LAN──▶ PC (Naira TTS Service - RTX 5060)
                                       ├─ Tahap 1: Edge-TTS (id-ID-GadisNeural)
                                       │    └─ Intonasi & logat bahasa Indonesia 100% fasih
                                       └─ Tahap 2: RVC v2 (CUDA RMVPE)
                                            └─ Timbre diubah instan ke suara karakter cewek imut (.pth)
```

**Kelebihan Pipeline Ini:**
- **100% Bahasa Indonesia Alami**: Intonasi, kosa kata gaul, dan ritme dihandle oleh Edge-TTS bahasa Indonesia.
- **Karakter Cewek Imut / Anime**: RVC v2 mengubah karakter suara (timbre & pitch) menjadi imut/anime sesuai bobot model `.pth`.
- **Super Cepat di RTX 5060**: Proses konversi RVC memakan waktu < 0.8 detik per kalimat di GPU.
- **Graceful Fallback**: Jika model `.pth` belum dimasukkan, server tetap berjalan menghasilkan suara Base TTS tanpa error.

---

## 🚀 Panduan Instalasi di PC Desktop (RTX 5060)

### Prasyarat
1. PC dengan GPU NVIDIA RTX 5060 (driver NVIDIA terbaru).
2. Python 3.10 atau 3.11 64-bit terinstall di Windows.
3. PC dan laptop terhubung dalam satu jaringan Wi-Fi/LAN yang sama.

---

### Langkah 1 — Salin Folder ke PC
Salin folder `tts-pc-service/` dari laptop ke PC Anda, misalnya ke `C:\Naira-TTS-Server\`.

---

### Langkah 2 — Buat Virtual Environment
Buka PowerShell di folder `C:\Naira-TTS-Server\`:
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
```

---

### Langkah 3 — Install PyTorch dengan Akselerasi CUDA
Jalankan di PowerShell:
```powershell
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu121
```

**Verifikasi CUDA (WAJIB):**
```powershell
python -c "import torch; print('CUDA Ready:', torch.cuda.is_available(), '| GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'FAIL')"
```
*Pastikan keluar: `CUDA Ready: True` dan terdeteksi nama GPU Anda.*

---

### Langkah 4 — Install Library TTS & RVC
```powershell
pip install fastapi "uvicorn[standard]" python-multipart pydantic python-dotenv
pip install edge-tts soundfile scipy numpy
pip install rvc-python
```

---

### Langkah 5 — Unduh Bobot Model (Weights)

Ada **2 jenis bobot** yang dibutuhkan:

#### A. Bobot Inti RVC (`hubert_base.pt` dan `rmvpe.pt`)
Jalankan script downloader otomatis yang sudah tersedia di folder:
```powershell
python download_models.py
```
Script ini akan langsung mengunduh `hubert_base.pt` (~180MB) dan `rmvpe.pt` (~160MB) dari HuggingFace ke folder `voices/`.

#### B. Bobot Karakter Suara Cewek Imut (`.pth` dan opsional `.index`)
1. Buka situs komunitas RVC: **[https://weights.gg/](https://weights.gg/)** (atau HuggingFace).
2. Cari model suara karakter cewek anime / VTuber. Contoh yang sangat cocok untuk Naira:
   - **Kobo Kanaeru** (Hololive ID — sangat pas untuk sifat Naira yang gaul & ceplas-ceplos)
   - **Furina** / **Hu Tao** / **Nahida** (Genshin Impact)
   - **Anya Forger** (Spy x Family)
   - Atau model **"Cute Girl"** / **"Anime Girl"** lainnya.
3. Unduh file `.zip` nya.
4. Ekstrak dan pindahkan ke folder `voices/`:
   - Rename file model utama (`.pth`) menjadi: `voices/naira.pth`
   - Rename file index (`.index`, jika ada) menjadi: `voices/naira.index`

---

### Langkah 6 — Konfigurasi `.env`
Salin template konfigurasi:
```powershell
copy .env.example .env
notepad .env
```
Pastikan isi pengaturannya:
```ini
TTS_HOST=0.0.0.0
TTS_PORT=8765
TTS_ENGINE=tts_rvc
RVC_MODEL_PATH=voices/naira.pth
RVC_INDEX_PATH=voices/naira.index
RVC_PITCH_SHIFT=8
BASE_TTS_VOICE=id-ID-GadisNeural
```

*(Opsional tapi disarankan: atur `TTS_API_TOKEN` jika ingin memproteksi akses LAN).*

---

### Langkah 7 — Uji Coba Suara (Benchmark)
Jalankan benchmark end-to-end langsung di PC:
```powershell
python test_rvc.py
```
Script ini akan mengetes 7 variasi emosi Naira (`neutral`, `playful`, `excited`, `pouty`, dsb.) dan menyimpan hasilnya di `runtime/audio/test_*.wav`. Putar audionya untuk mendengarkan hasilnya!

---

### Langkah 8 — Buka Port Windows Firewall (Sekali Saja)
Buka PowerShell as Administrator di PC:
```powershell
New-NetFirewallRule -DisplayName "Naira TTS Service" -Direction Inbound -LocalPort 8765 -Protocol TCP -Action Allow
```

---

### Langkah 9 — Jalankan Server TTS di PC
Klik dua kali `start-tts-server.bat` atau jalankan di terminal:
```powershell
.\start-tts-server.bat
```
Server akan aktif di `http://0.0.0.0:8765`.

---

## 💻 Menghubungkan Naira Laptop ke PC

1. **Cari IP PC di LAN:**
   Di PC, buka command prompt / powershell, ketik:
   ```powershell
   ipconfig
   ```
   Catat `IPv4 Address`, misalnya `192.168.1.50`.

2. **Edit `.env` di Laptop (Folder Utama Naira):**
   ```ini
   NAIRA_TTS_ENABLED=true
   NAIRA_TTS_BASE_URL=http://192.168.1.50:8765
   NAIRA_TTS_API_TOKEN=<token_jika_diisi_di_PC>
   ```

3. **Uji dari Laptop:**
   ```powershell
   curl.exe http://192.168.1.50:8765/health
   ```

4. **Jalankan Naira di Laptop:**
   ```powershell
   .\start_naira.bat
   ```
   Naira di laptop kini otomatis mengirim teks ke RTX 5060 di PC untuk disuarakan dengan suara cewek imut & logat Indonesia natural!
