$ErrorActionPreference = 'Stop'
$ProjectDir = $PSScriptRoot
$TempDir = Join-Path $ProjectDir '.tmp'
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null
$env:TEMP = $TempDir
$env:TMP = $TempDir
$env:PYTHONDONTWRITEBYTECODE = '1'

$Venv = Join-Path $ProjectDir '.venv'
$Python = Join-Path $Venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) {
    py -3.12 -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 (64-bit) with the Windows py launcher.' }
}

& $Python -B -c 'import sys; assert sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32'
if ($LASTEXITCODE -ne 0) { throw 'The host application requires Python 3.12 (64-bit).' }

& $Python -B -m pip install --disable-pip-version-check --no-cache-dir -r (Join-Path $ProjectDir 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }

$Model = Join-Path $ProjectDir 'hand_landmarker.task'
$ExpectedHash = 'FBC2A30080C3C557093B5DDFC334698132EB341044CCEE322CCF8BCF3607CDE1'
if ((Test-Path -LiteralPath $Model) -and (Get-FileHash -LiteralPath $Model).Hash -eq $ExpectedHash) {
    Write-Host 'Setup complete. Run start_hand_console.cmd.'
    exit 0
}

$Download = Join-Path $TempDir ("hand-landmarker-" + [Guid]::NewGuid().ToString('N') + '.task')
try {
    $ModelUri = 'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task'
    Invoke-WebRequest -UseBasicParsing -Uri $ModelUri -OutFile $Download
    if ((Get-FileHash -LiteralPath $Download).Hash -ne $ExpectedHash) {
        throw 'The downloaded MediaPipe hand model does not match the expected SHA-256.'
    }
    Move-Item -LiteralPath $Download -Destination $Model -Force
} finally {
    if (Test-Path -LiteralPath $Download) { Remove-Item -LiteralPath $Download }
}
Write-Host 'Setup complete. Run start_hand_console.cmd.'
