@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist "start-tray.vbs" (
    echo [ERROR] start-tray.vbs not found.
    pause
    exit /b 1
)

echo Starting AIRA in tray mode (no console)...
cscript //nologo "start-tray.vbs"
echo.
echo Tray icon will appear shortly; browser opens when frontend is ready.
echo Right-click the tray icon to quit (also stops backend/frontend).
echo You can close this window now.
exit /b 0
