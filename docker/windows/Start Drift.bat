@echo off
setlocal
cd /d "%~dp0" || exit /b 1
docker info >nul 2>&1
if errorlevel 1 (
  echo Start Docker Desktop in Linux container mode and try again.
  pause
  exit /b 1
)
docker image load --input drift-web.tar || goto failed
docker compose -p drift-web -f compose.yaml up --no-build --pull never --wait --wait-timeout 120 || goto failed
start "" "http://127.0.0.1:8765/"
exit /b 0
:failed
echo Check Docker Desktop, available disk space and whether port 8765 is free.
pause
exit /b 1
