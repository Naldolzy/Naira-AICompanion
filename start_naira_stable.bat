@echo off
chcp 65001 >nul
echo ============================================================
echo   NAIRA AI Companion -- Starting Server (STABLE MODE)
echo ============================================================
echo   Mode: NO auto-reload - server tidak restart sendiri
echo   Gunakan ini saat chat/pakai NAIRA normal
echo ============================================================
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment belum dibuat!
    echo Silakan jalankan scripts\setup.bat terlebih dahulu.
    pause
    exit /b 1
)

echo [*] Memulai NAIRA AI Backend (stable mode)...
echo [*] Web Chat UI: http://localhost:8000/ui
echo [*] VTube Studio API: ws://localhost:8001
echo [*] Untuk stop: tekan CTRL+C
echo ============================================================
venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
pause
