@echo off
chcp 65001 >nul
cd /d "%~dp0"
title LQG — Open Webots with File Bus

set NO_PROXY=*
set LQG_RUNTIME=%~dp0webots\runtime
set LQG_BRIDGE_HOST=127.0.0.1
set LQG_BRIDGE_PORT=9001
set PYTHONIOENCODING=utf-8

echo.
echo ========================================
echo  1) Make sure start_gcs.bat is running
echo  2) This opens Webots on the LQG world
echo  3) Press Play inside Webots
echo  Drone will AUTO-TAKEOFF to 3m
echo ========================================
echo.

if not exist "C:\Program Files\Webots\msys64\mingw64\bin\webotsw.exe" (
  echo Webots not found.
  pause
  exit /b 1
)

start "" "C:\Program Files\Webots\msys64\mingw64\bin\webotsw.exe" --mode=realtime "%~dp0webots\worlds\lqg_mavic_lab.wbt"
echo Webots launch requested.
pause
