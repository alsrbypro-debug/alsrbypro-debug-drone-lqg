@echo off
chcp 65001 >nul
cd /d "%~dp0"

set NO_PROXY=127.0.0.1,localhost,::1
set no_proxy=127.0.0.1,localhost,::1
set HTTP_PROXY=
set HTTPS_PROXY=
set ALL_PROXY=
set http_proxy=
set https_proxy=
set all_proxy=

if exist ".venv\Scripts\python.exe" (
  set PY=%~dp0.venv\Scripts\python.exe
) else (
  set PY=python
)

cd /d "%~dp0backend"
set PORT=8000

echo.
echo ========================================
echo   AUTOPILOT LQG LAB - Server Starter
echo ========================================
echo Using: %PY%
echo.

netstat -ano | findstr ":8000" | findstr "LISTENING" >nul
if %errorlevel%==0 (
    echo [!] Port 8000 is already in use — checking version...
    powershell -NoProfile -Command "$env:NO_PROXY='127.0.0.1,localhost'; try { $r=Invoke-RestMethod 'http://127.0.0.1:8000/api/health' -TimeoutSec 3; if($r.version -like '3.*'){ exit 0 } else { Write-Host ('Old server version: ' + $r.version); exit 2 } } catch { exit 1 }"
    if %errorlevel%==0 (
        echo [OK] Autopilot v3 server already running.
        echo Open: http://127.0.0.1:8000/login.html
        start "" "http://127.0.0.1:8000/login.html"
        pause
        exit /b 0
    )
    if %errorlevel%==2 (
        echo [*] Stopping outdated server on :8000 ...
        for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000" ^| findstr LISTENING') do taskkill /F /PID %%a >nul 2>&1
        timeout /t 2 >nul
    ) else (
        echo [*] Port busy but health failed — switching to 8080
        set PORT=8080
    )
)

echo Starting Autopilot v3 on http://127.0.0.1:%PORT%/login.html
echo Username: researcher / Password: admin
echo.
start "" "http://127.0.0.1:%PORT%/login.html"
"%PY%" -m uvicorn main:app --host 127.0.0.1 --port %PORT%
pause
