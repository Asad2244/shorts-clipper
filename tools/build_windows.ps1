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
# ffprobe is not shipped: the app reads file info with ffmpeg itself.
# Prefer the small "essentials" ffmpeg build (~105 MB) if it was downloaded to C:\sc\dl\ff, else use the one on PATH.
$ess = Get-ChildItem "C:\sc\dl\ff" -Recurse -Filter ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1
$ffSrc = if ($ess) { $ess.FullName } else { (Get-Command ffmpeg -ErrorAction Stop).Source }
New-Item -ItemType Directory "$app\ffmpeg" -Force | Out-Null
Copy-Item $ffSrc "$app\ffmpeg\ffmpeg.exe" -Force
if (Test-Path "$repo\README-app.txt") { Copy-Item "$repo\README-app.txt" "$app\README.txt" -Force }
$zip = "$Work\ShortsClipper-win.zip"; if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $app -DestinationPath $zip -CompressionLevel Optimal
Write-Host ("Done: {0}  ({1:N0} MB)" -f $zip, ((Get-Item $zip).Length / 1MB))
$iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
if (Test-Path $iscc) {
  & $iscc "/DAppDir=$app" "/DOutDir=$Work" "$repo\tools\ShortsClipper.iss" | Select-Object -Last 3
  Write-Host "Upload with:  gh release upload v1.0 $Work\ShortsClipper-Setup.exe --repo Asad2244/shorts-clipper --clobber"
} else {
  Write-Host "Upload with:  gh release upload v1.0 $zip --repo Asad2244/shorts-clipper --clobber"
}
