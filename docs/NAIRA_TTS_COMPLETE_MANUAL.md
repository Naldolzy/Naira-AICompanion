# Naira TTS --- Complete Installation & Implementation Manual

Panduan terpadu untuk memasang TTS di PC Windows, menghubungkannya ke
laptop melalui LAN, dan menginstruksikan Antigravity Agent
mengintegrasikan TTS tanpa mengubah LLM cloud melalui 9Router.

## Bagian I --- Instalasi PC dan koneksi LAN

# Naira TTS --- Panduan Instalasi PC + Integrasi Laptop

**Tujuan:** memasang layanan text-to-speech (TTS) lokal di PC Windows,
lalu menghubungkan aplikasi Naira di laptop melalui router rumah.

**Arsitektur wajib** - LLM tetap cloud melalui integrasi 9Router yang
sudah ada. - Laptop tetap menjadi tempat source code utama Naira. - PC
hanya menjalankan service TTS lokal dan menyimpan model/voice assets. -
Jangan mengubah provider LLM, API key, prompt, memory, personality,
emotion pipeline, VTube Studio, atau fitur lain yang tidak perlu
diubah. - TTS hanya bisa diakses dari jaringan lokal tepercaya; jangan
port-forward ke internet.

> **Catatan penting tentang bahasa Indonesia:** Chatterbox adalah
> kandidat awal, bukan jaminan suara Indonesia yang natural. Dokumentasi
> resmi Chatterbox Multilingual V3 mencantumkan 23 bahasa, tetapi bahasa
> Indonesia tidak termasuk daftar yang dipublikasikan. Chatterbox Turbo
> mendukung tag seperti `[laugh]`, tetapi model Turbo terutama ditujukan
> untuk bahasa Inggris. Karena itu, lakukan benchmark audio Indonesia
> sebelum memutuskan bahwa Chatterbox cocok untuk produksi. Jika
> hasilnya buruk, pertahankan API/adapter dan evaluasi model lain,
> jangan mengklaim bahasa Indonesia sudah didukung.

Referensi resmi: - Chatterbox:
https://github.com/resemble-ai/chatterbox - PyTorch installer:
https://pytorch.org/get-started/locally/ - PyTorch previous versions:
https://pytorch.org/get-started/previous-versions/

------------------------------------------------------------------------

## 0. Sebelum mulai

### Perangkat yang dituju

PC: - Windows 10/11 - NVIDIA RTX 5060 8 GB VRAM - RAM 12 GB - Digunakan
untuk gaming juga

Laptop: - Windows - Menjalankan source code Naira - Terhubung ke router
yang sama dengan PC

### Siapkan dulu

1.  Pastikan PC dan laptop tersambung ke jaringan rumah yang sama.
2.  Pastikan PC memakai driver NVIDIA yang berjalan normal.
3.  Siapkan ruang disk kosong untuk Python environment, dependensi, dan
    model. Model dapat diunduh beberapa GB; sediakan ruang ekstra.
4.  Jangan mulai dari project utama Naira. Service TTS dibuat terpisah
    agar mudah dihentikan dan di-debug.
5.  Jangan memasukkan API key 9Router ke PC TTS.

------------------------------------------------------------------------

## 1. Periksa GPU dan Python di PC

Buka **PowerShell** di PC.

Jalankan:

``` powershell
nvidia-smi
```

Pastikan RTX 5060 muncul dan driver tidak menunjukkan error. Catat versi
driver dan pemakaian VRAM.

Periksa Python:

``` powershell
py -0p
python --version
```

Gunakan Python 3.11 64-bit untuk jalur instalasi awal, karena
dokumentasi Chatterbox menyebut Python 3.11 sebagai versi yang digunakan
saat pengembangan/pengujian. Jika Python 3.11 belum ada, pasang dari
situs resmi Python:
https://www.python.org/downloads/release/python-3119/ atau gunakan rilis
3.11 terbaru yang tersedia. Saat memasang, aktifkan opsi Python Launcher
bila tersedia.

Tutup dan buka ulang PowerShell setelah instalasi, lalu verifikasi:

``` powershell
py -3.11 --version
```

Jika perintah ini tidak ditemukan, perbaiki instalasi Python/launcher
sebelum lanjut.

------------------------------------------------------------------------

## 2. Buat folder service TTS yang terpisah

Di PowerShell:

``` powershell
New-Item -ItemType Directory -Force C:\Naira-TTS-Server
Set-Location C:\Naira-TTS-Server
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
```

Jika PowerShell memblokir aktivasi virtual environment, jangan mengubah
policy global secara permanen. Jalankan venv Python langsung tanpa
aktivasi:

``` powershell
.\.venv\Scripts\python.exe -m pip --version
```

Untuk perintah instalasi selanjutnya, boleh gunakan
`.\.venv\Scripts\python.exe -m pip ...` sebagai pengganti
`python -m pip ...`.

------------------------------------------------------------------------

