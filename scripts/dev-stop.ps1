$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$InfraDir = Join-Path $RepoRoot "infra"
$PidFile = Join-Path $RepoRoot ".dev-pids.json"

$DockerBin = Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\resources\bin"
if (Test-Path $DockerBin) {
    $env:PATH = "$DockerBin;$env:PATH"
}

. "$PSScriptRoot/dev-process.ps1"
Stop-ClinicServers

# Stop dev containers ONLY; never remove volumes or delete database data.
docker compose -f (Join-Path $InfraDir "compose.yml") stop postgres keycloak
Write-Host "Stopped local dev servers and containers (volumes and data preserved)."
