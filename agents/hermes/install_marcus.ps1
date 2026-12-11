<#
.SYNOPSIS
    Idempotent Windows user-level installer for the MARCUS global CLI launcher (marcus.cmd).
#>
param(
    [string]$InstallDir = "",
    [string]$RepoRoot = "",
    [string]$PythonExe = "",
    [switch]$SkipPathUpdate
)

$ErrorActionPreference = "Stop"

if (-not $RepoRoot) {
    $RepoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
}
$RepoRoot = (Resolve-Path $RepoRoot).Path
$EntryPoint = Join-Path $RepoRoot "agents\hermes\marcus.py"
if (-not (Test-Path $EntryPoint)) {
    throw "MARCUS entry point not found at: $EntryPoint"
}

if (-not $InstallDir) {
    $LocalApp = $env:LOCALAPPDATA
    if (-not $LocalApp) {
        $LocalApp = Join-Path $env:USERPROFILE "AppData\Local"
    }
    $InstallDir = Join-Path $LocalApp "Programs\MARCUS\bin"
}

if (-not $PythonExe) {
    $VenvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $VenvPy) {
        $PythonExe = $VenvPy
    } else {
        $PyCmd = Get-Command python -ErrorAction SilentlyContinue
        if (-not $PyCmd) {
            throw "Python interpreter not found in PATH and no .venv\Scripts\python.exe present."
        }
        $PythonExe = $PyCmd.Source
    }
}
if (-not (Test-Path $PythonExe)) {
    throw "Python executable not found at: $PythonExe"
}

# Verify Python version >= 3.8
$PyVer = & $PythonExe -c "import sys; print('{0}.{1}'.format(sys.version_info[0], sys.version_info[1]))"
if ($LASTEXITCODE -ne 0) {
    throw "Failed to execute Python interpreter: $PythonExe"
}

# Check if an unrelated 'marcus' command already exists outside InstallDir
$ShimPath = Join-Path $InstallDir "marcus.cmd"
$Existing = Get-Command marcus -ErrorAction SilentlyContinue
if ($Existing -and ($Existing.Source -ne $ShimPath)) {
    $Content = ""
    if (Test-Path $Existing.Source) {
        $Content = Get-Content -Path $Existing.Source -Raw -ErrorAction SilentlyContinue
    }
    if (-not ($Content -match "MARCUS_LAUNCHER_MANAGED")) {
        Write-Warning "Existing 'marcus' found at $($Existing.Source). Installing MARCUS launcher at $ShimPath without overwriting unrelated executable."
    }
}

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null

$ShimLines = @(
    "@echo off",
    "rem MARCUS_LAUNCHER_MANAGED",
    "setlocal",
    "set ""PYTHONIOENCODING=utf-8:replace""",
    "set ""MARCUS_PYTHON=$PythonExe""",
    "set ""MARCUS_ENTRY=$EntryPoint""",
    "if not exist ""%MARCUS_PYTHON%"" (",
    "  echo [MARCUS ERROR] Python interpreter not found: ""%MARCUS_PYTHON%"" 1>&2",
    "  exit /b 1",
    ")",
    "if not exist ""%MARCUS_ENTRY%"" (",
    "  echo [MARCUS ERROR] MARCUS entry point not found: ""%MARCUS_ENTRY%"" 1>&2",
    "  exit /b 1",
    ")",
    """%MARCUS_PYTHON%"" ""%MARCUS_ENTRY%"" %*",
    "set ""MARCUS_EXIT=%ERRORLEVEL%""",
    "endlocal & exit /b %MARCUS_EXIT%"
)
$ShimContent = ($ShimLines -join "`r`n") + "`r`n"
[System.IO.File]::WriteAllText($ShimPath, $ShimContent, [System.Text.Encoding]::ASCII)

if (-not $SkipPathUpdate) {
    $CurrentUserPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $CurrentUserPath) { $CurrentUserPath = "" }
    $Parts = @($CurrentUserPath -split ";" | Where-Object { $_ -and $_.Trim() -ne "" })
    $NormInstall = $InstallDir.TrimEnd("\").ToLowerInvariant()
    $AlreadyPresent = $false
    foreach ($p in $Parts) {
        if ($p.TrimEnd("\").ToLowerInvariant() -eq $NormInstall) {
            $AlreadyPresent = $true
            break
        }
    }
    if (-not $AlreadyPresent) {
        $NewParts = $Parts + @($InstallDir)
        $NewUserPath = $NewParts -join ";"
        [Environment]::SetEnvironmentVariable("Path", $NewUserPath, "User")
    }
}

Write-Output "MARCUS launcher installed: $ShimPath"
Write-Output "MARCUS repository:        $RepoRoot"
Write-Output "Python interpreter:       $PythonExe (Python $PyVer)"
if (-not $SkipPathUpdate) {
    Write-Output "User PATH updated:        $InstallDir"
}