## 3. Pasang PyTorch dengan CUDA

Jangan menganggap memasang CUDA Toolkit terpisah selalu diperlukan.
Paket PyTorch Windows dari kanal resminya biasanya membawa runtime CUDA
yang sesuai; driver NVIDIA tetap harus terpasang.

Buka https://pytorch.org/get-started/locally/ dan pilih: - OS: Windows -
Package: Pip - Language: Python - Compute Platform: versi CUDA yang
ditawarkan oleh installer resmi saat itu

Salin perintah yang dihasilkan situs ke PowerShell setelah virtual
environment aktif. Jangan salin perintah dari tutorial lama jika
selector resmi menawarkan versi berbeda.

Setelah instalasi, verifikasi GPU:

``` powershell
python -c "import torch; print('torch:', torch.__version__); print('cuda available:', torch.cuda.is_available()); print('torch cuda:', torch.version.cuda); print('gpu:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CUDA NOT AVAILABLE')"
```

**Syarat sebelum lanjut:** `cuda available: True` dan nama GPU tampil.
Jika `False`, jangan lanjut memasang model dulu. Periksa driver,
interpreter yang aktif, dan perintah instalasi PyTorch.

Referensi resmi: https://pytorch.org/get-started/locally/

------------------------------------------------------------------------

## 4. Instal Chatterbox sebagai kandidat pertama

Di virtual environment yang sama:

``` powershell
python -m pip install chatterbox-tts
```

Instalasi bisa memerlukan waktu dan mengunduh banyak dependensi. Jangan
menjalankan instalasi ini di Python global atau di folder project utama
Naira.

Setelah selesai, cek apakah paket dapat diimpor:

``` powershell
python -c "from chatterbox.mtl_tts import ChatterboxMultilingualTTS; print('Chatterbox multilingual import OK')"
```

Jika gagal, simpan seluruh traceback untuk diagnosis. Jangan memperbaiki
error dengan menginstal banyak versi paket acak; versi dependency dapat
saling bertentangan.

### Pilih model dengan benar

-   **Chatterbox Multilingual V3:** model multilingual general-purpose,
    tetapi bahasa Indonesia tidak tercantum pada daftar bahasa resmi
    yang dipublikasikan. Tetap boleh diuji sebagai eksperimen, bukan
    diasumsikan mendukung bahasa Indonesia.
-   **Chatterbox Turbo:** lebih ringan dan mendukung paralinguistic tags
    seperti `[laugh]`, tetapi dokumentasi menyebutnya sebagai model
    berorientasi bahasa Inggris. Jangan menjadikannya default untuk
    Bahasa Indonesia tanpa tes.
-   **Chatterbox standar:** juga terutama berorientasi bahasa Inggris.

Referensi dan contoh API resmi:
https://github.com/resemble-ai/chatterbox

**Penting:** jangan menganggap tag `[laugh]` atau parameter ekspresi
bekerja sama di semua varian. API setiap varian berbeda. Agent harus
mengikuti dokumentasi varian yang benar-benar dipilih.

------------------------------------------------------------------------

## 5. Uji model secara terpisah sebelum membuat server

Buat file `C:\Naira-TTS-Server\test_tts.py`:

``` python
import torch
import torchaudio as ta
from chatterbox.mtl_tts import ChatterboxMultilingualTTS

if not torch.cuda.is_available():
    raise RuntimeError("CUDA tidak tersedia. Perbaiki instalasi PyTorch/GPU terlebih dahulu.")

print("Loading Chatterbox Multilingual V3...")
model = ChatterboxMultilingualTTS.from_pretrained(
    device="cuda",
    t3_model="v3",
)

text = "Hai, aku Naira. Hehe, kamu yakin banget bisa menang? Wah, keren banget!"

# Sengaja tidak memasukkan language_id='id':
# jangan mengarang ID bahasa yang tidak didukung resmi oleh model.
# Ini hanya uji eksplorasi, bukan bukti dukungan bahasa Indonesia.
wav = model.generate(text)
ta.save("test-naira.wav", wav, model.sr)
print("Audio tersimpan sebagai test-naira.wav. Dengarkan dan nilai pelafalannya.")
```

Jalankan:

``` powershell
python .\test_tts.py
```

Catatan: - Ini contoh eksplorasi berdasarkan API multilingual yang
didokumentasikan. Jika API paket terpasang berbeda, ikuti README/model
API yang sesuai dengan versi yang terinstal. - Model mungkin mengunduh
checkpoint saat pertama kali dijalankan. - Jika terjadi out-of-memory,
catat traceback dan pemakaian VRAM; jangan langsung mengaktifkan model
besar lain. - Dengarkan audio dan evaluasi pelafalan Bahasa Indonesia.
Jangan melanjutkan ke produksi hanya karena file audio berhasil
dibuat. - Jika model tidak dapat menghasilkan hasil yang dapat diterima,
dokumentasikan hasilnya dan pertahankan service API independen dari
engine supaya model dapat diganti.

