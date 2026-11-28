# Installs this skill for Codex and Claude Code (same copy for both), then verifies the two copies match the source.
# usage: powershell -ExecutionPolicy Bypass -File install.ps1
$ErrorActionPreference = "Stop"
$src = Join-Path $PSScriptRoot "travel-vlog-editor"
foreach ($dst in @("$HOME\.codex\skills\travel-vlog-editor", "$HOME\.claude\skills\travel-vlog-editor")) {
    New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
    robocopy $src $dst /MIR /XD __pycache__ local /XF *.pyc /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed for $dst (code $LASTEXITCODE)" }
    $diff = Compare-Object (Get-ChildItem $src -Recurse -File -Exclude *.pyc | Where-Object { $_.FullName -notmatch '__pycache__|\local\' } | ForEach-Object { $_.FullName.Substring($src.Length) + " " + (Get-FileHash $_.FullName).Hash }) `
                           (Get-ChildItem $dst -Recurse -File -Exclude *.pyc | Where-Object { $_.FullName -notmatch '__pycache__|\local\' } | ForEach-Object { $_.FullName.Substring($dst.Length) + " " + (Get-FileHash $_.FullName).Hash })
    if ($diff) { throw "installed copy differs from source: $dst" }
    Write-Host "installed: $dst"
}
