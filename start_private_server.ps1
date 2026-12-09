param(
    [switch]$OpenAdmin,
    [switch]$ServerOnly
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$PyExe = Join-Path $Root ".venv\Scripts\python.exe"
$GameExe = "C:\Program Files (x86)\Steam\steamapps\common\UmamusumePrettyDerby_Jpn\UmamusumePrettyDerby_Jpn.exe"
$Frida = "C:\Users\C_rrptd\AppData\Local\Programs\Python\Python312\Scripts\frida.exe"
$HookScript = Join-Path $Root "client\frida_connect.js"

if (-not (Test-Path $PyExe)) { throw "Python venv not found at $PyExe" }

# 1. Free port 8000 if stale server is running
Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }

# 1b. Proxy missing/empty asset bundles from the real CDN (the server reads this env var)
if (-not $env:UMAPS_CDN_VERSION) { $env:UMAPS_CDN_VERSION = "10021450" }

# 2. Start private server in background
Write-Host "[umaps] Starting private server on http://127.0.0.1:8000 ..."
$ServerProc = Start-Process -FilePath $PyExe -ArgumentList "-m", "server" -WorkingDirectory $Root -PassThru

try {
    # Wait until /health is ready
    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        try {
            $resp = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -UseBasicParsing -TimeoutSec 1
            if ($resp.StatusCode -eq 200) { $ready = $true; break }
        } catch {
            Start-Sleep -Milliseconds 300
        }
    }
    if (-not $ready) { throw "Private server failed to start on http://127.0.0.1:8000" }
    Write-Host "[umaps] Server ready. Admin UI: http://127.0.0.1:8000/admin"

    if ($OpenAdmin) {
        Start-Process "http://127.0.0.1:8000/admin"
    }

    if ($ServerOnly) {
        Wait-Process -Id $ServerProc.Id
    } else {
        if (-not (Test-Path $Frida)) { throw "Frida not found at $Frida" }

        # Clean up any leftover game/crash-handler processes to avoid single-instance error
        Get-Process -Name "UmamusumePrettyDerby_Jpn*", "UnityCrashHandler64" -ErrorAction SilentlyContinue |
            Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds 500

        Write-Host "[umaps] Launching via Steam (AppID 3564400)..."
        Start-Process "steam://rungameid/3564400"

        $gameProc = $null
        for ($i = 0; $i -lt 40; $i++) {
            $gameProc = Get-Process -Name "UmamusumePrettyDerby_Jpn" -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($gameProc) { break }
            Start-Sleep -Milliseconds 500
        }
        if (-not $gameProc) { throw "Timed out waiting for UmamusumePrettyDerby_Jpn.exe to start" }

        Write-Host "[umaps] Attaching Frida to PID $($gameProc.Id)..."
        & $Frida -p $gameProc.Id -l $HookScript
    }
} finally {
    if ($ServerProc -and -not $ServerProc.HasExited) {
        Write-Host "[umaps] Stopping private server (PID $($ServerProc.Id))..."
        Stop-Process -Id $ServerProc.Id -Force -ErrorAction SilentlyContinue
    }
}
