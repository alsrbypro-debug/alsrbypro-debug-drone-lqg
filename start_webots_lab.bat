@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Autopilot LQG — Webots Lab

set NO_PROXY=127.0.0.1,localhost,::1
set no_proxy=127.0.0.1,localhost,::1
set HTTP_PROXY=
set HTTPS_PROXY=
set ALL_PROXY=

if exist ".venv\Scripts\python.exe" (
  set PY=%~dp0.venv\Scripts\python.exe
) else (
  set PY=python
)

echo.
echo ========================================
echo   Webots + Simulation Lab
echo ========================================
echo.

REM Ensure backend is up
netstat -ano | findstr ":8000" | findstr "LISTENING" >nul
if errorlevel 1 (
  echo [*] Starting API on :8000 ...
  start "LQG-API" /MIN cmd /c "cd /d "%~dp0backend" && "%PY%" -m uvicorn main:app --host 127.0.0.1 --port 8000"
  timeout /t 4 >nul
) else (
  echo [OK] API already on :8000
)

echo [*] Arming takeoff + opening simulation page...
"%PY%" -c "from pathlib import Path; import json,time; p=Path('webots/runtime'); p.mkdir(parents=True,exist_ok=True); (p/'flight_command.json').write_text(json.dumps({'type':'takeoff','action':'start','enabled':True,'target_x':-22,'target_y':-22,'target_z':3,'camera':'front','seq':1,'t':time.time()},indent=2),encoding='utf-8'); print('flight_command armed')"

start "" "http://127.0.0.1:8000/simulation.html"
echo.
echo Opened simulation.html
echo 1) Login if asked (researcher / admin)
echo 2) Click: تشغيل المحاكاة
echo 3) If stream stays offline: in Webots File - Reload World
echo.
pause
