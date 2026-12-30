param(
    [switch]$ConfirmReset
)
$ErrorActionPreference = "Stop"

if (-not $ConfirmReset) {
    throw "REFUSED: dev-reset.ps1 requires -ConfirmReset and only resets local clinic_dev (127.0.0.1:5432)."
}

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$BackendDir = Join-Path $RepoRoot "backend"
$TargetUrl = "postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5432/clinic_dev"

# Explicit guard: never touch clinic_test or any non-loopback database.
if ($TargetUrl -notmatch '@127\.0\.0\.1:5432/clinic_dev$') {
    throw "REFUSED: target URL is not local clinic_dev."
}

$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$VenvAlembic = Join-Path $BackendDir ".venv\Scripts\alembic.exe"

Push-Location $BackendDir
try {
    $env:MIGRATION_DATABASE_URL = $TargetUrl
    & $VenvAlembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Alembic upgrade head failed." }
    & $VenvPython -c "
from sqlalchemy import create_engine, text
e = create_engine('$TargetUrl')
with e.begin() as c:
    c.execute(text('TRUNCATE TABLE audit_events, auth_attempts, login_sessions, operation_receipts, request_windows, patients, session_places, dated_sessions, practitioner_leaves, schedule_templates, engagement_branch_assignments, practitioner_engagements, practitioners, invitation_branches, invitations, branch_grants, memberships, branches, organizations, platform_operators, accounts RESTART IDENTITY CASCADE'))
e.dispose()
"
    if ($LASTEXITCODE -ne 0) { throw "Reset truncate failed." }
    & $VenvPython scripts\seed_demo.py --confirm-dev
    if ($LASTEXITCODE -ne 0) { throw "seed_demo.py failed after reset." }
} finally {
    Pop-Location
}
Write-Host "Reset and reseeded local clinic_dev successfully."
