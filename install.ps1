[CmdletBinding()]
param(
    [ValidateSet("Local", "GitHub")]
    [string]$Source,
    [ValidatePattern('^v?\d+\.\d+\.\d+$')]
    [string]$Version
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$installRoot = Join-Path $env:LOCALAPPDATA "Programs\enm"
$binDir = Join-Path $installRoot "bin"
$launcher = Join-Path $binDir "enm.cmd"
$releaseApi = "https://api.github.com/repos/MRoldL001/ENM/releases"

function Show-Banner {
    $encoded = "4paI4paI4paI4paI4paI4paI4paI4pWX4paI4paI4paI4pWXICAg4paI4paI4pWX4paI4paI4paI4pWXICAg4paI4paI4paI4pWXCuKWiOKWiOKVlOKVkOKVkOKVkOKVkOKVneKWiOKWiOKWiOKWiOKVlyAg4paI4paI4pWR4paI4paI4paI4paI4pWXIOKWiOKWiOKWiOKWiOKVkQrilojilojilojilojilojilZcgIOKWiOKWiOKVlOKWiOKWiOKVlyDilojilojilZHilojilojilZTilojilojilojilojilZTilojilojilZEK4paI4paI4pWU4pWQ4pWQ4pWdICDilojilojilZHilZrilojilojilZfilojilojilZHilojilojilZHilZrilojilojilZTilZ3ilojilojilZEK4paI4paI4paI4paI4paI4paI4paI4pWX4paI4paI4pWRIOKVmuKWiOKWiOKWiOKWiOKVkeKWiOKWiOKVkSDilZrilZDilZ0g4paI4paI4pWRCuKVmuKVkOKVkOKVkOKVkOKVkOKVkOKVneKVmuKVkOKVnSAg4pWa4pWQ4pWQ4pWQ4pWd4pWa4pWQ4pWdICAgICDilZrilZDilZ0K"
    $banner = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($encoded))
    Write-Host $banner -ForegroundColor Cyan
}

function Select-InstallSource {
    if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) {
        throw "Interactive selection requires a terminal. Use -Source Local or -Source GitHub."
    }
    $options = @(
        "Install ENM from this folder",
        "Download ENM from GitHub Releases"
    )
    $selected = if ((Test-Path -LiteralPath (Join-Path $projectRoot "pyproject.toml") -PathType Leaf) -and
                    (Test-Path -LiteralPath (Join-Path $projectRoot "src\enm\cli.py") -PathType Leaf)) { 0 } else { 1 }
    $top = [Console]::CursorTop
    [Console]::CursorVisible = $false
    try {
        while ($true) {
            [Console]::SetCursorPosition(0, $top)
            Write-Host "Choose an installation source:" -ForegroundColor White
            for ($index = 0; $index -lt $options.Count; $index++) {
                $prefix = if ($index -eq $selected) { ">" } else { " " }
                $color = if ($index -eq $selected) { "Cyan" } else { "Gray" }
                Write-Host ("{0} {1}" -f $prefix, $options[$index]).PadRight(64) -ForegroundColor $color
            }
            Write-Host "Use Up/Down arrows and Enter.".PadRight(64) -ForegroundColor DarkGray
            $key = [Console]::ReadKey($true).Key
            switch ($key) {
                "UpArrow" { $selected = ($selected - 1 + $options.Count) % $options.Count }
                "DownArrow" { $selected = ($selected + 1) % $options.Count }
                "Enter" { return @("Local", "GitHub")[$selected] }
                "Escape" { throw "Installation cancelled." }
            }
        }
    } finally {
        [Console]::CursorVisible = $true
    }
}

