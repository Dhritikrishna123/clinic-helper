# T01/T03. Disposable test primary. Never change the demo or shared test instance.
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$init = Join-Path $root "infra/postgres/init-roles.sql"
$python = Join-Path $root "backend/.venv/Scripts/python.exe"
$name = "clinic-booking-" + [guid]::NewGuid().ToString("N")
$vars = @("TEST_DATABASE_URL","MIGRATION_DATABASE_URL","TEST_MIGRATION_DATABASE_URL","BOOKING_DEADLOCK")
$old = @{}
foreach ($key in $vars) { $old[$key]=[Environment]::GetEnvironmentVariable($key) }
$container = docker run --rm -d --name $name -p 127.0.0.1::5432 --tmpfs /var/lib/postgresql/data `
  --mount "type=bind,source=$init,target=/docker-entrypoint-initdb.d/01-init-roles.sql,readonly" `
  -e POSTGRES_DB=clinic_test -e POSTGRES_PASSWORD=local_dev_only `
  postgres:16.6-alpine -c deadlock_timeout=75ms
if ($LASTEXITCODE -ne 0 -or $container -notmatch "^[a-f0-9]{64}$") { throw "Fixture start failed" }
Push-Location (Join-Path $root backend)
try {
    $port = (docker port $container 5432/tcp).Split(":")[-1]
    $ready = $false
    for ($i=0;$i -lt 60;$i++) {
        docker exec $container pg_isready -h 127.0.0.1 -U postgres -d clinic_test | Out-Null
        if ($LASTEXITCODE -eq 0) { $ready=$true; break }
        Start-Sleep -Milliseconds 500
    }
    if (!$ready) { throw "Fixture not ready" }
    $env:TEST_DATABASE_URL="postgresql+psycopg://clinic_app:local_dev_only@127.0.0.1:$port/clinic_test"
    $env:MIGRATION_DATABASE_URL=$env:TEST_DATABASE_URL.Replace("clinic_app:","clinic_migrator:")
    $env:TEST_MIGRATION_DATABASE_URL=$env:MIGRATION_DATABASE_URL
    $env:BOOKING_DEADLOCK="1"
    & $python -m alembic upgrade head
    if ($LASTEXITCODE) { throw "Migration failure" }
    & $python -m pytest tests/security/test_reservations.py tests/security/test_change_guards.py tests/security/test_session_changes.py -q -s --tb=short
    if ($LASTEXITCODE) { throw "Reservation test failure" }
} finally {
    Pop-Location
    foreach ($key in $vars) { [Environment]::SetEnvironmentVariable($key,$old[$key]) }
    docker stop --time 2 $container | Out-Null
}
