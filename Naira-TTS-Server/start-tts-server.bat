@echo off
setlocal
REM Naira TTS PC Service - jalankan dari folder service ini.

cd /d "%~dp0"
set "PYTHON=D:\AI\Naira-RVC\.venv\Scripts\python.exe"
set "TTS_PORT=8765"

if exist "D:\Coding\tools\ffmpeg\bin" (
    set "PATH=D:\Coding\tools\ffmpeg\bin;%PATH%"
)

echo ============================================
echo  Naira TTS PC Service - RVC CUDA (Port %TTS_PORT%)
echo ============================================

if not exist "%PYTHON%" (
    echo ERROR: Python environment tidak ditemukan:
    echo   %PYTHON%
    pause
    exit /b 1
)

if not exist ".env" (
    echo ERROR: File .env tidak ditemukan di:
    echo   %CD%\.env
    pause
    exit /b 1
)

echo Python:
"%PYTHON%" -c "import torch; print('CUDA:', torch.cuda.is_available()); print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'Tidak tersedia')"
if errorlevel 1 (
    echo ERROR: Pemeriksaan Python/CUDA gagal.
    pause
    exit /b 1
)

echo.
echo Menjalankan service pada port %TTS_PORT%...
echo Hentikan dengan Ctrl+C.
echo.

"%PYTHON%" -m uvicorn app.main:app ^
    --host 0.0.0.0 ^
    --port %TTS_PORT% ^
    --workers 1 ^
    --env-file .env ^
    --no-access-log ^
    --log-level info

echo.
echo Service berhenti.
pause