### Teks benchmark Naira

Uji seluruh kalimat berikut dengan voice profile yang sama: 1.
`Hai, aku Naira. Hari ini kamu mau ngapain?` 2.
`Hehe, kamu yakin banget bisa menang?` 3. `HAH?! Lah, kok bisa begitu?!`
4. `WAAAAH, KEREN BANGET! Coba lagi, coba lagi!` 5.
`WKWKWKWK! Ya ampun, kamu ngapain coba?!` 6.
`Ih! Curang banget sih kamu!` 7. `Tenang aja, aku temenin di sini, ya.`
8. `Oke, let's go! Kita coba sekali lagi.`

Nilai: kejelasan bahasa Indonesia, aksen, naturalness, konsistensi
suara, intonasi, latency, dan apakah tertawa benar-benar terdengar
natural.

------------------------------------------------------------------------

## 6. Implementasikan service HTTP

Setelah engine berhasil diuji secara manual, buat service FastAPI
terpisah. Instal:

``` powershell
python -m pip install fastapi "uvicorn[standard]" python-multipart
```

Gunakan spesifikasi API di dokumen utama
`NAIRA_TTS_REMOTE_IMPLEMENTATION.md`. Minimal endpoint: -
`GET /health` - `GET /v1/voices` - `POST /v1/tts`

Saran request:

``` json
{
  "text": "HAH?! Lah, kok bisa begitu?!",
  "voice_id": "naira_original",
  "style": "surprised",
  "format": "wav"
}
```

Server harus: - Memuat model satu kali saat startup jika memungkinkan. -
Membatasi satu generasi sekaligus pada awalnya. - Memvalidasi input dan
membatasi panjang teks. - Mengembalikan audio WAV, bukan base64, kecuali
aplikasi yang ada mensyaratkan format lain. - Tidak mengirim traceback
ke client. - Tidak mengklaim gaya `surprised`, `laughing`, atau `cute`
didukung jika engine tidak punya mekanisme yang benar untuk itu. -
Menyimpan voice assets di PC dan hanya memakai sampel suara yang
pengguna berhak gunakan. - Menyediakan startup script dan petunjuk
berhenti yang jelas.

**Jangan membuat implementasi engine hanya berdasarkan contoh API di
dokumen ini.** Periksa API paket yang terinstal dan gunakan signature
metode yang benar.

------------------------------------------------------------------------

## 7. Cari IP LAN PC

Di PowerShell PC:

``` powershell
ipconfig
```

Cari adapter jaringan yang aktif, lalu catat `IPv4 Address`, misalnya
`192.168.1.50`. Angka ini hanya contoh; gunakan IP PC yang sebenarnya.
Jika memungkinkan, buat DHCP reservation pada router agar IP PC tidak
sering berubah.

Jalankan server dengan bind LAN, contohnya:

``` powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Perintah ini mengasumsikan modul `app.main:app` memang sesuai dengan
struktur file yang dibuat. Agent harus menyesuaikannya dengan file
sebenarnya.

Tes di PC:

``` powershell
curl.exe http://127.0.0.1:8000/health
```

Lalu tes di laptop (ganti IP contoh dengan IP PC):

``` powershell
curl.exe http://192.168.1.50:8000/health
```

Jangan lanjut ke integrasi Naira sebelum kedua tes ini berhasil.

------------------------------------------------------------------------

## 8. Windows Firewall

Buat aturan inbound hanya untuk jaringan Private yang tepercaya,
idealnya dibatasi ke IP laptop atau subnet lokal. Contoh PowerShell
Administrator untuk aturan terbatas ke IP laptop (ganti IP dengan alamat
laptop sebenarnya):

``` powershell
New-NetFirewallRule `
  -DisplayName "Naira TTS LAN 8000" `
  -Direction Inbound `
  -Action Allow `
  -Protocol TCP `
  -LocalPort 8000 `
  -RemoteAddress 192.168.1.51 `
  -Profile Private
```

Alamat `192.168.1.51` hanyalah contoh IP laptop. Sesuaikan dengan IP
aktual. Jika alamat perangkat berubah, aturan perlu diperbarui. Pastikan
aturan hanya berlaku pada jaringan tepercaya.

Jangan: - Membuat port forwarding di router. - Mengikat server ke alamat
publik. - Membuka port 8000 ke semua jaringan tanpa pembatasan. -
Menaruh token autentikasi di source control.

Jika implementasi menambahkan token bersama, simpan melalui environment
variable di kedua perangkat dan jangan mencetaknya di log. Untuk
penggunaan LAN pribadi pun, firewall tetap diperlukan.

------------------------------------------------------------------------

## 9. Hubungkan laptop ke server TTS

Di konfigurasi Naira pada laptop, tambahkan base URL menggunakan
mekanisme konfigurasi yang sudah ada. Contoh nilai:

