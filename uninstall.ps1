[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$installRoot = Join-Path $env:LOCALAPPDATA "Programs\enm"
$binDir = Join-Path $installRoot "bin"
$launcher = Join-Path $binDir "enm.cmd"

try {
    if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) {
        Write-Host "No ENM installer-managed launcher found. SDKs and caches were kept."
        exit 0
    }
    foreach ($path in @($installRoot, $binDir, $launcher)) {
        if ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Refusing to uninstall through a link: $path"
        }
    }
    $content = [IO.File]::ReadAllText($launcher)
    if ($content -match '^@echo off\r?\n"%~dp0\.\.\\(env-[a-f0-9]{32})\\Scripts\\python\.exe" -I -m enm %\*\s*$') {
        $folder = Join-Path $installRoot $Matches[1]
        $item = Get-Item -LiteralPath $folder -Force
        if ($item.Parent.FullName -ne [IO.Path]::GetFullPath($installRoot) -or
            ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Unexpected ENM environment path: $folder"
        }
        $info = Get-Content -Raw -LiteralPath (Join-Path $folder "install.json") | ConvertFrom-Json
        if ($info.owner -ne "ENM" -or $info.version -notmatch '^\d+\.\d+\.\d+$') {
            throw "Invalid ENM install record. No files removed."
        }
        Remove-Item -LiteralPath $item.FullName -Recurse -Force
    } elseif ($content -match '^@echo off\r?\n"([^"\r\n]+\\python\.exe)" -m enm %\*\s*$') {
        # Older installers recorded the exact Python executable in enm.cmd.
        $python = $Matches[1]
        $known = @(Get-Command python.exe -CommandType Application -All -ErrorAction SilentlyContinue)
        if ($python -notin $known.Source) {
            throw "Restore the original Python on PATH before uninstalling: $python"
        }
        & $python -E -m pip --version
        if ($LASTEXITCODE -ne 0) { throw "pip unavailable in $python. Launcher and PATH kept." }
        & $python -E -m pip uninstall -y enm
        if ($LASTEXITCODE -ne 0) { throw "pip uninstall failed. Launcher and PATH kept." }
    } else {
        throw "Unrecognized launcher at $launcher. No files removed."
    }

    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $entries = @($userPath -split ";" | Where-Object { $_ -and $_.TrimEnd("\") -ne $binDir })
    $newPath = $entries -join ";"
    if ($newPath -ne $userPath) {
        [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
    }
    Remove-Item -LiteralPath $launcher -Force
    foreach ($path in @($binDir, $installRoot)) {
        if (-not (Get-ChildItem -LiteralPath $path -Force)) {
            [IO.Directory]::Delete($path)
        }
    }
    Write-Host "ENM removed. SDKs, caches and project files were kept. Open a new terminal."
} catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
