<#
.SYNOPSIS
  Copy OpenSRE skills into an agent skills directory.
.EXAMPLE
  .\scripts\install.ps1
  .\scripts\install.ps1 -Group security -Target C:\work\proj\.claude\skills -Force
#>
param(
    [string]$Target = (Join-Path $HOME ".claude\skills"),
    [ValidateSet("", "core", "security")][string]$Group = "",
    [switch]$Force
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

# Read name/group pairs from catalog.yaml without a YAML module.
$skills = @()
$name = $null
foreach ($line in Get-Content (Join-Path $root "catalog.yaml")) {
    if ($line -match '^\s*-\s*name:\s*(\S+)') { $name = $Matches[1] }
    elseif ($line -match '^\s*group:\s*(\S+)' -and $name) {
        $skills += [pscustomobject]@{ Name = $name; Group = $Matches[1] }
        $name = $null
    }
}

New-Item -ItemType Directory -Force -Path $Target | Out-Null
$installed = 0
foreach ($s in $skills) {
    if ($Group -and $s.Group -ne $Group) { continue }
    $src = Join-Path $root "skills\$($s.Name)"
    $dest = Join-Path $Target $s.Name
    if ((Test-Path $dest) -and -not $Force) {
        $a = Get-FileHash (Join-Path $src "SKILL.md")
        $b = Get-FileHash (Join-Path $dest "SKILL.md") -ErrorAction SilentlyContinue
        if (-not $b -or $a.Hash -ne $b.Hash) {
            Write-Output "skip  $($s.Name) (installed copy differs; use -Force to overwrite)"
            continue
        }
    }
    if (Test-Path $dest) { Remove-Item -Recurse -Force $dest -Confirm:$false }
    Copy-Item -Recurse $src $dest
    Write-Output "ok    $($s.Name)"
    $installed++
}
Write-Output "Installed $installed skill(s) into $Target"
