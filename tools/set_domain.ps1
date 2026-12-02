# Changes the public address used inside the site (canonical links, sitemap, structured data, robots).
# Example (site lives in a folder of your main site):
#   powershell -ExecutionPolicy Bypass -File tools\set_domain.ps1 -Base "https://yoursite.com/clipper"
# Example (own subdomain):
#   powershell -ExecutionPolicy Bypass -File tools\set_domain.ps1 -Base "https://clipper.yoursite.com"
# All page links and files inside the site are relative, so the folder can be uploaded anywhere.
param([Parameter(Mandatory = $true)][string]$Base, [string]$Old = "https://clipper.goodmoneysource.com")
$Base = $Base.TrimEnd("/")
$repo = Split-Path -Parent $PSScriptRoot
$n = 0
Get-ChildItem "$repo\clipper-site" -Recurse -Include *.html, *.xml, *.txt, *.js | Where-Object { $_.FullName -notmatch "\\vendor\\" } | ForEach-Object {
    $t = [IO.File]::ReadAllText($_.FullName)
    if ($t.Contains($Old)) { [IO.File]::WriteAllText($_.FullName, $t.Replace($Old, $Base), (New-Object Text.UTF8Encoding $false)); $n++ }
}
Write-Host "Updated $n file(s) to $Base"
Write-Host "Note: search engines read robots.txt only from the main domain root. If you use a folder, add this line to the main site's robots.txt:  Sitemap: $Base/sitemap.xml"
