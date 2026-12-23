# Build the ai-to-id Windows desktop application (one-folder, windowed) and run a smoke test.
# Usage:  powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot

# Resolve Python dynamically: optional AI_TO_ID_PYTHON override, then the
# Windows Python launcher (3.12), then python on PATH. No machine-specific path.
$PythonExe = $env:AI_TO_ID_PYTHON
$PythonArgs = @()
if (-not $PythonExe) {
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) {
        $PythonExe = $launcher.Source
        $PythonArgs = @("-3.12")
    } else {
        $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
        if ($pythonCmd) { $PythonExe = $pythonCmd.Source }
    }
}
if (-not $PythonExe) {
    throw "Python 3.12 was not found. Install Python 3.12 with requirements.txt packages, or set AI_TO_ID_PYTHON to the python.exe path."
}

Set-Location $ProjectRoot

# Keep caches out of the bundled data files and the repository.
Get-ChildItem -Path $ProjectRoot -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notmatch '\\dist\\' -and $_.FullName -notmatch '\\\.git\\' } |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

& $PythonExe @PythonArgs -X utf8 -m PyInstaller --noconfirm --clean ai-to-id.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed ($LASTEXITCODE)" }

$DistRoot = Join-Path $ProjectRoot "dist\AI2ID Studio"
$Exe = Join-Path $DistRoot "AI2ID Studio.exe"
if (-not (Test-Path $Exe)) { throw "Built executable not found: $Exe" }

# Runtime leftovers must never ship inside the distribution.
foreach ($junk in @((Join-Path $DistRoot "workspace"), (Join-Path $DistRoot "_internal\adapters\__pycache__"))) {
    if (Test-Path $junk) { Remove-Item -Recurse -Force $junk }
}
Get-ChildItem -Path $DistRoot -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

# The packaged --smoke-test uses an isolated temporary config/workspace, so it
# does not write into the distribution folder or the user's profile.
$env:QT_QPA_PLATFORM = "offscreen"
$p = Start-Process -FilePath $Exe -ArgumentList "--smoke-test" -PassThru -Wait -NoNewWindow
if ($p.ExitCode -ne 0) { throw "Packaged smoke test failed with exit code $($p.ExitCode)" }

# Remove intermediates; the working distribution remains in dist\.
if (Test-Path (Join-Path $ProjectRoot "build")) { Remove-Item -Recurse -Force (Join-Path $ProjectRoot "build") }

Write-Host "Build OK: $Exe"
Write-Host "Size: $([math]::Round((Get-ChildItem $DistRoot -Recurse -File | Measure-Object Length -Sum).Sum / 1MB, 1)) MB"
