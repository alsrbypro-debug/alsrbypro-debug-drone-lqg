@echo off
title Autopilot LQG — Desktop GCS
cd /d "%~dp0.."

set NO_PROXY=127.0.0.1,localhost,::1
set no_proxy=127.0.0.1,localhost,::1
set HTTP_PROXY=
set HTTPS_PROXY=
set ALL_PROXY=
set QTWEBENGINE_CHROMIUM_FLAGS=--proxy-server=direct://

if exist ".venv\Scripts\python.exe" (
  set PY=.venv\Scripts\python.exe
) else (
  set PY=python
)

echo Using: %PY%
echo Starting embedded Ground Control Station...
"%PY%" desktop\gcs_launcher.py
if errorlevel 1 (
  echo.
  echo Failed. If PySide6 is missing, run:
  echo   .venv\Scripts\python.exe -m pip install PySide6
  pause
)
