# PHPPilot — One-command installer for Sublime Text 4 (Windows PowerShell)
# Usage:
#   irm https://raw.githubusercontent.com/KalimeroMK/sublime-claude/main/install.ps1 | iex

$ErrorActionPreference = "Stop"
$RepoUrl = if ($env:PHPPILOT_REPO_URL) { $env:PHPPILOT_REPO_URL } else { "https://github.com/KalimeroMK/sublime-claude.git" }
$PackagesDir = if ($env:SUBLIME_PACKAGES_DIR) { $env:SUBLIME_PACKAGES_DIR } else { Join-Path $env:APPDATA "Sublime Text\Packages" }
$TargetDir = Join-Path $PackagesDir "PHPPilot"
$UserDir = Join-Path $PackagesDir "User"

New-Item -ItemType Directory -Force -Path $PackagesDir | Out-Null
New-Item -ItemType Directory -Force -Path $UserDir | Out-Null

Write-Host "==> Installing PHPPilot into: $TargetDir"

if (Test-Path (Join-Path $TargetDir ".git")) {
    git -C $TargetDir pull --ff-only
} else {
    if (Test-Path $TargetDir) { Remove-Item -Recurse -Force $TargetDir }
    git clone --depth 1 $RepoUrl $TargetDir
}

$PcSettings = Join-Path $UserDir "Package Control.sublime-settings"
$Data = @{ installed_packages = @("Package Control", "LSP", "LSP-intelephense") }
if (Test-Path $PcSettings) {
    try {
        $Existing = Get-Content $PcSettings -Raw | ConvertFrom-Json
        $List = [System.Collections.Generic.HashSet[string]]::new()
        foreach ($p in $Existing.installed_packages) { [void]$List.Add($p) }
        foreach ($w in @("Package Control", "LSP", "LSP-intelephense")) { [void]$List.Add($w) }
        $Existing.installed_packages = ($List | Sort-Object)
        $Existing | ConvertTo-Json -Depth 10 | Set-Content -Path $PcSettings -Encoding UTF8
    } catch {}
} else {
    $Data | ConvertTo-Json -Depth 10 | Set-Content -Path $PcSettings -Encoding UTF8
}

Write-Host "PHPPilot installed! Open Sublime Text 4 and press Ctrl+Alt+C."
