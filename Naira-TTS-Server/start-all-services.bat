@echo off
setlocal
title NAIRA AI - Launcher Semua Service TTS PC

echo ===================================================
echo  NAIRA AI - Start All TTS Services (Opsi A)
echo ===================================================
echo.
echo [1/2] Menyalakan F5-TTS Worker Microservice (Port 8766) di jendela baru...

set "WORKER_LAUNCHED=0"

if exist "%~dp0f5-worker\start-f5-worker.bat" (
    echo [OK] Menjalankan start-f5-worker.bat dari folder f5-worker...
    start "NAIRA - F5-TTS Worker (8766)" cmd /k "%~dp0f5-worker\start-f5-worker.bat"
    set "WORKER_LAUNCHED=1"
)

if "%WORKER_LAUNCHED%"=="0" (
    if exist "D:\AI\F5-TTS\start-f5-worker.bat" (
        echo [OK] Menjalankan start-f5-worker.bat dari D:\AI\F5-TTS...
        start "NAIRA - F5-TTS Worker (8766)" cmd /k "D:\AI\F5-TTS\start-f5-worker.bat"
        set "WORKER_LAUNCHED=1"
    )
)

if "%WORKER_LAUNCHED%"=="0" (
    echo [INFO] Script start-f5-worker.bat tidak ditemukan.
    echo        Jalankan start-f5-worker.bat di folder D:\AI\F5-TTS secara manual.
)

echo.
echo [2/2] Menunggu 4 detik agar worker siap di VRAM...
timeout /t 4 /nobreak >nul

echo.
echo Menyalakan Naira-TTS + RVC Service (Port 8765)...
call "%~dp0start-tts-server.bat"