``` dotenv
NAIRA_TTS_ENABLED=true
NAIRA_TTS_BASE_URL=http://192.168.1.50:8000
NAIRA_TTS_TIMEOUT_SECONDS=120
NAIRA_TTS_CONNECT_TIMEOUT_SECONDS=3
```

IP di atas contoh. Gunakan IP PC aktual.

Jangan mengganti konfigurasi LLM. Naira tetap mengirim prompt/percakapan
ke cloud melalui 9Router; setelah teks final diterima, barulah TTS
client mengirim **teks final yang perlu dibacakan** ke PC.

Alur: 1. Naira menyusun jawaban. 2. Jawaban dipertahankan dan
ditampilkan sebagai teks. 3. Client TTS mengirim teks final ke PC. 4. PC
mengembalikan audio WAV. 5. Laptop memutar audio lewat mekanisme audio
playback yang sudah ada.

Perilaku gagal: - Jika PC mati, service tidak tersedia, atau timeout,
chat teks harus tetap berfungsi. - Jangan diam-diam mengirim teks ke
provider TTS cloud lain sebagai fallback. - Jangan mengirim system
prompt, memory, API key, atau seluruh percakapan ke server TTS. - Jangan
membuat audio saling tumpang tindih; gunakan playback queue yang ada.

------------------------------------------------------------------------

## 10. Startup script di PC

Buat `start-tts-server.bat` yang: 1. Berpindah ke folder service. 2.
Memakai interpreter `.venv`. 3. Menjalankan Uvicorn pada port yang
dikonfigurasi. 4. Menampilkan log di jendela terminal agar error dapat
terlihat. 5. Tidak menjalankan proses tersembunyi yang sulit dihentikan.

Sediakan `stop-tts-server.bat` hanya jika mekanisme prosesnya aman dan
terarah. Jangan memakai perintah yang membunuh semua proses Python di
PC; hentikan hanya proses service yang dimulai oleh script ini.

------------------------------------------------------------------------

## 11. Troubleshooting singkat

### `torch.cuda.is_available()` menghasilkan `False`

-   Periksa `nvidia-smi`.
-   Pastikan virtual environment yang benar aktif.
-   Gunakan installer PyTorch resmi untuk Windows dan CUDA yang
    ditawarkan.
-   Jangan menginstal CUDA Toolkit terpisah kecuali ada kebutuhan
    spesifik.

### `ModuleNotFoundError` atau error dependency

-   Pastikan command memakai `C:\Naira-TTS-Server\.venv`.
-   Simpan traceback lengkap.
-   Hindari upgrade/downgrade paket secara acak.

### `CUDA out of memory`

-   Tutup aplikasi GPU yang tidak diperlukan untuk tes.
-   Jangan menjalankan beberapa generasi paralel.
-   Coba model/varian yang lebih ringan hanya setelah memeriksa
    dokumentasi.
-   Catat apakah penggunaan bersamaan dengan game menimbulkan stutter.

### PC bisa akses `/health`, laptop tidak

-   Pastikan IP PC benar.
-   Pastikan kedua perangkat di jaringan lokal yang sama.
-   Periksa profil jaringan Windows dan firewall.
-   Jangan mengatasi masalah dengan membuka port ke internet.

### Suara Indonesia tidak natural

-   Ini bisa jadi keterbatasan dukungan bahasa model, bukan bug
    jaringan.
-   Simpan contoh audio dan hasil benchmark.
-   Jangan menandai dukungan bahasa Indonesia sebagai berhasil jika
    pengujian gagal.
-   Ganti engine di belakang adapter API jika perlu; jangan mengganti
    LLM 9Router.

------------------------------------------------------------------------

## 12. Acceptance checklist

-   [ ] PyTorch mengenali RTX 5060.
-   [ ] Engine TTS dapat menghasilkan file audio lokal.
-   [ ] Kualitas bahasa Indonesia telah didengarkan dan dinilai.
-   [ ] Server `/health` dapat diakses di PC.
-   [ ] Laptop dapat mengakses `/health` melalui IP LAN PC.
-   [ ] Endpoint `/v1/tts` mengembalikan audio yang dapat diputar.
-   [ ] Naira menggunakan server TTS PC untuk respons final.
-   [ ] LLM tetap menggunakan 9Router tanpa perubahan.
-   [ ] Jika PC/offline atau TTS gagal, jawaban teks tetap muncul.
-   [ ] Firewall membatasi akses pada jaringan tepercaya.
-   [ ] Tidak ada port forwarding atau kredensial yang terekspos.
-   [ ] Test hasil, file berubah, dan keterbatasan dicatat.

------------------------------------------------------------------------

## 13. Prompt untuk Antigravity Agent

Salin prompt berikut setelah file ini dan dokumentasi utama diletakkan
di project:

