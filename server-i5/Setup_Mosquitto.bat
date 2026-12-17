@echo off
title Dau Hoi Core (core-brain-dauhoi) - Cai dat & Khoi chay Mosquitto MQTT
color 0B
echo ===================================================
echo   DAU HOI CORE (core-brain-dauhoi) - AI HOME BRAIN
echo   CAI DAT & KHOI CHAY MOSQUITTO MQTT (KHONG DOCKER)
echo ===================================================
echo.

cd /d "%~dp0"
set "MOSQ_EXE=C:\Program Files\mosquitto\mosquitto.exe"
set "MOSQ_CONF=%~dp0mosquitto\mosquitto.conf"

echo [1/3] Kiem tra Eclipse Mosquitto tren Windows...
if not exist "%MOSQ_EXE%" (
    echo     Chua tim thay Mosquitto. Dang tu dong cai dat qua winget...
    winget install -e --id EclipseFoundation.Mosquitto --accept-package-agreements --accept-source-agreements
    if not exist "%MOSQ_EXE%" (
        echo [LOI] Khong cai duoc Mosquitto tu dong. Hay cai thu cong tu https://mosquitto.org/download/
        pause
        exit /b 1
    )
) else (
    echo [OK] Da co Mosquitto tai "%MOSQ_EXE%"
)
echo.

echo [2/3] Mo cong 1883 tren Windows Firewall (mang Private LAN cho ESP32)...
netsh advfirewall firewall show rule name="SmartHomeSystem MQTT 1883" >nul 2>&1
if errorlevel 1 (
    netsh advfirewall firewall add rule name="SmartHomeSystem MQTT 1883" dir=in action=allow protocol=TCP localport=1883 profile=private >nul 2>&1
    if errorlevel 1 (
        echo [LUU Y] Can chay file nay bang "Run as administrator" neu muon mo Firewall tu dong cho ESP32.
    ) else (
        echo [OK] Da mo cong 1883 tren Windows Firewall (Private LAN).
    )
) else (
    echo [OK] Quy tac Firewall cho cong 1883 da ton tai.
)
echo.

echo [3/3] Khoi chay Mosquitto Broker voi cau hinh mosquitto.conf...
where pm2 >nul 2>&1
if not errorlevel 1 (
    echo     Phat hien PM2. Dang khoi chay tien trinh nen "dauhoi-mqtt"...
    call pm2 delete dauhoi-mqtt >nul 2>&1
    call pm2 start "%MOSQ_EXE%" --name "dauhoi-mqtt" -- -c "%MOSQ_CONF%" -v
    call pm2 save
    echo.
    echo [OK] Mosquitto dang chay nen qua PM2 (ten: dauhoi-mqtt, port: 1883).
    echo     Kiem tra trang thai: pm2 status
    echo     Xem log MQTT:        pm2 logs dauhoi-mqtt
) else (
    echo     Chua cai PM2. Dang chay Mosquitto o cua so rieng (port 1883)...
    start "Dau Hoi Core MQTT Broker (1883)" "%MOSQ_EXE%" -c "%MOSQ_CONF%" -v
    echo [OK] Mosquitto da duoc bat o cua so rieng.
)
echo.
pause
