#requires -Version 5.1
<#
.SYNOPSIS
    Build the bot image locally.

.DESCRIPTION
    Uses Docker from PATH (Docker Desktop / Engine) when available and
    otherwise falls back to Docker inside a WSL distro. Docker Desktop is
    therefore not required on Windows.

.PARAMETER Tag
    Image tag. Default: secretbook-bot:latest

.PARAMETER Save
    Also save the image as a .tar.gz archive for transfer to the server.

.PARAMETER Archive
    Path of the archive. Default: <project>\dist\secretbook-bot.tar.gz

.PARAMETER WslDistro
    WSL distro to use when Docker is not in PATH. Default: Ubuntu

.EXAMPLE
    .\build.bat

.EXAMPLE
    .\build.bat -Save

.EXAMPLE
    .\build.ps1 -WslDistro Ubuntu -Save -Archive D:\tmp\bot-image.tar.gz
#>
[CmdletBinding()]
param(
    [string]$Tag = "secretbook-bot:latest",
    [switch]$Save,
    [string]$Archive = "",
    [string]$WslDistro = "Ubuntu"
)

$ErrorActionPreference = "Stop"

function ConvertTo-WslPath {
    param([Parameter(Mandatory = $true)][string]$WindowsPath)

    $full = [System.IO.Path]::GetFullPath($WindowsPath)
    if ($full -notmatch '^([A-Za-z]):\\(.*)$') {
        throw "Cannot convert path to a WSL path: $full"
    }

    $drive = $Matches[1].ToLowerInvariant()
    $rest = $Matches[2] -replace '\\', '/'
    return "/mnt/$drive/$rest"
}

$archivePath = $Archive
if (-not $archivePath) {
    $archivePath = Join-Path -Path $PSScriptRoot -ChildPath "dist\secretbook-bot.tar.gz"
}
$archivePath = [System.IO.Path]::GetFullPath($archivePath)

$useWsl = $false
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    if (-not (Get-Command wsl -ErrorAction SilentlyContinue)) {
        throw "Docker is not installed and WSL is not available. Install Docker Desktop or a WSL distro with Docker."
    }

    & wsl -d $WslDistro -- docker version --format "{{.Server.Version}}" *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker is not available in PATH and not running inside WSL distro '$WslDistro'. Install Docker there or pass -WslDistro."
    }
    $useWsl = $true
}

if ($Save) {
    if ($archivePath -notmatch '\.(tar\.gz|tgz)$') {
        throw "Archive path must end with .tar.gz: $archivePath"
    }
    New-Item -ItemType Directory -Path (Split-Path -Parent $archivePath) -Force | Out-Null
}

if ($useWsl) {
    $projectWsl = ConvertTo-WslPath $PSScriptRoot
    $command = "cd '$projectWsl' && docker build --provenance=false -t '$Tag' ."

    if ($Save) {
        $archiveWsl = ConvertTo-WslPath $archivePath
        $tarWsl = $archiveWsl -replace '\.(tar\.gz|tgz)$', '.tar'
        $command += " && docker save '$Tag' -o '$tarWsl' && gzip -f '$tarWsl'"
    }

    Write-Host "Building with Docker inside WSL ($WslDistro)..."
    & wsl -d $WslDistro -- bash -lc $command
    if ($LASTEXITCODE -ne 0) {
        throw "Build failed"
    }
}
else {
    Push-Location -LiteralPath $PSScriptRoot
    try {
        Write-Host "Building with local Docker..."
        & docker build --provenance=false -t $Tag .
        if ($LASTEXITCODE -ne 0) {
            throw "docker build failed"
        }

        if ($Save) {
            $tarPath = $archivePath -replace '\.(tar\.gz|tgz)$', '.tar'
            & docker save $Tag --output $tarPath
            if ($LASTEXITCODE -ne 0) {
                throw "docker save failed"
            }
            & tar -czf $archivePath -C (Split-Path -Parent $tarPath) (Split-Path -Leaf $tarPath)
            if ($LASTEXITCODE -ne 0) {
                throw "tar failed"
            }
            Remove-Item -LiteralPath $tarPath
        }
    }
    finally {
        Pop-Location
    }
}

if ($Save) {
    $sizeMb = [math]::Round((Get-Item -LiteralPath $archivePath).Length / 1MB, 1)
    Write-Host "Image archive: $archivePath ($sizeMb MB)"
}