function Select-Release {
    param([Parameter(Mandatory)] [object[]]$Releases)
    if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) {
        throw "Release selection requires a terminal. Pass -Version X.Y.Z."
    }
    $selected = 0
    $top = [Console]::CursorTop
    [Console]::CursorVisible = $false
    try {
        while ($true) {
            [Console]::SetCursorPosition(0, $top)
            Write-Host "Choose an ENM version:" -ForegroundColor White
            for ($index = 0; $index -lt $Releases.Count; $index++) {
                $release = $Releases[$index]
                $prefix = if ($index -eq $selected) { ">" } else { " " }
                $color = if ($index -eq $selected) { "Cyan" } else { "Gray" }
                $suffix = if ($release.prerelease) { " (pre-release)" } else { "" }
                Write-Host ("{0} {1}{2}" -f $prefix, $release.tag_name, $suffix).PadRight(64) -ForegroundColor $color
            }
            Write-Host "Use Up/Down arrows and Enter.".PadRight(64) -ForegroundColor DarkGray
            $key = [Console]::ReadKey($true).Key
            switch ($key) {
                "UpArrow" { $selected = ($selected - 1 + $Releases.Count) % $Releases.Count }
                "DownArrow" { $selected = ($selected + 1) % $Releases.Count }
                "Enter" { return $Releases[$selected] }
                "Escape" { throw "Installation cancelled." }
            }
        }
    } finally {
        [Console]::CursorVisible = $true
    }
}

function Invoke-WithClover {
    param(
        [Parameter(Mandatory)] [string]$Message,
        [Parameter(Mandatory)] [scriptblock]$Action,
        [object[]]$Arguments = @()
    )
    $frames = @(
        ".",
        [string][char]0x00B7,
        "+",
        [string][char]0x2723,
        [string][char]0x2724,
        [string][char]0x2723,
        "+",
        [string][char]0x00B7
    )
    $job = Start-Job -ScriptBlock $Action -ArgumentList $Arguments
    $index = 0
    try {
        while ($job.State -in @("NotStarted", "Running")) {
            Write-Host ("`r{0}" -f $frames[$index]) -NoNewline -ForegroundColor Blue
            Write-Host (" {0}" -f $Message) -NoNewline
            $index = ($index + 1) % $frames.Count
            Start-Sleep -Milliseconds 110
            $job = Get-Job -Id $job.Id
        }
        Write-Host ("`r" + (" " * ($Message.Length + 4)) + "`r") -NoNewline
        Receive-Job -Job $job -Wait -ErrorAction SilentlyContinue
        if ($job.State -ne "Completed") {
            $reason = $job.ChildJobs[0].JobStateInfo.Reason
            if ($reason) { throw $reason }
            throw "$Message failed."
        }
    } finally {
        Write-Host ("`r" + (" " * ($Message.Length + 4)) + "`r") -NoNewline
        Remove-Job -Job $job -Force -ErrorAction SilentlyContinue
    }
}

function Get-LocalPackage {
    param([string]$Root = $projectRoot)
    $projectFile = Join-Path $Root "pyproject.toml"
    $required = @(
        $projectFile,
        (Join-Path $Root "LICENSE"),
        (Join-Path $Root "src\enm\__main__.py"),
        (Join-Path $Root "src\enm\__init__.py"),
        (Join-Path $Root "src\enm\cli.py")
    )
    $missing = @($required | Where-Object { -not (Test-Path -LiteralPath $_ -PathType Leaf) })
    if ($missing) {
        throw "This folder is not an ENM source package. Missing: $($missing -join ', ')"
    }
    $text = [System.IO.File]::ReadAllText($projectFile)
    $nameMatch = [regex]::Match($text, '(?ms)^\[project\].*?^name\s*=\s*"enm"')
    $versionMatch = [regex]::Match(
        $text,
        '(?ms)^\[project\].*?^version\s*=\s*"(?<version>\d+\.\d+\.\d+)"'
    )
    if (-not $nameMatch.Success -or -not $versionMatch.Success) {
        throw "pyproject.toml does not describe a supported ENM package."
    }
    return [pscustomobject]@{
        Version = $versionMatch.Groups["version"].Value
        InstallTarget = $Root
        TemporaryRoot = $null
    }
}

