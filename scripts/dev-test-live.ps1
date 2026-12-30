# Sole-user demo environment only. Persistent realms remain on their named volume.
param([switch]$Booking)
$container = $null
$port = 0
$previousUrl = $env:DATABASE_URL
$previousMigration = $env:MIGRATION_DATABASE_URL
$previousFixture = $env:BOOKING_FIXTURE
$previousTiming = $env:BOOKING_TIMING
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$previousDb = $env:CLINIC_KEYCLOAK_DB
$previousLive = $env:LIVE_KEYCLOAK
$previousChrome = $env:LOCAL_CHROME
Push-Location $root
try {
    $env:CLINIC_KEYCLOAK_DB = 'dev-mem'
    if ($Booking) {
        $init = Join-Path $root "infra/postgres/init-roles.sql"
        $name = "clinic-booking-" + [guid]::NewGuid().ToString("N")
        $container = docker run --rm -d --name $name -p 127.0.0.1::5432 --tmpfs /var/lib/postgresql/data `
        --mount "type=bind,source=$init,target=/docker-entrypoint-initdb.d/01-init-roles.sql,readonly" `
        -e POSTGRES_DB=clinic_dev -e POSTGRES_PASSWORD=local_dev_only `
        postgres:16.6-alpine
        if ($LASTEXITCODE -ne 0 -or $container -notmatch "^[a-f0-9]{64}$") { throw "Fixture start failed" }
        $port = (docker port $container 5432/tcp).Split(":")[-1]
        $ready = $false
        for ($i=0;$i -lt 60;$i++) {
            docker exec $container pg_isready -h 127.0.0.1 -U postgres -d clinic_dev | Out-Null
            if ($LASTEXITCODE -eq 0) { $ready=$true; break }
            Start-Sleep -Milliseconds 500
        }
        if (!$ready) { throw "Fixture not ready" }
    }
    & "$PSScriptRoot/dev-start.ps1" -BookingFixturePort $port
    # Reinitialize only the ephemeral provider so a failed run is repeatable.
    docker compose -f infra/compose.yml up -d --no-deps --force-recreate --wait keycloak
    if ($LASTEXITCODE) { throw 'Isolated Keycloak did not start.' }
    $env:LOCAL_CHROME = '1'
    $env:LIVE_KEYCLOAK = '1'
    Set-Location frontend
    if ($Booking) {
        $env:BOOKING_FIXTURE = $container
        $env:BOOKING_TIMING = '1'
        npm.cmd run test:e2e -- live-keycloak -g B05 --reporter=list --output=../.dev-logs/booking-live
    } else {
        $env:BOOKING_TIMING = $null
        npm.cmd run test:e2e -- live-keycloak --reporter=list
    }
    if ($LASTEXITCODE) { throw 'Live browser tests failed.' }
} finally {
    Pop-Location
    $env:BOOKING_FIXTURE = $previousFixture
    $env:BOOKING_TIMING = $previousTiming
    $env:DATABASE_URL = $previousUrl
    $env:MIGRATION_DATABASE_URL = $previousMigration
    if ($container -match '^[a-f0-9]{64}$') { docker stop --time 2 $container | Out-Null }
    $env:LIVE_KEYCLOAK = $previousLive
    $env:LOCAL_CHROME = $previousChrome
    $env:CLINIC_KEYCLOAK_DB = 'dev-file'
    try { & "$PSScriptRoot/dev-start.ps1" }
    finally { $env:CLINIC_KEYCLOAK_DB = $previousDb }
}