> Baca `docs/NAIRA_TTS_PC_INSTALL_AND_LAN_SETUP.md` dan
> `docs/NAIRA_TTS_REMOTE_IMPLEMENTATION.md` sepenuhnya. Audit repository
> Naira serta baca skill relevan dari `.agents/skills/` sebelum mengubah
> file.
>
> Tujuan: implementasikan integrasi TTS lokal yang berjalan di PC dan
> diakses dari laptop melalui LAN. LLM harus tetap menggunakan cloud
> melalui 9Router yang sudah ada.
>
> Pertama, audit struktur repository, konfigurasi, audio playback,
> provider TTS/LLM, logging, dan testing. Berikan rencana berdasarkan
> file nyata. Lalu implementasikan perubahan minimal yang diperlukan
> pada laptop dan buat kode service terpisah untuk dijalankan di PC.
>
> Jangan mengubah provider, endpoint, model, API key, atau alur LLM
> 9Router. Jangan mengubah personality, memory, emotion pipeline, VTube
> Studio, atau fitur yang tidak terkait. Jangan menambahkan provider
> cloud sebagai fallback tersembunyi.
>
> Verifikasi dokumentasi resmi engine dan signature API paket sebelum
> menulis adapter. Chatterbox boleh diuji sebagai kandidat, tetapi
> bahasa Indonesia tidak tercantum di daftar bahasa resmi multilingual
> yang dipublikasikan. Jangan mengklaim dukungan Indonesian, kontrol
> emosi, atau tag ketawa berhasil sebelum benar-benar diuji. Jika
> kualitas bahasa Indonesia buruk, dokumentasikan dan siapkan adapter
> agar engine dapat diganti tanpa mengubah kontrak HTTP.
>
> Implementasikan endpoint health, voices, dan TTS; validasi input;
> batasi konkurensi; tangani timeout dan error; sediakan script
> start/stop; dan berikan instruksi instalasi Windows, PyTorch GPU,
> firewall LAN, dan tes dari laptop. Jangan mengarang IP perangkat.
> Jangan membuat port forwarding.
>
> Jalankan tes yang dapat dilakukan pada lingkungan saat ini dan bedakan
> tes yang berhasil, gagal, atau belum dapat dijalankan karena
> memerlukan PC/laptop pengguna. Setelah selesai, laporkan file berubah,
> perintah instalasi/run, hasil tes, kualitas audio yang benar-benar
> diuji, keterbatasan bahasa, dan langkah manual yang masih harus
> dilakukan.

------------------------------------------------------------------------

## 14. Referensi

-   Chatterbox official repository and model variants:
    https://github.com/resemble-ai/chatterbox
-   PyTorch official installation selector:
    https://pytorch.org/get-started/locally/
-   PyTorch previous versions:
    https://pytorch.org/get-started/previous-versions/

------------------------------------------------------------------------

## Bagian II --- Spesifikasi implementasi dan kontrak API

# Naira AI Companion --- Remote Local TTS Implementation Guide

**Status:** Implementation specification\
**Target:** Antigravity coding agent\
**Language:** Indonesian\
**Last updated:** 2026-10-16

## 1. Goal

Implement a local text-to-speech (TTS) service on the user's **desktop
PC**, and connect the existing Naira application running on the
**laptop** to it over the same trusted home router/LAN.

The core LLM must continue to use the existing **cloud LLM through
9Router**. This task is for TTS only. Do not migrate the LLM to the
desktop, replace 9Router, or redesign unrelated application systems.

Desired Naira voice: - Cute, slightly high-pitched, playful, energetic,
expressive. - Able to sound amused, surprised, mock-annoyed, excited,
gentle, or sarcastic. - Laughter and exaggerated reactions are
desirable, but must be tested with real generated audio rather than
assumed from prompt tags. - Support an **Original Naira** voice identity
and, where legally permitted, optional user-selected
character-inspired/custom voice presets. - Never assume that a model
supports Indonesian merely because it can synthesize speech. Test
Indonesian pronunciation, accent, prosody, and punctuation on actual
output.

## 2. Required architecture

``` text
LAPTOP — Naira app / existing Python backend
  ├─ Conversation manager, personality, memory, emotion, UI
  ├─ Existing LLM provider abstraction
  │    └─ Cloud LLM through 9Router (KEEP AS-IS)
  ├─ Build speech request from the final assistant response
  └─ Remote TTS client ───────────────┐
                                      │ HTTP over trusted home LAN
                                      ▼
DESKTOP PC — TTS service
  ├─ FastAPI HTTP service
  ├─ TTS engine adapter (start with Chatterbox as a candidate)
  ├─ Model and voice assets stored locally on this PC
  └─ Return generated audio (WAV initially)
```

The laptop remains the source-code/development machine. The desktop runs
only the TTS service for this task. Do not require the main Naira
repository to be copied to the desktop.

Existing local vision/Ollama functionality, if present, must remain
unchanged. Do not add an Ollama LLM dependency to the TTS path.

## 3. First action: audit the existing repository

Before changing code:

