#requires -Version 5.1
<#
.SYNOPSIS
    Push the bot sources to the server and rebuild/restart the Docker container.

.DESCRIPTION
    The image is built on the server, so Docker is NOT required on this Windows
    machine. Only the files needed for the build are copied; .env and the
    database stay on the server unless -WithEnv / -WithDb is passed.

.PARAMETER Server
    SSH target, e.g. deploy@203.0.113.10 (a ~/.ssh/config alias works too).

.PARAMETER RemoteDir
    Project directory on the server. Default: /opt/secretbook

.PARAMETER WithDb
    Also upload the local book_santa.db to <RemoteDir>/data/book_santa.db.
    The container is stopped before the copy and started again afterwards.
    WARNING: this overwrites the server database.

.PARAMETER WithEnv
    Also upload the local .env (must contain BOT_TOKEN).

.PARAMETER Logs
    Follow the container logs after the deploy.

.PARAMETER DryRun
    Print the commands instead of running them.

.EXAMPLE
    .\deploy.ps1 -Server deploy@203.0.113.10

.EXAMPLE
    .\deploy.ps1 -Server deploy@203.0.113.10 -WithDb -Logs
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Server,

    [string]$RemoteDir = "/opt/secretbook",

    [switch]$WithDb,
    [switch]$WithEnv,
    [switch]$Logs,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

# Files required to build the image and run the container.
$files = @(
    "bot.py",
    "requirements.txt",
    "Dockerfile",
    "docker-entrypoint.sh",
    "docker-compose.yml",
    ".dockerignore",
    "backup.sh"
)

foreach ($name in $files) {
    $full = Join-Path -Path $PSScriptRoot -ChildPath $name
    if (-not (Test-Path -LiteralPath $full)) {
        throw "Required file not found: $full"
    }
}

foreach ($exe in @("ssh", "scp")) {
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) {
        throw "$exe.exe not found. Enable the Windows 'OpenSSH Client' optional feature."
    }
}

function Invoke-Step {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )

    $printable = "$Exe " + ($Arguments -join " ")
    if ($DryRun) {
        Write-Host "[dry-run] $printable"
        return
    }

    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed with exit code $LASTEXITCODE`: $printable"
    }
}

$paths = @($files | ForEach-Object { Join-Path -Path $PSScriptRoot -ChildPath $_ })
$remoteSlash = "$Server`:$RemoteDir/"

Write-Host "Preparing remote directory and copying sources..."
Invoke-Step -Exe "ssh" -Arguments @($Server, "mkdir -p '$RemoteDir'")
Invoke-Step -Exe "scp" -Arguments @($paths + $remoteSlash)

if ($WithEnv) {
    $envPath = Join-Path -Path $PSScriptRoot -ChildPath ".env"
    if (-not (Test-Path -LiteralPath $envPath)) {
        throw ".env not found in $PSScriptRoot"
    }
    if ((Get-Content -LiteralPath $envPath -Raw) -notmatch "(?m)^\s*BOT_TOKEN\s*=") {
        throw "Local .env has no BOT_TOKEN. On Windows the token may be stored in keyring; put it into .env first."
    }
    Write-Host "Copying .env..."
    Invoke-Step -Exe "scp" -Arguments @($envPath, "$Server`:$RemoteDir/.env")
}

if ($WithDb) {
    $dbPath = Join-Path -Path $PSScriptRoot -ChildPath "book_santa.db"
    if (-not (Test-Path -LiteralPath $dbPath)) {
        throw "book_santa.db not found in $PSScriptRoot"
    }
    Write-Host "Stopping bot and uploading database (server DB will be overwritten)..."
    Invoke-Step -Exe "ssh" -Arguments @($Server, "cd '$RemoteDir' && docker compose stop")
    Invoke-Step -Exe "ssh" -Arguments @($Server, "mkdir -p '$RemoteDir/data' && rm -f '$RemoteDir/data/book_santa.db'")
    Invoke-Step -Exe "scp" -Arguments @($dbPath, "$Server`:$RemoteDir/data/book_santa.db")
}

Write-Host "Building image and restarting container..."
Invoke-Step -Exe "ssh" -Arguments @($Server, "cd '$RemoteDir' && docker compose up -d --build && docker compose ps")

if ($Logs -and -not $DryRun) {
    & ssh $Server "cd '$RemoteDir' && docker compose logs -f --tail=50"
}
