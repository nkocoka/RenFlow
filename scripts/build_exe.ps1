# Build dist/RenFlow.exe from source on Windows.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
python -m pip install --disable-pip-version-check -r requirements.txt pyinstaller
python -m PyInstaller --clean --noconfirm renflow.spec
Write-Host "Built: $Root\dist\RenFlow.exe"
