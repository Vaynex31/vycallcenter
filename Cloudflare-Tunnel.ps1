param([switch]$Stop)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$dataDir = Join-Path $root 'data'
$pidFile = Join-Path $dataDir 'cloudflare-tunnel.pid'
$outFile = Join-Path $dataDir 'cloudflare-tunnel.log'
$errFile = Join-Path $dataDir 'cloudflare-tunnel-error.log'
$urlFile = Join-Path $dataDir 'cloudflare-tunnel-url.txt'
$cloudflared = Join-Path $env:LOCALAPPDATA 'Programs\cloudflared\cloudflared.exe'

if ($Stop) {
    if (-not (Test-Path -LiteralPath $pidFile)) {
        Write-Output 'Cloudflare Tunnel icin calisan PID kaydi yok.'
        exit 0
    }
    $id = 0
    if ([int]::TryParse((Get-Content -LiteralPath $pidFile -Raw), [ref]$id)) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$id" -ErrorAction SilentlyContinue
        if ($proc -and $proc.ExecutablePath -eq $cloudflared -and $proc.CommandLine -like '*127.0.0.1:8001*') {
            Stop-Process -Id $id -Force
            Write-Output 'Cloudflare Tunnel durduruldu.'
        } else {
            Write-Output 'PID kaydi artik bu Cloudflare Tunnel surecine ait degil; baska islem durdurulmadi.'
        }
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $urlFile -Force -ErrorAction SilentlyContinue
    exit 0
}

if (-not (Test-Path -LiteralPath $cloudflared)) {
    throw "cloudflared bulunamadi: $cloudflared"
}
try {
    $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8001/api/health' -TimeoutSec 3
    if (-not $health.ok -or $health.version -ne '3.0.0') { throw 'Uygulama hazir degil.' }
} catch {
    throw 'VY CALL CENTER 8001 portunda calismiyor. Once Baslat.bat dosyasini acip tekrar deneyin.'
}

$publicUrl = ''
$savedPid = 0
if ((Test-Path -LiteralPath $pidFile) -and [int]::TryParse((Get-Content -LiteralPath $pidFile -Raw), [ref]$savedPid)) {
    $existing = Get-CimInstance Win32_Process -Filter "ProcessId=$savedPid" -ErrorAction SilentlyContinue
    if ($existing -and $existing.ExecutablePath -eq $cloudflared -and $existing.CommandLine -like '*127.0.0.1:8001*') {
        foreach ($file in @($outFile, $errFile)) {
            if (Test-Path -LiteralPath $file) {
                $content = Get-Content -LiteralPath $file -Raw -ErrorAction SilentlyContinue
                if ($content -match 'https://[a-z0-9-]+\.trycloudflare\.com') { $publicUrl = $Matches[0]; break }
            }
        }
    }
}

if (-not $publicUrl) {
    New-Item -ItemType Directory -Path $dataDir -Force | Out-Null
    Remove-Item -LiteralPath $outFile, $errFile -Force -ErrorAction SilentlyContinue
    $process = Start-Process -FilePath $cloudflared `
        -ArgumentList @('tunnel', '--url', 'http://127.0.0.1:8001', '--no-autoupdate') `
        -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput $outFile `
        -RedirectStandardError $errFile -PassThru
    Set-Content -LiteralPath $pidFile -Value $process.Id -NoNewline

    for ($i = 0; $i -lt 45; $i++) {
        Start-Sleep -Seconds 1
        if ($process.HasExited) { throw "cloudflared eristi. data\cloudflare-tunnel-error.log dosyasina bakin." }
        foreach ($file in @($outFile, $errFile)) {
            if (Test-Path -LiteralPath $file) {
                $content = Get-Content -LiteralPath $file -Raw -ErrorAction SilentlyContinue
                if ($content -match 'https://[a-z0-9-]+\.trycloudflare\.com') { $publicUrl = $Matches[0]; break }
            }
        }
        if ($publicUrl) { break }
    }
}

if (-not $publicUrl) { throw 'Tünel adresi alınamadı. data\cloudflare-tunnel-error.log dosyasını kontrol edin.' }
Set-Content -LiteralPath $urlFile -Value $publicUrl -NoNewline
Write-Output "Yayin adresi: $publicUrl"
Write-Output 'Bu gecici Cloudflare adresi, tunnel islemi calisirken erisilebilir.'
Start-Process $publicUrl
