@echo off
title Autopilot LQG — Desktop GCS
cd /d "%~dp0"

set NO_PROXY=127.0.0.1,localhost,::1
set no_proxy=127.0.0.1,localhost,::1
set HTTP_PROXY=
set HTTPS_PROXY=
set ALL_PROXY=
set QTWEBENGINE_CHROMIUM_FLAGS=--proxy-server=direct://

call desktop\start_gcs.bat
