<#
.SYNOPSIS
    Safe uninstaller for the MARCUS Windows global launcher (marcus.cmd).
    Removes only MARCUS-managed launcher files and its own User PATH entry.
#>
param(
    [string]$InstallDir = "",
    [switch]$SkipPathUpdate
)

$ErrorActionPreference = "Stop"

if (-not $InstallDir) {
    $LocalApp = $env:LOCALAPPDATA
    if (-not $LocalApp) {
        $LocalApp = Join-Path $env:USERPROFILE "AppData\Local"
    }
    $InstallDir = Join-Path $LocalApp "Programs\MARCUS\bin"
}

$ShimPath = Join-Path $InstallDir "marcus.cmd"
if (Test-Path $ShimPath) {
    $Raw = Get-Content -Path $ShimPath -Raw -ErrorAction SilentlyContinue
    if ($Raw -match "MARCUS_LAUNCHER_MANAGED") {
        Remove-Item -Path $ShimPath -Force
        Write-Output "Removed MARCUS launcher: $ShimPath"
    } else {
        Write-Warning "Skipped removing $ShimPath because it is not MARCUS-managed."
    }
}

# Remove empty bin / MARCUS parent directories only if empty
if (Test-Path $InstallDir) {
    $Remaining = Get-ChildItem -Path $InstallDir -Force -ErrorAction SilentlyContinue
    if (-not $Remaining) {
        Remove-Item -Path $InstallDir -Force
        $ParentDir = Split-Path -Parent $InstallDir
        if ($ParentDir -and (Test-Path $ParentDir)) {
            $ParentRem = Get-ChildItem -Path $ParentDir -Force -ErrorAction SilentlyContinue
            if (-not $ParentRem) {
                Remove-Item -Path $ParentDir -Force
            }
        }
    }
}

if (-not $SkipPathUpdate) {
    $CurrentUserPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($CurrentUserPath) {
        $NormInstall = $InstallDir.TrimEnd("\").ToLowerInvariant()
        $Filtered = @($CurrentUserPath -split ";" | Where-Object {
            $_ -and ($_.Trim() -ne "") -and ($_.TrimEnd("\").ToLowerInvariant() -ne $NormInstall)
        })
        [Environment]::SetEnvironmentVariable("Path", ($Filtered -join ";"), "User")
        Write-Output "Removed $InstallDir from User PATH."
    }
}