1.  Inspect the repository structure and identify the current Python
    entry point, configuration system, logging, async/sync conventions,
    audio playback implementation, and existing TTS code.
2.  Search for current TTS providers, voice settings, emotion tags,
    audio queue/playback, and tests.
3.  Read the relevant local instructions in `.agents/skills/`. Find and
    read the actual `SKILL.md` files that apply to Python backend/API
    design, architecture, testing, UI/UX if the UI needs a small
    setting, and security. Do not assume a skill's contents from its
    folder name.
4.  Write a short implementation plan based on the actual repository
    before editing.
5.  Reuse existing abstractions and naming conventions. Do not duplicate
    a TTS client or create a second configuration system if one already
    exists.

## 4. Non-negotiable scope and preservation rules

-   **Keep cloud LLM through 9Router.** Do not change its endpoint,
    provider, model selection, API key handling, prompts, or routing as
    part of this task.
-   Keep the current personality, memory/database, emotion detection,
    conversation manager, UI, avatar/VTube Studio integration, and
    existing provider abstraction.
-   Do not rewrite the backend or perform a broad refactor.
-   Add a TTS provider/client behind the smallest appropriate existing
    interface.
-   If a voice/emotion selection system already exists, map it to the
    new service instead of creating competing state.
-   Do not store 9Router credentials on the desktop TTS server.
-   Do not expose the TTS service or development server to the public
    internet. Do not configure router port forwarding.
-   Make changes small, reversible, and testable. Avoid unrelated
    dependencies.
-   Do not claim a test passed unless it was actually run.

## 5. Network and configuration

Use a fixed DHCP reservation for the desktop PC if practical, so its LAN
IP does not change. Discover the actual IP at runtime/on the PC; do not
hardcode an invented IP in code.

Example laptop environment variables:

``` dotenv
NAIRA_TTS_ENABLED=true
NAIRA_TTS_BASE_URL=http://192.168.1.50:8000
NAIRA_TTS_TIMEOUT_SECONDS=120
NAIRA_TTS_CONNECT_TIMEOUT_SECONDS=3
NAIRA_TTS_FORMAT=wav
NAIRA_TTS_FALLBACK=disable
```

`192.168.1.50` is only an example. Replace it with the desktop PC's real
LAN IP. Adapt names to the project's existing settings conventions; do
not create duplicate aliases.

Desktop server settings should be configurable, for example:

``` dotenv
TTS_HOST=0.0.0.0
TTS_PORT=8000
TTS_MAX_TEXT_CHARS=1200
TTS_DEVICE=auto
TTS_OUTPUT_DIR=runtime/audio
```

Bind to `0.0.0.0` only so other trusted LAN devices can reach the
service. Restrict inbound Windows Firewall access to **Private network /
trusted LAN**, preferably to the laptop's IP or local subnet. Do not
expose port 8000 publicly. If practical, add a simple shared bearer
token stored in environment variables on both devices; never commit the
token to source control. If authentication is added, compare tokens
securely and do not log them.

Keep local development defaults safe. If the service is only needed on
the PC itself, use localhost; LAN binding is required only for laptop
access.

## 6. HTTP API contract

Implement a small, versioned API using FastAPI on the desktop. Keep the
contract stable even if the underlying TTS engine changes.

### `GET /health`

Return service readiness without loading or returning sensitive model
data.

Example:

``` json
{
  "status": "ok",
  "engine": "chatterbox",
  "model_loaded": true,
  "version": "1"
}
```

Use HTTP 200 when ready; use an appropriate non-200 status if the
service is unavailable/not ready. Do not expose filesystem paths, stack
traces, secrets, or detailed system information.

### `GET /v1/voices`

Return the voice presets actually available on the server.

Example:

``` json
{
  "voices": [
    {
      "id": "naira_original",
      "label": "Original Naira",
      "description": "Cute, playful, energetic Indonesian female voice",
      "available": true
    }
  ]
}
```

Only advertise a preset if it is implemented and usable. Do not invent
unsupported character presets. The first version may return only
`naira_original`.

### `POST /v1/tts`

Request JSON:

``` json
{
  "text": "HAH?! LAH KOK BISA GITU?!",
  "voice_id": "naira_original",
  "style": "surprised",
  "format": "wav",
  "request_id": "optional-client-generated-id"
}
```

Fields: - `text` (required string): plain text to speak; trim whitespace
and reject empty input. - `voice_id` (optional string): an ID returned
by `/v1/voices`; default to `naira_original`. - `style` (optional
enum/string): one of `neutral`, `cute`, `playful`, `excited`,
`laughing`, `surprised`, `mock_annoyed`, `gentle`, `sarcastic`. Treat
these as **application-level intents**, not guaranteed model parameters.
Map only to controls supported by the selected engine; otherwise use a
safe neutral/default rendering or an explicitly documented fallback. -
`format` (optional): initially `wav`; reject unsupported formats with
HTTP 400. - `request_id` (optional): correlation ID for logs; sanitize
and limit its length.

