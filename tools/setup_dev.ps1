# One-time setup of a fresh Windows PC for developing/building Shorts Clipper.
# Run in PowerShell:  powershell -ExecutionPolicy Bypass -File tools\setup_dev.ps1
$ErrorActionPreference = "Continue"
function Need($cmd, $id) { if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { Write-Host "Installing $id ..."; winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements --disable-interactivity } else { Write-Host "$cmd already installed" } }
Need python Python.Python.3.12
Need git Git.Git
Need ffmpeg Gyan.FFmpeg
winget install --id Microsoft.VCRedist.2015+.x64 -e --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
Write-Host "Close this window, open a NEW PowerShell, then run: python -m pip install -r requirements.txt"
