# SecurityAI launcher - forwards all arguments to app.py
#   .\run.ps1                       interactive menu
#   .\run.ps1 -models all           every model on the webcam
#   .\run.ps1 -image D:\test.jpg    single image
#   .\run.ps1 -bench                speed test

$ErrorActionPreference = "Continue"
$Root   = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $VenvPy)) {
    Write-Host "[!] Virtual environment missing. Run setup.ps1 first." -ForegroundColor Red
    exit 1
}

Push-Location $Root
& $VenvPy app.py @args
$code = $LASTEXITCODE
Pop-Location
exit $code
