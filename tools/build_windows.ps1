# Builds the Windows app and zips it.  Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1
# Uses a SHORT work path (C:\cb) because PyInstaller fails on long paths (WinError 206).
param([string]$Work = "C:\cb")
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory $Work -Force | Out-Null
Copy-Item "$repo\clipper-app\*.py" $Work -Force
Copy-Item "$repo\clipper-app\ShortsClipper.spec" $Work -Force
Push-Location $Work
python -m PyInstaller ShortsClipper.spec --noconfirm --distpath "$Work\dist" --workpath "$Work\build"
Pop-Location
$app = "$Work\dist\ShortsClipper"
$ff = Get-Command ffmpeg -ErrorAction Stop; $fp = Get-Command ffprobe -ErrorAction Stop
New-Item -ItemType Directory "$app\ffmpeg" -Force | Out-Null
Copy-Item $ff.Source "$app\ffmpeg\ffmpeg.exe" -Force; Copy-Item $fp.Source "$app\ffmpeg\ffprobe.exe" -Force
if (Test-Path "$repo\README-app.txt") { Copy-Item "$repo\README-app.txt" "$app\README.txt" -Force }
$zip = "$Work\ShortsClipper-win.zip"; if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $app -DestinationPath $zip -CompressionLevel Optimal
Write-Host ("Done: {0}  ({1:N0} MB)" -f $zip, ((Get-Item $zip).Length / 1MB))
Write-Host "Upload with:  gh release upload v1.0 $zip --repo Asad2244/shorts-clipper --clobber"
