param(
    [switch]$AttachOnly
)

$ErrorActionPreference = "Stop"
$GameExe = "C:\Program Files (x86)\Steam\steamapps\common\UmamusumePrettyDerby_Jpn\UmamusumePrettyDerby_Jpn.exe"
$Frida = "C:\Users\C_rrptd\AppData\Local\Programs\Python\Python312\Scripts\frida.exe"
$HookScript = Join-Path $PSScriptRoot "frida_connect.js"

if (-not (Test-Path $Frida)) {
    throw "Frida not found at $Frida"
}

if ($AttachOnly) {
    & $Frida -n "UmamusumePrettyDerby_Jpn.exe" -l $HookScript
} else {
    Start-Process -FilePath $GameExe
    Start-Sleep -Seconds 3
    & $Frida -n "UmamusumePrettyDerby_Jpn.exe" -l $HookScript
}
