@echo off
setlocal enabledelayedexpansion

title NAIRA - F5-TTS Worker Service (Port 8766)
cd /d "%~dp0"

echo ===================================================
echo  NAIRA F5-TTS Worker Microservice (Port 8766)
echo ===================================================

REM 1. Set PATH FFmpeg
if exist "D:\Coding\tools\ffmpeg\bin" (
    set "PATH=D:\Coding\tools\ffmpeg\bin;!PATH!"
    echo [OK] FFmpeg ditambahkan dari D:\Coding\tools\ffmpeg\bin
)

REM 2. Deteksi Python Venv
set "PYTHON=python"
if exist "D:\AI\F5-TTS\.venv\Scripts\python.exe" (
    set "PYTHON=D:\AI\F5-TTS\.venv\Scripts\python.exe"
    echo [OK] Menggunakan venv F5-TTS: !PYTHON!
) else if exist ".venv\Scripts\python.exe" (
    set "PYTHON=.venv\Scripts\python.exe"
    echo [OK] Menggunakan local venv: !PYTHON!
)

REM 3. Cek CUDA
echo Memeriksa PyTorch CUDA...
"%PYTHON%" -c "import torch; print('CUDA Ready:', torch.cuda.is_available()); print('Device:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU')"

echo.
echo Menjalankan F5-TTS Service di http://127.0.0.1:8766 ...
echo Tekan CTRL+C untuk menghentikan.
echo ===================================================

"%PYTHON%" f5_service.py --host 127.0.0.1 --port 8766

pause
