# SecurityAI - one-time environment setup
# Creates a .venv next to this script and installs the pinned dependencies.
# Safe to re-run; it only writes inside its own folder.
#
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Python "C:\path\to\python.exe"

param(
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$Root   = Split-Path -Parent $MyInvocation.MyCommand.Path
$Venv   = Join-Path $Root ".venv"
$VenvPy = Join-Path $Venv "Scripts\python.exe"

Write-Host "`n=== SecurityAI setup ===" -ForegroundColor Cyan
Write-Host "Project : $Root"

# Find a usable interpreter: explicit flag, existing venv, then a real system Python.
if (Test-Path -LiteralPath $VenvPy) {
    Write-Host "venv    : already present, reusing" -ForegroundColor DarkGray
    $Base = $VenvPy
} else {
    $Candidates = @()
    if ($Python) { $Candidates += $Python }

    $Found = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($Found) { $Candidates += $Found.Source }
    $Found = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($Found) { $Candidates += "$($Found.Source)" }

    foreach ($v in @("313","312","311","310")) {
        $Candidates += "$env:LOCALAPPDATA\Programs\Python\Python$v\python.exe"
        $Candidates += "C:\Python$v\python.exe"
        $Candidates += "C:\Program Files\Python$v\python.exe"
    }

    $Candidates = $Candidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) }

    $Base = $null
    foreach ($c in $Candidates) {
        # The Microsoft Store alias is a stub that only prints a message.
        if ($c -like "*WindowsApps*") { continue }
        $probe = & $c -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $probe) { continue }
        $ver = [version]$probe.Trim()
        # ultralytics/torch need 3.9+; 3.13 wheels were still thin at pin time.
        if ($ver.Major -eq 3 -and $ver.Minor -ge 9 -and $ver.Minor -le 12) { $Base = $c; break }
        Write-Host "  (skipping $c - Python $probe out of range 3.9-3.12)" -ForegroundColor DarkGray
    }

    if (-not $Base) {
        Write-Host "`n[!] No usable Python 3.9-3.12 found." -ForegroundColor Red
        if ((Get-Command python.exe -ErrorAction SilentlyContinue) -like "*WindowsApps*") {
            Write-Host "    Note: 'python' on PATH is the Microsoft Store stub, not a real interpreter."
        }
        Write-Host "    Fix: install Python 3.11 or 3.12 from python.org (tick 'Add to PATH'), then re-run,"
        Write-Host "    or pass an interpreter you already have:"
        Write-Host '      .\setup.ps1 -Python "D:\some\python.exe"'
        exit 1
    }

    Write-Host "python  : $Base"
    & $Base -m venv $Venv
    if ($LASTEXITCODE -ne 0) { Write-Host "[!] venv creation failed" -ForegroundColor Red; exit 1 }
}

Write-Host "`n--- Installing dependencies (about 300 MB download) ---" -ForegroundColor Yellow
& $VenvPy -m pip install --upgrade pip
& $VenvPy -m pip install -r (Join-Path $Root "requirements.txt")

if ($LASTEXITCODE -ne 0) {
    Write-Host "`n[!] pip install failed. Check your internet connection." -ForegroundColor Red
    exit 1
}

Write-Host "`n--- Smoke test ---" -ForegroundColor Yellow
Push-Location $Root
& $VenvPy app.py --list
Pop-Location

Write-Host "`nDone. Start the monitor with:  .\run.ps1" -ForegroundColor Green
