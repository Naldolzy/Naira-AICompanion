# F5-TTS Indonesian Worker Microservice (Port 8766)

Folder ini berisi worker microservice untuk model **F5-TTS Indonesian Fine-Tune** yang dijalankan di port **8766**.

## Kenapa Menggunakan Microservice Ini? (Opsi A)
- **Bebas Konflik Dependency**: RVC (`rvc-python`) mengunci `fairseq 0.12.2` & `omegaconf 2.0.6` (hanya kompatibel di Python 3.10). F5-TTS modern membutuhkan `omegaconf >= 2.3.0`. Dengan memisahkan ke service worker, kedua model berjalan di virtual environment masing-masing tanpa ada konflik package sama sekali!
- **Model Selalu Hangat di VRAM (Real-Time)**: Model F5-TTS dimuat **SEKALI** saat startup ke RTX 5060, inferensi selesai dalam **~1.5 detik**.
- **Auto-Fix FFmpeg**: Skrip otomatis memasukkan `D:\Coding\tools\ffmpeg\bin` ke environment PATH sehingga `pydub` tidak akan mengalami `WinError 2`.

---

## Cara Menjalankan di PC

### Opsi 1: Taruh di dalam `D:\AI\F5-TTS` (Direkomendasikan)
1. Salin seluruh isi folder ini (`f5_service.py`, `start-f5-worker.bat`, dll.) ke folder `D:\AI\F5-TTS\`.
2. Klik 2x file `start-f5-worker.bat`.
3. Tunggu hingga muncul log:
   `[F5-Worker] F5-TTS Worker SIAP dalam X.X detik! Siap menerima request di port 8766.`
4. Jalankan `Naira-TTS-Server` (port 8765) seperti biasa!

### Opsi 2: Jalankan Bersama Lewat 1-Klik di Naira-TTS-Server
Di folder utama `Naira-TTS-Server`, jalankan:
`start-all-services.bat`
Skrip ini akan otomatis membuka 2 jendela konsol:
1. Jendela 1: F5-TTS Worker (Port 8766)
2. Jendela 2: Naira TTS + RVC Server (Port 8765)

---

## Verifikasi
Jalankan di terminal:
```cmd
python test_f5_worker.py
```
Akan menghasilkan file `test_f5_output.wav` dalam ~1.5 - 2 detik!
