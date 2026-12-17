@echo off
title Dau Hoi Core (core-brain-dauhoi) - Tu dong cap nhat (1-Click)
color 0A
echo ===================================================
echo   DAU HOI CORE (core-brain-dauhoi) - AI HOME BRAIN
echo   TU DONG PULL CODE MOI & KHOI DONG LAI SERVER-I5
echo ===================================================
echo.

echo [1/5] Dang truy cap thu muc goc du an...
cd /d "%~dp0"
echo [OK] Thu muc: %CD%
echo.

echo [2/5] Dang pull code moi nhat tu GitHub (origin/main)...
git pull origin main
if errorlevel 1 (
    echo [LOI] git pull that bai! Kiem tra mang hoac trang thai git.
    pause
    exit /b 1
)
echo.

echo [3/5] Dang kiem tra venv va cap nhat thu vien (server-i5\requirement.txt)...
cd /d "%~dp0server-i5"
if not exist "venv\Scripts\activate.bat" (
    echo     Chua co venv. Dang tao moi moi truong ao...
    python -m venv venv
)
call venv\Scripts\activate.bat
pip install -r requirement.txt --quiet
echo [OK] Da cap nhat thu vien xong.
echo.

echo [4/5] Dang khoi dong lai tien trinh PM2 (dauhoi-be)...
where pm2 >nul 2>&1
if errorlevel 1 (
    echo [CANH BAO] Chua cai PM2. Ban co the chay thu cong: venv\Scripts\python.exe main.py
    pause
    exit /b 0
)
call pm2 describe dauhoi-be >nul 2>&1
if errorlevel 1 (
    echo     Chua thay "dauhoi-be" tren PM2. Dang khoi chay lan dau...
    call pm2 start "venv\Scripts\python.exe" --name "dauhoi-be" -- main.py
    call pm2 save
) else (
    call pm2 restart dauhoi-be
)
echo.

echo [5/5] Dang cho Dau Hoi Core san sang (/health/ready)...
set "WARMED=0"
for /L %%i in (1,1,30) do (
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
    echo    Xem log   : pm2 logs dauhoi-be
    echo ===================================================
) else (
    echo ===================================================
    echo    [CANH BAO] Qua 30s chua thay /health/ready bao ready=true.
    echo    Kiem tra log: pm2 logs dauhoi-be --lines 30
    echo ===================================================
)
echo.
pause
