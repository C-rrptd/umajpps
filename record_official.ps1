$ErrorActionPreference = "Stop"
$Py312 = "C:\Users\C_rrptd\AppData\Local\Programs\Python\Python312\python.exe"
$Script = Join-Path $PSScriptRoot "client\record_official.py"

Get-Process -Name "UmamusumePrettyDerby_Jpn*", "UnityCrashHandler64" -ErrorAction SilentlyContinue |
    Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 500

& $Py312 $Script
