@echo off
chcp 65001 >nul
echo ============================================================
echo   NAIRA AI Companion -- Starting Server (DEV MODE)
echo ============================================================
echo   Mode: AUTO-RELOAD aktif (server restart otomatis saat kode berubah)
echo   PERHATIAN: Gunakan start_naira_stable.bat untuk chat normal!
echo   Dev mode ini hanya untuk development/testing kode.
echo ============================================================
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment belum dibuat!
    echo Silakan jalankan scripts\setup.bat terlebih dahulu untuk instalasi awal.
    pause
    exit /b 1
)

echo [*] Memulai NAIRA AI Backend (dev mode)...
echo [*] Web Chat UI: http://localhost:8000/ui
echo [*] VTube Studio API: ws://localhost:8001
echo ============================================================
venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir backend --reload-dir frontend-live2d
pause
