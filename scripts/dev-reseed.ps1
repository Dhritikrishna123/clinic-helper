$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$VenvAlembic = Join-Path $BackendDir ".venv\Scripts\alembic.exe"

Push-Location $BackendDir
try {
    $env:MIGRATION_DATABASE_URL = "postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5432/clinic_dev"
    & $VenvAlembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Alembic upgrade head failed." }
    & $VenvPython scripts\seed_demo.py --confirm-dev
    if ($LASTEXITCODE -ne 0) { throw "seed_demo.py failed." }
} finally {
    Pop-Location
}
Write-Host "Idempotent reseed of clinic_dev completed."