On success, return audio bytes with `Content-Type: audio/wav` and a
useful filename such as `naira.wav`. Do not return base64 JSON unless
the existing client architecture specifically requires it.

Example error shape:

``` json
{
  "error": {
    "code": "invalid_text",
    "message": "Text must not be empty."
  }
}
```

Use stable error codes such as `invalid_text`, `unknown_voice`,
`unsupported_format`, `text_too_long`, `engine_not_ready`,
`generation_failed`, and `unauthorized`. Never return a Python traceback
to the client.

## 7. TTS engine adapter and voice strategy

Implement an engine adapter so the API is not coupled to one library.
Suggested conceptual interface:

``` python
class TTSProvider:
    def health(self) -> dict: ...
    def list_voices(self) -> list[dict]: ...
    def synthesize(self, text: str, voice_id: str, style: str) -> bytes: ...
```

Adapt the exact interface to the existing project and chosen library.
Avoid forcing synchronous GPU inference onto the FastAPI event loop; use
an appropriate worker/thread or queue pattern for blocking inference.
Limit concurrent generations (start with one) to reduce VRAM/RAM spikes.

### Initial engine candidate: Chatterbox

-   Treat Chatterbox as the first candidate, not a guarantee of
    Indonesian quality.
-   Verify the installed package's official usage, model variant, device
    requirements, and licensing before implementing.
-   Do not assume that every variant supports the same language list,
    emotion controls, tags, or voice cloning.
-   Run an Indonesian benchmark before making it the default.
-   Store voice reference audio/model assets on the desktop only, unless
    the user explicitly requests otherwise.
-   Never clone or distribute a real person's or character actor's voice
    without appropriate permission. Prefer a clearly original Naira
    voice or properly licensed samples.
-   If the installed Chatterbox variant cannot produce convincing
    Indonesian, keep the adapter interface and document the failed
    benchmark. Do not silently pretend the language/accent is supported.

### Voice profiles

Keep voice identity separate from acting style: - Identity:
`naira_original`, later optional custom/authorized presets. - Style
intent: `cute`, `playful`, `excited`, `laughing`, etc. - The identity
should stay consistent while style changes between turns.

If the model cannot reliably change emotion from text instructions, use
a small, explicitly mapped set of supported techniques, such as
engine-supported conditioning, reference samples, or pre-generated
reaction clips. Do not concatenate random laughter clips into arbitrary
speech in a way that causes abrupt or unnatural transitions. Mark
unsupported styles clearly.

## 8. Indonesian quality test set

Create a repeatable manual or automated benchmark. Generate all lines
with the same voice preset and record the model/variant, settings,
generation time, and result.

1.  Neutral: `Hai, aku Naira. Hari ini kamu mau ngapain?`
2.  Cute/playful: `Hehe, kamu yakin banget bisa menang?`
3.  Surprised: `HAH?! Lah, kok bisa begitu?!`
4.  Excited: `WAAAAH, KEREN BANGET! Coba lagi, coba lagi!`
5.  Laughing: `WKWKWKWK! Ya ampun, kamu ngapain coba?!`
6.  Mock-annoyed: `Ih! Curang banget sih kamu!`
7.  Gentle: `Tenang aja, aku temenin di sini, ya.`
8.  Mixed Indonesian/English: `Oke, let's go! Kita coba sekali lagi.`
9.  Numbers:
    `Kita mulai jam tujuh lewat tiga puluh, lalu tunggu dua puluh lima menit.`
10. Longer sentence:
    `Tadi aku kira semuanya bakal berjalan lancar, eh ternyata malah muncul masalah baru yang nggak kita duga.`

Evaluate: - Indonesian pronunciation and naturalness. - Accent
consistency; avoid unintentionally drifting into a foreign or regional
accent. - Pitch and timbre consistency. - Intonation, pauses, and
emphasis. - Whether laughter sounds real and is integrated naturally. -
Latency, crashes, and peak VRAM/RAM usage. - Whether style changes are
audible rather than merely changing the text.

Do not describe the voice as "anime-like" as a substitute for
evaluation. Save a short before/after comparison for the user to listen
to.

## 9. Laptop TTS client behavior

-   Send only the final assistant text to the TTS endpoint; do not send
    the whole conversation, system prompt, memory, API keys, or
    unrelated personal data.
-   Call `/health` on connection/setup and cache readiness briefly
    rather than polling continuously.
-   Add a configurable request timeout. TTS generation can take time,
    especially on the first request.
-   Download audio bytes, validate that the response is audio, and play
    using the app's existing audio playback path.
-   Reuse the existing playback queue if one exists; do not start
    overlapping audio unless the current app explicitly supports
    interruption/barge-in.
-   Ensure cancellation/stop behavior remains functional.
-   Avoid writing every generated WAV to disk permanently. Prefer
    temporary files or in-memory playback and clean temporary artifacts
    safely.