function Get-GitHubPackage {
    param([string]$RequestedVersion)
    $headers = @{
        Accept = "application/vnd.github+json"
        "User-Agent" = "enm-installer"
        "X-GitHub-Api-Version" = "2022-11-28"
    }
    $uri = "${releaseApi}?per_page=100"
    if ($RequestedVersion) {
        $wantedTag = "v" + ($RequestedVersion -replace '^v', '')
        $uri = "$releaseApi/tags/$wantedTag"
    }
    try {
        $releases = @(Invoke-WithClover "Checking GitHub Releases" {
            param($Uri, $Headers, $Tag)
            $ErrorActionPreference = "Stop"
            try {
                $response = Invoke-RestMethod -Uri $Uri -Headers $Headers -TimeoutSec 30
            } catch {
                $status = [int]$_.Exception.Response.StatusCode
                if ($status -eq 404) { throw "Release not found at $Uri" }
                if ($status -notin 403, 429) { throw }
                # Public release pages and the Atom feed do not use the REST quota.
                $base = "https://github.com/MRoldL001/ENM/releases"
                $webHeaders = @{ "User-Agent" = "enm-installer" }
                if ($Tag) {
                    $null = Invoke-WebRequest -UseBasicParsing -Uri "$base/tag/$Tag" -Headers $webHeaders -TimeoutSec 30
                    return [pscustomobject]@{ tag_name = $Tag }
                }
                $feed = Invoke-RestMethod -Uri "$base.atom" -Headers $webHeaders -TimeoutSec 30
                foreach ($entry in $feed) {
                    if ($entry.id -match '/(v?\d+\.\d+\.\d+)$') {
                        [pscustomobject]@{ tag_name = $Matches[1] }
                    }
                }
                return
            }
            foreach ($release in @($response)) {
                Write-Output $release
            }
        } @($uri, $headers, $wantedTag))
    } catch {
        throw "Could not read ENM Releases: $($_.Exception.Message)"
    }
    $releases = @($releases | Where-Object { $_ -and $_.tag_name -and -not $_.draft })
    if (-not $releases.Count) {
        throw "No published ENM Release was found."
    }
    if ($RequestedVersion) {
        $release = @($releases | Where-Object { $_.tag_name -eq $wantedTag }) | Select-Object -First 1
        if (-not $release) {
            throw "ENM Release $wantedTag was not found."
        }
    } else {
        $release = Select-Release -Releases $releases
    }
    $versionMatch = [regex]::Match("$($release.tag_name)", '^v?(?<version>\d+\.\d+\.\d+)$')
    if (-not $versionMatch.Success) {
        throw "Release tag '$($release.tag_name)' is not a supported ENM version."
    }
    $archiveUri = "https://codeload.github.com/MRoldL001/ENM/zip/refs/tags/$($release.tag_name)"
    $temporaryRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("enm-install-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $temporaryRoot | Out-Null
    $archive = Join-Path $temporaryRoot "source.zip"
    $extractRoot = Join-Path $temporaryRoot "source"
    try {
        Invoke-WithClover "Downloading ENM $($versionMatch.Groups['version'].Value)" {
            param($Uri, $Destination, $Headers)
            $ErrorActionPreference = "Stop"
            Invoke-WebRequest -UseBasicParsing -Uri $Uri -Headers $Headers -OutFile $Destination -TimeoutSec 180
        } @($archiveUri, $archive, @{ "User-Agent" = "enm-installer" })
        Invoke-WithClover "Extracting ENM source" {
            param($Archive, $Destination)
            $ErrorActionPreference = "Stop"
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            $zip = [System.IO.Compression.ZipFile]::OpenRead($Archive)
            try {
                foreach ($entry in $zip.Entries) {
                    $name = $entry.FullName.Replace("\", "/")
                    if ($name.StartsWith("/") -or $name -match '^[A-Za-z]:' -or ($name -split "/") -contains "..") {
                        throw "The source archive contains an unsafe path: $name"
                    }
                }
            } finally {
                $zip.Dispose()
            }
            # The destination is new. Use the two-argument .NET Framework overload on PS 5.1.
            [System.IO.Compression.ZipFile]::ExtractToDirectory($Archive, $Destination)
        } @($archive, $extractRoot)
        $sourceFolders = @(Get-ChildItem -LiteralPath $extractRoot -Directory)
        if ($sourceFolders.Count -ne 1) {
            throw "The GitHub source archive has an unexpected directory structure."
        }
        $package = Get-LocalPackage -Root $sourceFolders[0].FullName
        if ($package.Version -ne $versionMatch.Groups["version"].Value) {
            throw "Release tag $($release.tag_name) does not match package version $($package.Version)."
        }
        $package.TemporaryRoot = $temporaryRoot
        return $package
    } catch {
        Remove-Item -LiteralPath $temporaryRoot -Recurse -Force -ErrorAction SilentlyContinue
        throw
    }
}

function Find-BasePython {
    $commands = @(Get-Command py.exe, python.exe -CommandType Application -All -ErrorAction SilentlyContinue)
    foreach ($command in $commands) {
        $exe = $command.Source
        $options = @()
        if ($command.Name -eq "py.exe") { $options = @("-3") }
        try {
            $probe = & $exe @options -I -c "import sys, venv; print('ENM_OK' if sys.version_info >= (3, 9) else 'OLD')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $probe -eq "ENM_OK") {
                return [pscustomobject]@{ Exe = $exe; Options = $options }
            }
        } catch { continue }
    }
    throw "Python 3.9+ with venv is required. Install Python for Windows and enable py or python on PATH."
}

function Get-PreviousInstall {
    if (-not (Test-Path -LiteralPath $launcher)) { return }
    $content = [IO.File]::ReadAllText($launcher)
    if ($content -match '^@echo off\r?\n"%~dp0\.\.\\(env-[a-f0-9]{32})\\Scripts\\python\.exe" -I -m enm %\*\s*$') {
        $folder = Join-Path $installRoot $Matches[1]
        $info = Get-Content -Raw -LiteralPath (Join-Path $folder "install.json") | ConvertFrom-Json
        if ($info.owner -ne "ENM" -or $info.version -notmatch '^\d+\.\d+\.\d+$') {
            throw "Invalid ENM install record in $folder"
        }
        return [pscustomobject]@{ Folder = $folder; Version = $info.version }
    }
    if ($content -match '^@echo off\r?\n"([^"\r\n]+\\python\.exe)" -m enm %\*\s*$') {
        $legacyPython = $Matches[1]
        Write-Warning "Legacy installation detected. The existing pip package in $legacyPython will be kept."
        if (Test-Path -LiteralPath $legacyPython -PathType Leaf) {
            $known = @(Get-Command python.exe -CommandType Application -All -ErrorAction SilentlyContinue)
            if ($legacyPython -notin $known.Source) {
                throw "Restore the previous Python on PATH before migration: $legacyPython"
            }
            $installed = & $legacyPython -E -c "import importlib.metadata as m; print(next((d.version for d in m.distributions() if d.metadata.get('Name','').lower() == 'enm'), '0.0.0'))"
            if ($LASTEXITCODE -ne 0) { throw "Could not inspect the legacy ENM installation." }
            return [pscustomobject]@{ Folder = $null; Version = "$installed".Trim() }
        }
        return
    }
    throw "Refusing to replace an unrecognized launcher at $launcher"
}

function Remove-ManagedEnvironment([string]$Folder) {
    $item = Get-Item -LiteralPath $Folder -Force
    if ($item.Parent.FullName -ne [IO.Path]::GetFullPath($installRoot) -or
        $item.Name -notmatch '^env-[a-f0-9]{32}$' -or
        ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Unexpected ENM environment path: $Folder"
    }
    Remove-Item -LiteralPath $item.FullName -Recurse -Force
}

function Test-Launcher([string]$Path, [string]$Expected) {
    $actual = & $Path --version
    if ($LASTEXITCODE -ne 0 -or "$actual".Trim() -ne "enm $Expected") {
        throw "Expected enm $Expected, got '$actual' (exit $LASTEXITCODE)."
    }
}

function Install-PackageFiles($Package, $Python) {
    foreach ($path in @($installRoot, $binDir, $launcher)) {
        if ((Test-Path -LiteralPath $path) -and
            ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Refusing to install through a link: $path"
        }
    }
    $previous = Get-PreviousInstall
    if ($previous -and [version]$Package.Version -lt [version]$previous.Version) {
        throw "Refusing to downgrade ENM from $($previous.Version) to $($Package.Version)."
    }
    $id = [guid]::NewGuid().ToString("N")
    $folder = Join-Path $installRoot "env-$id"
    $candidate = Join-Path $binDir "$id.cmd"
    $backup = Join-Path $binDir "$id.bak"
    New-Item -ItemType Directory -Force -Path $binDir | Out-Null
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $pathUpdated = $false
    $switched = $false
    $committed = $false
    try {
        $options = $Python.Options
        $exe = $Python.Exe
        & $exe @options -I -m venv --without-pip $folder
        if ($LASTEXITCODE -ne 0) { throw "Could not create the ENM virtual environment." }
        # ENM is pure Python with no runtime dependencies or build-time code generation.
        $site = Join-Path $folder "Lib\site-packages"
        Copy-Item -LiteralPath (Join-Path $Package.InstallTarget "src\enm") -Destination $site -Recurse
        Copy-Item -LiteralPath (Join-Path $Package.InstallTarget "LICENSE") -Destination $folder
        @{ owner = "ENM"; version = $Package.Version; source = $Source; python = $exe } |
            ConvertTo-Json | Set-Content -LiteralPath (Join-Path $folder "install.json") -Encoding UTF8

        $line = '"%~dp0..\env-' + $id + '\Scripts\python.exe" -I -m enm %*'
        [IO.File]::WriteAllLines($candidate, [string[]]@("@echo off", $line), [Text.Encoding]::ASCII)
        Test-Launcher $candidate $Package.Version

        $entries = @($userPath -split ";" | Where-Object { $_ -and $_.TrimEnd("\") -ne $binDir })
        $newPath = (@($binDir) + $entries) -join ";"
        if ($newPath -ne $userPath) {
            [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
            $pathUpdated = $true
        }
        if ($previous) {
            [IO.File]::Replace($candidate, $launcher, $backup)
        } else {
            [IO.File]::Move($candidate, $launcher)
        }
        $switched = $true
        Test-Launcher $launcher $Package.Version
        $committed = $true
    } finally {
        if (-not $committed) {
            if ($switched) {
                if (Test-Path -LiteralPath $backup) {
                    [IO.File]::Replace($backup, $launcher, "$candidate.failed")
                    Remove-Item -LiteralPath "$candidate.failed" -Force
                } else {
                    Remove-Item -LiteralPath $launcher -Force
                }
            }
            if ($pathUpdated) { [Environment]::SetEnvironmentVariable("Path", $userPath, "User") }
            if (Test-Path -LiteralPath $folder) { Remove-ManagedEnvironment $folder }
        }
        if (Test-Path -LiteralPath $candidate) { Remove-Item -LiteralPath $candidate -Force }
    }
    if (Test-Path -LiteralPath $backup) { Remove-Item -LiteralPath $backup -Force -ErrorAction Continue }
    if ($previous.Folder) {
        try { Remove-ManagedEnvironment $previous.Folder }
        catch { Write-Warning "Old environment retained: $($_.Exception.Message)" }
    }
    Write-Host "ENM $($Package.Version) installed. Open a new terminal and run: enm doctor" -ForegroundColor Green
}

$package = $null
try {
    Show-Banner
    if (-not $Source) { $Source = if ($Version) { "GitHub" } else { Select-InstallSource } }
    if ($Source -eq "Local" -and $Version) { throw "-Version requires -Source GitHub." }
    $python = Find-BasePython
    $package = if ($Source -eq "Local") { Get-LocalPackage } else { Get-GitHubPackage -RequestedVersion $Version }
    Write-Host "Installing ENM $($package.Version) from $Source."
    Install-PackageFiles $package $python
} catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    if ($package.TemporaryRoot -and (Test-Path -LiteralPath $package.TemporaryRoot)) {
        Remove-Item -LiteralPath $package.TemporaryRoot -Recurse -Force -ErrorAction Continue
    }
}
