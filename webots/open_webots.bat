@echo off
chcp 65001 >nul
set WEBOTS_HOME=C:\Program Files\Webots
set PATH=%WEBOTS_HOME%\msys64\mingw64\bin;%WEBOTS_HOME%\msys64\usr\bin;%PATH%

reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings" /v ProxyEnable /t REG_DWORD /d 0 /f >nul

start "" "%WEBOTS_HOME%\msys64\mingw64\bin\webotsw.exe" --mode=realtime "%~dp0worlds\lqg_mavic_lab.wbt"

timeout /t 5 /nobreak >nul
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings" /v ProxyEnable /t REG_DWORD /d 1 /f >nul

echo Webots launched.
pause
