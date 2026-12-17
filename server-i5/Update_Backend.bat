@echo off
title Dau Hoi Core (core-brain-dauhoi) - Cap nhat Server 1-Click
color 0A
echo ===================================================
echo   DAU HOI CORE (core-brain-dauhoi) - AI HOME BRAIN
echo   CAP NHAT SERVER TU DONG (1-CLICK)
echo ===================================================
echo.

echo [1/5] Dang truy cap vao thu muc server-i5...
cd /d "%~dp0"
echo [OK] Da vao thu muc: %CD%
echo.

echo [2/5] Dang tai ban cap nhat moi nhat tu GitHub...
git pull origin main
echo.

echo [3/5] Kiem tra va cap nhat thu vien tu requirement.txt...
call venv\Scripts\activate.bat
pip install -r requirement.txt --quiet
echo.

echo [4/5] Dang khoi dong lai tien trinh PM2 (dauhoi-be)...
call pm2 restart dauhoi-be
echo.

echo [5/5] Dang cho Dau Hoi Core warm-up MQTT, YOLO va TTS...
set "WARMED=0"
for /L %%i in (1,1,45) do (
    curl -s http://127.0.0.1:8000/health/ready | findstr /C:"\"ready\":true" /C:"\"ready\": true" >nul 2>&1
    if not errorlevel 1 (
        set "WARMED=1"
        goto :warmup_done
    )
    timeout /t 1 /nobreak >nul
)

:warmup_done
echo.
if "%WARMED%"=="1" (
    echo ===================================================
    echo    CAP NHAT HOAN THANH! DAU HOI CORE DA SAN SANG.
    echo    Kiem tra log loi: pm2 logs dauhoi-be --err
    echo ===================================================
) else (
    echo ===================================================
    echo    [CANH BAO] Qua 45s chua thay /health/ready bao ready=true.
    echo    Kiem tra log: pm2 logs dauhoi-be --lines 30
    echo ===================================================
)
echo.
pause
