@echo off
setlocal
cd /d "%~dp0"
title VY SPEECH AI

set "APP_URL=http://127.0.0.1:8001"
set "PYTHON=%~dp0.venv\Scripts\python.exe"

if /i "%~1"=="durdur" goto stop
if not exist ".env" (
  echo .env dosyasi bulunamadi. Proje klasorundeki .env dosyasini kontrol edin.
  pause
  exit /b 1
)
if not exist "%PYTHON%" (
  echo Python sanal ortami hazirlaniyor...
  py -m venv .venv
  if errorlevel 1 goto setup_failed
)
"%PYTHON%" -c "import uvicorn, tzdata, cryptography, pymysql" >nul 2>&1
if errorlevel 1 (
  echo Gerekli paketler bu projeye kuruluyor...
  "%PYTHON%" -m pip install -r requirements.txt
  if errorlevel 1 goto setup_failed
)

powershell.exe -NoProfile -Command "try { $r=Invoke-RestMethod -UseBasicParsing -TimeoutSec 2 'http://127.0.0.1:8001/api/health'; if($r.ok -eq $true -and $r.version -eq '3.0.0'){exit 0} } catch {}; exit 1" >nul 2>&1
if not errorlevel 1 goto already_running

if not exist "data" mkdir "data"
echo VY SPEECH AI bu proje klasorunden baslatiliyor...
powershell.exe -NoProfile -Command "$root=(Get-Location).Path; $python=Join-Path $root '.venv\Scripts\python.exe'; $out=Join-Path $root 'data\server.log'; $err=Join-Path $root 'data\server-error.log'; $args=@('-m','uvicorn','app.main:app','--host','0.0.0.0','--port','8001','--env-file','.env'); $p=Start-Process -FilePath $python -ArgumentList $args -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err -PassThru; Set-Content -Path (Join-Path $root 'data\server.pid') -Value $p.Id"
if errorlevel 1 goto start_failed

set "SERVER_READY="
for /l %%i in (1,1,30) do (
  powershell.exe -NoProfile -Command "try { $r=Invoke-RestMethod -UseBasicParsing -TimeoutSec 2 'http://127.0.0.1:8001/api/health'; if($r.ok -eq $true -and $r.version -eq '3.0.0'){exit 0} } catch {}; exit 1" >nul 2>&1
  if not errorlevel 1 set "SERVER_READY=1"
  if defined SERVER_READY goto ready
  timeout /t 1 /nobreak >nul
)
goto start_failed

:already_running
echo VY SPEECH AI zaten calisiyor.
goto open_site

:ready
echo Sunucu arka planda acildi. Bu pencereyi kapatsaniz da calismaya devam eder.

:open_site
start "" "%APP_URL%"
echo Bu bilgisayar: %APP_URL%
echo Ayni Wi-Fi'daki diger bilgisayarlarda http://BU-BILGISAYARIN-IP:8001 adresini kullanin.
for /f "tokens=2 delims=:" %%A in ('ipconfig ^| findstr /i "IPv4"') do echo Yerel ag IP: %%A
where tailscale >nul 2>&1
if not errorlevel 1 (
  for /f "delims=" %%A in ('tailscale ip -4 2^>nul') do echo Uzaktan Tailscale URL: http://%%A:8001
)
echo Sunucuyu durdurmak icin bu dosyayi durdur parametresiyle calistirin: Baslat.bat durdur
exit /b 0

:setup_failed
echo Kurulum basarisiz. Python kurulumunu veya internet baglantisini kontrol edin.
pause
exit /b 1

:start_failed
echo Sunucu baslatilamadi. data\server-error.log dosyasini kontrol edin.
if exist "data\server-error.log" type "data\server-error.log"
pause
exit /b 1

:stop
if not exist "data\server.pid" (
  echo Calisan VY sunucusu icin PID kaydi bulunamadi.
  exit /b 0
)
powershell.exe -NoProfile -Command "$root=(Get-Location).Path; $f=Join-Path $root 'data\server.pid'; $raw=Get-Content $f -ErrorAction SilentlyContinue; $id=0; if([int]::TryParse([string]$raw,[ref]$id)){ $p=Get-CimInstance Win32_Process -Filter ('ProcessId='+$id) -ErrorAction SilentlyContinue; if($p -and $p.CommandLine -like '*uvicorn app.main:app*' -and $p.CommandLine -like '*--port 8001*'){ taskkill.exe /PID $id /T /F | Out-Null; Remove-Item $f -Force -ErrorAction SilentlyContinue; Write-Output 'VY SPEECH AI durduruldu.'; exit 0 } }; Remove-Item $f -Force -ErrorAction SilentlyContinue; Write-Output 'PID gecersiz veya baska bir prosese ait; guvenlik icin durdurulmadi.'"
exit /b 0


