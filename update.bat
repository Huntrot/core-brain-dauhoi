@echo off
setlocal EnableExtensions
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"

title Dau Hoi Core (core-brain-dauhoi) - Tu dong cap nhat (1-Click)
color 0A
echo ===================================================
echo   DAU HOI CORE (core-brain-dauhoi) - AI HOME BRAIN
echo   TU DONG PULL CODE MOI ^& KHOI DONG LAI SERVER-I5
echo ===================================================
echo.

echo [1/6] Dang truy cap thu muc goc du an...
cd /d "%~dp0"
echo [OK] Thu muc: %CD%
echo.

echo [2/6] Dang pull code moi nhat tu GitHub (origin/main)...
git pull origin main
if errorlevel 1 (
    echo [LOI] git pull that bai! Kiem tra mang hoac trang thai git.
    goto :fail
)
echo.

echo [3/6] Dang kiem tra venv va cai dat thu vien (server-i5\requirement.txt)...
cd /d "%~dp0server-i5"
set "VENV_PY=%CD%\venv\Scripts\python.exe"

if not exist "%VENV_PY%" (
    echo     Chua co venv. Dang tao moi moi truong ao...
    python -m venv venv
    if errorlevel 1 (
        echo [LOI] Khong tao duoc venv! Kiem tra da cai Python 3.10+ chua.
        goto :fail
    )
)

"%VENV_PY%" -X utf8 -m pip install -r requirement.txt
if errorlevel 1 (
    echo.
    echo [LOI] Cai dat thu vien pip that bai! Dung lai, khong khoi dong PM2.
    goto :fail
)
echo [OK] Da cap nhat day du thu vien Python.
echo.

echo [4/6] Kiem tra nhanh import ^& config.yaml truoc khi bat PM2...
"%VENV_PY%" -X utf8 -c "import yaml, pydantic, paho.mqtt.client, fastapi, uvicorn, cv2; from core.config import load_config; cfg = load_config('config.yaml'); print('[OK] Preflight PASS - Project:', cfg.project.name)"
if errorlevel 1 (
    echo.
    echo [LOI] Preflight that bai! Kiem tra thong bao loi phia tren truoc khi chay PM2.
    goto :fail
)
echo.

echo [5/6] Dang khoi dong lai sach se tren PM2 (dauhoi-be, an cua so Python)...
where pm2 >nul 2>&1
if errorlevel 1 (
    echo [CANH BAO] Chua cai PM2. Ban co the chay thu cong:
    echo     "%VENV_PY%" -X utf8 main.py
    goto :done
)

rem Kiem tra nhanh cong 1883 (Mosquitto) de nhac neu chua bat
powershell -NoProfile -Command "if (-not (Test-NetConnection -ComputerName 127.0.0.1 -Port 1883 -InformationLevel Quiet)) { exit 1 }" >nul 2>&1
if errorlevel 1 (
    echo [LUU Y] Chua thay Mosquitto MQTT mo cong 1883. Hay chay server-i5\Setup_Mosquitto.bat neu chua bat!
)

rem Xoa cau hinh cu de loai bo triet de loi nhay cua so Python, nap lai bang ecosystem.config.cjs
call pm2 delete dauhoi-be >nul 2>&1
call pm2 start ecosystem.config.cjs
if errorlevel 1 (
    echo [LOI] Khong khoi dong duoc dauhoi-be tren PM2!
    goto :fail
)
call pm2 save >nul 2>&1
echo.

echo [6/6] Dang cho Dau Hoi Core san sang (/health/ready, toi da 45s)...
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
    echo    Web Admin : http://127.0.0.1:8000
    echo    Trang thai: pm2 status
    echo    Xem log   : pm2 logs dauhoi-be
    echo ===================================================
) else (
    echo ===================================================
    echo    [CANH BAO] Qua 45s chua thay /health/ready bao ready=true.
    echo    Trang thai PM2 ^& 25 dong log gan nhat:
    echo ===================================================
    call pm2 status dauhoi-be
    call pm2 logs dauhoi-be --lines 25 --nostream
    goto :fail
)

:done
echo.
pause
exit /b 0

:fail
echo.
echo [THAT BAI] Qua trinh cap nhat dung lai do co loi. Xem chi tiet o tren.
pause
exit /b 1