-   Log request ID, duration, status, and error code; do not log full
    private conversation text by default.
-   If the service is offline or times out, show a clear, recoverable
    TTS error and keep text chat working. Do not break the LLM response
    just because speech synthesis failed.
-   Since the user wants local TTS, do not silently send text to a
    third-party TTS provider as a fallback. Default fallback behavior
    should be text-only unless the user explicitly enables another
    provider.

## 10. Resource and startup behavior

Desktop PC hardware currently noted: Ryzen 5 3400G, RTX 5060 8 GB VRAM,
12 GB system RAM. Laptop: Ryzen 5 6600H, Radeon 660M, 16 GB RAM.

-   Keep the TTS service separate from the Naira app process and easy to
    start/stop.
-   Provide a Windows startup script such as `start-tts-server.bat` and
    a separate stop procedure; do not make the service run invisibly
    without user awareness.
-   Load the TTS model once at service startup if feasible; expose
    readiness in `/health`.
-   Start with one concurrent generation. Do not preload multiple large
    models.
-   Test cold start and repeated generation. Watch VRAM/RAM usage.
-   Because the desktop is also used for gaming, test whether TTS
    generation causes noticeable stutter. If it does, document a
    lower-priority or on-demand operating mode rather than making the
    service permanently heavy.
-   Do not require the desktop's monitor/keyboard to be used by the
    laptop client after the service is started.

## 11. Suggested project layout

Use the existing repository structure if it already has equivalent
modules. Do not force this layout if it conflicts with project
conventions.

``` text
naira-ai-companion/
├─ docs/
│  └─ NAIRA_TTS_REMOTE_IMPLEMENTATION.md
├─ existing_app/
│  └─ ...
└─ existing_config/
   └─ ...
```

On the desktop, keep the service in a separate folder, for example:

``` text
C:\Naira-TTS-Server\
├─ app\
│  ├─ main.py
│  ├─ schemas.py
│  └─ providers\
│     └─ chatterbox_provider.py
├─ voices\                 # authorized reference samples only
├─ runtime\audio\          # temporary output if needed
├─ .env                    # local secrets/settings; never commit
├─ requirements.txt
└─ start-tts-server.bat
```

This is a suggested standalone service layout. Keep the main Naira
source code on the laptop.

## 12. Implementation stages and acceptance criteria

### Stage A --- Audit and design

-   Inspect the repository and local agent skills.
-   Identify current audio playback and TTS abstractions.
-   Produce a concise plan and list the exact files that will change.

### Stage B --- Desktop service

-   Implement FastAPI `/health`, `/v1/voices`, and `/v1/tts`.
-   Add request validation, bounded text length, stable errors, and safe
    logs.
-   Implement the first engine adapter only after verifying its real
    API.
-   Add startup instructions and a local smoke test.

### Stage C --- LAN connection

-   Verify `GET /health` on the desktop itself.
-   Verify the same endpoint from the laptop using the actual desktop
    LAN IP.
-   Verify firewall scope and optional token authentication.
-   Do not use public tunnels or router port forwarding.

### Stage D --- Laptop integration

-   Add configuration through the existing settings system.
-   Connect the TTS client to the existing assistant response pipeline.
-   Preserve 9Router for LLM generation.
-   Preserve text chat if TTS fails.
-   Add timeout, cancellation, and playback queue handling.

### Stage E --- Quality and regression tests

-   Run the Indonesian test set.
-   Test unknown voice, empty text, oversized text, unsupported format,
    service offline, timeout, invalid token (if enabled), and generation
    error.
-   Test that the LLM provider still routes through 9Router.
-   Test that existing memory, emotion, and VTube Studio behavior still
    works.
-   Report actual test results and known limitations.

Acceptance criteria: 1. Naira's cloud LLM still uses the existing
9Router integration unchanged. 2. Laptop can request audio from the
desktop TTS service over the trusted LAN. 3. TTS service is not exposed
to the public internet. 4. Voice identity and acting style are separate
concepts in the API. 5. Indonesian voice quality is tested and
documented, not assumed. 6. TTS failure does not prevent text replies.
7. Existing features and contracts are preserved. 8. Agent reports files
changed, commands run, tests passed/failed, and unresolved issues.

## 13. Required final report from Antigravity

When implementation is finished, report:

-   Existing architecture discovered.
-   Relevant `.agents/skills/` files read.
-   Files created/modified and why.
-   Exact commands used to install/run/test.
-   Actual LAN URL and how to configure it, without exposing secrets.
-   TTS engine/model variant and license/usage notes checked.
-   Indonesian benchmark results and known pronunciation/expressiveness
    limitations.
-   Test results, including confirmation that 9Router integration
    remains unchanged.
-   Any steps the user must perform manually on the desktop and laptop.

**Important:** If the agent cannot verify an engine API, a model
download, Indonesian support, or a test result, it must say so
explicitly rather than inventing successful behavior.
