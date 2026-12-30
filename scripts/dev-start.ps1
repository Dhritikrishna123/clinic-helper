param(
    [switch]$SkipAppServers,
    [ValidateRange(0,65535)][int]$BookingFixturePort = 0
)
$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$InfraDir = Join-Path $RepoRoot "infra"
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$EnvLocalPath = Join-Path $InfraDir ".env.local"
$BackendEnvPath = Join-Path $BackendDir ".env"
$RuntimeRealmDir = Join-Path $InfraDir "keycloak\runtime"
$TemplateRealmDir = Join-Path $InfraDir "keycloak\templates"
$LogDir = Join-Path $RepoRoot ".dev-logs"
$PidFile = Join-Path $RepoRoot ".dev-pids.json"

# Ensure Docker Desktop binary is on PATH for Windows shells.
$DockerBin = Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\resources\bin"
if (Test-Path $DockerBin) {
    $env:PATH = "$DockerBin;$env:PATH"
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker CLI not found. Start Docker Desktop or add its bin directory to PATH."
}
docker info --format '{{.ServerVersion}}' | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Docker daemon is not running. Please start Docker Desktop and retry."
}

function New-LocalSecret([int]$Bytes = 24) {
    $buf = New-Object byte[] $Bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buf)
    return ([Convert]::ToBase64String($buf) -replace '[+/=]', 'x')
}

function Read-DotEnv([string]$Path) {
    $map = @{}
    if (Test-Path $Path) {
        foreach ($line in Get-Content $Path) {
            if ($line -match '^\s*#' -or $line -match '^\s*$') { continue }
            $idx = $line.IndexOf('=')
            if ($idx -gt 0) {
                $map[$line.Substring(0, $idx).Trim()] = $line.Substring($idx + 1).Trim()
            }
        }
    }
    return $map
}

. "$PSScriptRoot/dev-process.ps1"
if (!$SkipAppServers) {
    Stop-ClinicServers
    Assert-ClinicPorts
}

# 1. Generate gitignored local-only secrets if absent.
$existing = Read-DotEnv $EnvLocalPath
$ClinicSecret = if ($existing["CLINIC_CLIENT_SECRET"]) { $existing["CLINIC_CLIENT_SECRET"] } else { New-LocalSecret 24 }
$PlatformSecret = if ($existing["PLATFORM_CLIENT_SECRET"]) { $existing["PLATFORM_CLIENT_SECRET"] } else { New-LocalSecret 24 }
$KcAdminPass = if ($existing["KEYCLOAK_ADMIN_PASSWORD"]) { $existing["KEYCLOAK_ADMIN_PASSWORD"] } else { New-LocalSecret 18 }
$DemoPass = if ($existing["DEMO_USER_PASSWORD"]) { $existing["DEMO_USER_PASSWORD"] } else { "ClinicDemo!" + (New-LocalSecret 6) }

if (-not (Test-Path $EnvLocalPath)) {
    @"
KEYCLOAK_ADMIN=admin
KEYCLOAK_ADMIN_PASSWORD=$KcAdminPass
CLINIC_CLIENT_SECRET=$ClinicSecret
PLATFORM_CLIENT_SECRET=$PlatformSecret
DEMO_USER_PASSWORD=$DemoPass
"@ | Out-File -Encoding ascii $EnvLocalPath
    Write-Host "Generated local secrets in infra/.env.local (gitignored)."
}

if (-not (Test-Path $BackendEnvPath)) {
    @"
ENVIRONMENT=development
APP_NAME=clinic-management-api
LOG_LEVEL=INFO
DATABASE_URL=postgresql+psycopg://clinic_app:local_dev_only@127.0.0.1:5432/clinic_dev
TEST_DATABASE_URL=postgresql+psycopg://clinic_app:local_dev_only@127.0.0.1:5433/clinic_test
MIGRATION_DATABASE_URL=postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5432/clinic_dev
CORS_ALLOWED_ORIGINS=http://localhost:3000
PUBLIC_ORIGIN=http://localhost:3000
OIDC_ISSUER=http://localhost:8080/realms/clinic-local
OIDC_CLIENT_ID=clinic-web
OIDC_CLIENT_SECRET=$ClinicSecret
PLATFORM_ISSUER=http://localhost:8080/realms/platform-local
PLATFORM_CLIENT_ID=platform-web
PLATFORM_CLIENT_SECRET=$PlatformSecret
"@ | Out-File -Encoding ascii $BackendEnvPath
    Write-Host "Generated backend/.env (gitignored)."
}

# 2. Render Keycloak realm JSON files into gitignored infra/keycloak/runtime/.
New-Item -ItemType Directory -Force -Path $RuntimeRealmDir | Out-Null
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

foreach ($tplName in @("clinic-local.realm.json.tpl", "platform-local.realm.json.tpl")) {
    $tplPath = Join-Path $TemplateRealmDir $tplName
    $outName = $tplName -replace '\.tpl$', ''
    $outPath = Join-Path $RuntimeRealmDir $outName
    $content = Get-Content -Raw -Path $tplPath
    $content = $content.Replace("__CLINIC_CLIENT_SECRET__", $ClinicSecret)
    $content = $content.Replace("__PLATFORM_CLIENT_SECRET__", $PlatformSecret)
    $content = $content.Replace("__DEMO_USER_PASSWORD__", $DemoPass)
    [System.IO.File]::WriteAllText($outPath, $content, (New-Object System.Text.UTF8Encoding($false)))
}

