@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title VY Call Center - Fly.io yayin

where flyctl >nul 2>&1
if errorlevel 1 (
  echo Fly CLI bulunamadi. flyctl kurulu olmali ve PATH'e eklenmis olmali.
  echo Kurulum: https://fly.io/docs/flyctl/install/
  pause
  exit /b 1
)

echo Fly.io hesabina giris kontrol ediliyor...
flyctl auth whoami >nul 2>&1
if errorlevel 1 flyctl auth login
if errorlevel 1 goto failed

echo.
set "VOLUME_FOUND="
for /f "delims=" %%V in ('flyctl volumes list --app vycallcenter-6vw9sg 2^>nul ^| findstr /i "vycallcenter_data"') do set "VOLUME_FOUND=1"
if not defined VOLUME_FOUND (
  echo Kalici ses/veritabani depolamasi icin 1 GB Fly volume gerekiyor.
  echo Fly volume kullanima gore ucretlidir; olusturmadan once Fly fiyatlarini kontrol edin.
  set /p CREATE_VOLUME=1 GB volume olusturulsun mu? (E/H): 
  if /i not "!CREATE_VOLUME!"=="E" exit /b 0
  flyctl volumes create vycallcenter_data --region fra --size 1 --app vycallcenter-6vw9sg --yes
  if errorlevel 1 goto failed
)
echo Kalici volume bulundu.
echo.
echo Ardindan Fly.io Environment Secrets bolumunde su degerleri ayarlayin:
echo VY_ADMIN_USERNAME, VY_ADMIN_PASSWORD, VY_SESSION_SECRET
echo API anahtarlarini da sadece Fly.io Secrets alanina ekleyin; .env GitHub'a yuklenmez.
echo.
set /p CONTINUE=Deploy baslatilsin mi? (E/H): 
if /i not "%CONTINUE%"=="E" exit /b 0

flyctl deploy --app vycallcenter-6vw9sg --ha=false
if errorlevel 1 goto failed

echo.
echo Deploy komutu tamamlandi. Durumu flyctl dashboard veya Fly.io Logs ekranindan kontrol edin.
pause
exit /b 0

:failed
echo Deploy basarisiz. Fly.io hata ciktilarini kontrol edin.
pause
exit /b 1
