# Write GITHUB_URL.txt from the configured remote (run after git push).
$ErrorActionPreference = "Stop"
$raw = (git remote get-url origin).Trim()
if (-not $raw) { throw "no 'origin' remote; run: git remote add origin <url>" }
$url = $raw -replace '\.git$', ''

$utf8 = [System.Text.UTF8Encoding]::new($false)

# repo root: URL + the path of the submitted work inside this repository
[System.IO.File]::WriteAllText((Join-Path $PSScriptRoot "GITHUB_URL.txt"), "$url`npdf-literature-parser`n", $utf8)

# submission package root: the work is the whole directory, so the URL alone is enough
[System.IO.File]::WriteAllText((Join-Path $PSScriptRoot "pdf-literature-parser\GITHUB_URL.txt"), "$url`n", $utf8)

Write-Host "wrote GITHUB_URL.txt -> $url"
Get-Content (Join-Path $PSScriptRoot "GITHUB_URL.txt")