# 3. Start PostgreSQL (dev) and Keycloak (pinned 26.8.4) and wait for health checks.
& "$BackendDir\.venv\Scripts\python.exe" "$PSScriptRoot\render-login.py"
if ($LASTEXITCODE) { throw "Login theme generation failed." }
$env:KEYCLOAK_ADMIN_PASSWORD = $KcAdminPass
docker compose -f (Join-Path $InfraDir "compose.yml") up -d --wait postgres keycloak
if ($LASTEXITCODE -ne 0) {
    throw "Docker Compose failed to start healthy postgres/keycloak containers."
}

# Ensure btree_gist exists in clinic_dev (safe idempotent superuser step).
docker compose -f (Join-Path $InfraDir "compose.yml") exec -T postgres psql -U postgres -d clinic_dev -c "GRANT USAGE, CREATE ON SCHEMA public TO clinic_migrator; CREATE EXTENSION IF NOT EXISTS btree_gist;" | Out-Null

# 4. Run Alembic migrations and idempotent synthetic demo seed on clinic_dev ONLY.
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$VenvAlembic = Join-Path $BackendDir ".venv\Scripts\alembic.exe"
if (-not (Test-Path $VenvPython)) {
    throw "Backend virtualenv missing at $VenvPython. Run pip install -e '.[dev]' in backend/ first."
}

Push-Location $BackendDir
try {
    $env:MIGRATION_DATABASE_URL = "postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5432/clinic_dev"
    if ($BookingFixturePort) {
        if ($env:CLINIC_KEYCLOAK_DB -ne 'dev-mem') { throw 'Booking fixture requires isolated login' }
        $env:MIGRATION_DATABASE_URL = $env:MIGRATION_DATABASE_URL.Replace(':5432/', ":$BookingFixturePort/")
        $env:DATABASE_URL = $env:MIGRATION_DATABASE_URL.Replace('clinic_migrator:', 'clinic_app:')
    }
    & $VenvAlembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Alembic upgrade head failed on clinic_dev." }
    & $VenvPython scripts\seed_demo.py --confirm-dev
    if ($LASTEXITCODE -ne 0) { throw "seed_demo.py failed on clinic_dev." }
    $marker = Join-Path $LogDir "workspaces-store"
    $store = if ($env:CLINIC_KEYCLOAK_DB -eq 'dev-mem') { 'test' } else { 'demo' }
    if (!(Test-Path $marker) -or (Get-Content $marker) -ne $store -or $store -eq 'test') {
        & $VenvPython scripts\revoke_local_sessions.py
        if ($LASTEXITCODE) { throw "Could not invalidate prior local sessions." }
        Set-Content -Path $marker -Value $store
    }
} finally {
    Pop-Location
}

# 5. Verify Keycloak discovery endpoints.
foreach ($realm in @("clinic-local", "platform-local")) {
    $discUrl = "http://localhost:8080/realms/$realm/.well-known/openid-configuration"
    $disc = Invoke-RestMethod -Uri $discUrl -TimeoutSec 10
    if ($disc.issuer -ne "http://localhost:8080/realms/$realm") {
        throw "Unexpected issuer for $realm : $($disc.issuer)"
    }
    Write-Host "Verified Keycloak realm discovery: $($disc.issuer)"
}

if ($SkipAppServers) {
    Write-Host "Infrastructure, migrations, and demo seed are ready (-SkipAppServers)."
    exit 0
}

# 6. Track each process immediately. Never take ownership by port.
Assert-ClinicPorts
$manifest = @{servers=@()}
try {
    $api = Start-Process -WindowStyle Hidden -FilePath $VenvPython `
        -ArgumentList '-m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log' `
        -WorkingDirectory $BackendDir -RedirectStandardOutput "$LogDir\backend.out.log" `
        -RedirectStandardError "$LogDir\backend.err.log" -PassThru
    $manifest.servers += Get-ClinicProcessRecord $api
    $manifest | ConvertTo-Json -Depth 4 | Set-Content $PidFile
    $env:CLINIC_LOGIN_METHODS = "1"
    $web = Start-Process -WindowStyle Hidden -FilePath (Get-Command node.exe).Source `
        -ArgumentList ('"{0}\node_modules\next\dist\bin\next" dev -H 127.0.0.1 -p 3000' -f $FrontendDir) `
        -WorkingDirectory $FrontendDir -RedirectStandardOutput "$LogDir\frontend.out.log" `
        -RedirectStandardError "$LogDir\frontend.err.log" -PassThru
    $manifest.servers += Get-ClinicProcessRecord $web
    $manifest | ConvertTo-Json -Depth 4 | Set-Content $PidFile

# 7. Wait for backend & frontend readiness.
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    try {
        $b = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health/ready" -TimeoutSec 2
        if ($b.status -eq "ready") { $ready = $true; break }
    } catch { Start-Sleep -Milliseconds 500 }
}
if (-not $ready) { throw "FastAPI backend did not become ready at http://127.0.0.1:8000/health/ready" }

$feReady = $false
for ($i = 0; $i -lt 40; $i++) {
    try {
        $f = Invoke-WebRequest -Uri "http://localhost:3000/en" -UseBasicParsing -TimeoutSec 3
        if ($f.StatusCode -eq 200) { $feReady = $true; break }
    } catch { Start-Sleep -Milliseconds 500 }
}
if (-not $feReady) { throw "Next.js frontend did not become ready at http://localhost:3000/en" }

Write-Host ""
Write-Host "Local M1 stack is READY:"
Write-Host "  Frontend : http://localhost:3000/en"
Write-Host "  Backend  : http://127.0.0.1:8000/health/ready"
Write-Host "  Keycloak : http://localhost:8080 (realms: clinic-local, platform-local)"
Write-Host "  Demo pw  : stored in infra/.env.local (DEMO_USER_PASSWORD)"

} catch {
    Stop-ClinicServers
    throw
}
