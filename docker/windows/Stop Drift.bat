@echo off
setlocal
cd /d "%~dp0" || exit /b 1
docker compose -p drift-web -f compose.yaml down
if errorlevel 1 (
  echo Check Docker Desktop and try again.
  pause
  exit /b 1
)
