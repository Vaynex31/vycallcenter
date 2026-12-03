@echo off
setlocal
cd /d "%~dp0"
title VY CALL CENTER - Cloudflare Tunnel
if /i "%~1"=="durdur" goto stop
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Cloudflare-Tunnel.ps1"
if errorlevel 1 (
  echo.
  echo Tunnel baslatilamadi. Mesaji ve data\cloudflare-tunnel-error.log dosyasini kontrol edin.
  pause
  exit /b 1
)
echo.
echo Tunnel arka planda calisiyor. Durdurmak icin bu dosyayi durdur parametresiyle calistirin.
pause
exit /b 0
:stop
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Cloudflare-Tunnel.ps1" -Stop
pause
exit /b 0
