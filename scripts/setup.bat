@echo off
chcp 65001 >nul
echo ============================================================
echo   NAIRA AI Companion -- Setup / Dependency Installer
echo   Mendukung: CPU (laptop) dan GPU NVIDIA (RTX 5060)
echo ============================================================
cd /d "%~dp0\.."

echo [*] Memeriksa Python...
python --version
if errorlevel 1 (
    echo [ERROR] Python tidak ditemukan! Install Python 3.10 / 3.11 dulu.
    pause
    exit /b 1
)

echo [*] Membuat virtual environment...
if not exist "venv" (
    python -m venv venv
    if errorlevel 1 (
        echo [ERROR] Gagal membuat venv.
        pause
        exit /b 1
    )
) else (
    echo [i] Folder venv sudah ada, melanjutkan...
)

echo [*] Upgrade pip...
venv\Scripts\python.exe -m pip install --upgrade pip -q

echo [*] Mendeteksi GPU NVIDIA (CUDA)...
set CUDA_FOUND=0
nvidia-smi >nul 2>&1
if not errorlevel 1 (
    set CUDA_FOUND=1
    echo [GPU] NVIDIA GPU terdeteksi!
) else (
    echo [GPU] Tidak ada GPU NVIDIA -- install CPU-only PyTorch
)

echo [*] Install PyTorch...
if %CUDA_FOUND%==1 (
    echo [GPU] Install PyTorch + CUDA 12.1 untuk akselerasi GPU...
    venv\Scripts\pip.exe install torch torchaudio --index-url https://download.pytorch.org/whl/cu121 -q
    echo [GPU] PyTorch CUDA terinstall! F5-TTS dan Chatterbox akan berjalan di GPU.
) else (
    echo [CPU] Install PyTorch CPU-only...
    venv\Scripts\pip.exe install torch torchaudio --index-url https://download.pytorch.org/whl/cpu -q
)

echo [*] Install dependencies utama...
venv\Scripts\pip.exe install -r requirements.txt

echo [*] Cek apakah .env sudah ada...
if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env"
        echo [!] File .env dibuat dari template. Edit .env dan isi API key sebelum jalankan!
    ) else (
        echo [!] .env belum ada. Buat manual sesuai panduan di README.
    )
) else (
    echo [i] .env sudah ada.
)

echo [*] Membuat folder yang dibutuhkan...
if not exist "data\audio_temp" mkdir data\audio_temp
if not exist "models\tts\voice_refs" mkdir models\tts\voice_refs
if not exist "models\tts\f5tts_cache" mkdir models\tts\f5tts_cache
if not exist "data\vector_store" mkdir data\vector_store

echo.
echo ============================================================
if %CUDA_FOUND%==1 (
    echo   SETUP SELESAI! [MODE: GPU NVIDIA CUDA]
    echo   - F5-TTS dan Chatterbox akan aktif otomatis ^(ekspresif!^)
    echo   - LLM lokal via Ollama: edit .env -> LLM_PROVIDER=local
) else (
    echo   SETUP SELESAI! [MODE: CPU]
    echo   - TTS: Edge TTS ^(cepat, online^)
    echo   - Pindah ke PC RTX 5060 nanti: jalankan setup.bat lagi
)
echo   Jalankan: start_naira.bat
echo ============================================================
pause
