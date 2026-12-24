# SecurityAI - OFFLINE installer
# Installs every dependency from the bundled wheels\ folder. No internet needed.
#
#   powershell -ExecutionPolicy Bypass -File .\install-offline.ps1
#   powershell -ExecutionPolicy Bypass -File .\install-offline.ps1 -Python "C:\python312\python.exe"
#
# Requires: Python 3.12 x64 (the wheels are cp312 / win_amd64 specific).
# On a different Python version this will fail - use setup.ps1 with internet instead.

param(
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$Root   = Split-Path -Parent $MyInvocation.MyCommand.Path
$Venv   = Join-Path $Root ".venv"
$VenvPy = Join-Path $Venv "Scripts\python.exe"
$Wheels = Join-Path $Root "wheels"

Write-Host "`n=== SecurityAI offline install ===" -ForegroundColor Cyan
Write-Host "Project : $Root"

if (-not (Test-Path -LiteralPath $Wheels)) {
    Write-Host "[!] wheels\ folder is missing - nothing to install from." -ForegroundColor Red
    exit 1
}
$whl = @(Get-ChildItem -LiteralPath $Wheels -Filter *.whl)
Write-Host "Wheels  : $($whl.Count) packages, $([math]::Round(($whl | Measure-Object Length -Sum).Sum/1MB,0)) MB"
if ($whl.Count -lt 40) {
    Write-Host "[!] Only $($whl.Count) wheels present - the set looks incomplete." -ForegroundColor Yellow
}

# ── locate a cp312 interpreter ───────────────────────────────
if (Test-Path -LiteralPath $VenvPy) {
    Write-Host "venv    : already present, reusing" -ForegroundColor DarkGray
    $Base = $VenvPy
} else {
    $Candidates = @()
    if ($Python) { $Candidates += $Python }
    $Found = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($Found) { $Candidates += $Found.Source }
    $Found = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($Found) { $Candidates += $Found.Source }
    foreach ($v in @("312","313","311","310")) {
        $Candidates += "$env:LOCALAPPDATA\Programs\Python\Python$v\python.exe"
        $Candidates += "C:\Python$v\python.exe"
        $Candidates += "C:\Program Files\Python$v\python.exe"
    }
    $Candidates = $Candidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) }

    $Base = $null
    foreach ($c in $Candidates) {
        if ($c -like "*WindowsApps*") { continue }
        $probe = & $c -c "import sys,platform; print('%d.%d|%s' % (*sys.version_info[:2], platform.architecture()[0]))" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $probe) { continue }
        $parts = $probe.Trim().Split('|')
        if ($parts[0] -ne "3.12") {
            Write-Host "  (skipping $c - $($parts[0]) $($parts[1]); wheels are cp312 only)" -ForegroundColor DarkGray
            continue
        }
        if ($parts[1] -ne "64bit") {
            Write-Host "  (skipping $c - 32-bit, wheels are win_amd64)" -ForegroundColor DarkGray
            continue
        }
        $Base = $c; break
    }

    if (-not $Base) {
        Write-Host "`n[!] Could not find Python 3.12 64-bit." -ForegroundColor Red
        Write-Host "    These wheels are built for cp312 / win_amd64 and will not install elsewhere."
        Write-Host '    Either install Python 3.12 from python.org, or pass it explicitly:'
        Write-Host '      .\install-offline.ps1 -Python "D:\Python312\python.exe"'
        Write-Host "`n    If the target machine has internet, use setup.ps1 instead - it adapts."
        exit 1
    }

    Write-Host "python  : $Base"
    & $Base -m venv $Venv
    if ($LASTEXITCODE -ne 0) { Write-Host "[!] venv creation failed" -ForegroundColor Red; exit 1 }
}

# ── bootstrap pip from the local wheel, then install everything ──
Write-Host "`n--- Installing from wheels (no network) ---" -ForegroundColor Yellow
& $VenvPy -m pip install --no-index --find-links $Wheels --upgrade pip setuptools wheel
& $VenvPy -m pip install --no-index --find-links $Wheels -r (Join-Path $Root "requirements.txt")

if ($LASTEXITCODE -ne 0) {
    Write-Host "`n[!] Offline install failed." -ForegroundColor Red
    Write-Host "    Most likely cause: the target Python is not 3.12 64-bit."
    exit 1
}

Write-Host "`n--- Smoke test ---" -ForegroundColor Yellow
Push-Location $Root
& $VenvPy app.py --list
Pop-Location

Write-Host "`nDone. Start with:  .\run.ps1 --source 0" -ForegroundColor Green
