# Creates the UC-09 MCP app-side login role in an existing PostgreSQL volume.
# Login role creation only happens in 01-init.sql when the data volume is empty,
# so an already-initialized cluster needs this one-time step.
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\apply-uc09-role.ps1
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $projectRoot '.env'

$settings = @{}
foreach ($line in [System.IO.File]::ReadAllLines($envPath)) {
    if ($line -match '^([A-Z_]+)=(.*)$') { $settings[$Matches[1]] = $Matches[2] }
}

$required = @('POSTGRES_PASSWORD', 'MCP_APP_ACCESS_PASSWORD', 'POSTGRES_PORT')
foreach ($key in $required) {
    if (-not $settings[$key]) { throw "Missing $key in .env" }
}

$pw = $settings['MCP_APP_ACCESS_PASSWORD']
if ($pw -notmatch '^[0-9a-f]{48}$') { throw 'MCP_APP_ACCESS_PASSWORD must be 48 lowercase hex characters (scripts/init-env.ps1 format)' }

# Inline the literal instead of passing -v pw=...: psql variable substitution
# through docker exec mangles the value on Windows and silently sets a wrong password.
$sql = @"
SELECT 'CREATE ROLE mcp_app_access LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD ''$pw'''
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mcp_app_access')\gexec
ALTER ROLE mcp_app_access PASSWORD '$pw';
GRANT CONNECT ON DATABASE analytics_app TO mcp_app_access;
"@

$temp = Join-Path $env:TEMP 'uc09_role.sql'
[System.IO.File]::WriteAllText($temp, $sql, (New-Object System.Text.UTF8Encoding($false)))

try {
    $tempInContainer = '/tmp/uc09_role.sql'
    docker compose cp $temp "postgres:$tempInContainer"
    docker compose exec -T -e PGPASSWORD=$settings['POSTGRES_PASSWORD'] postgres `
        psql -U bootstrap_admin -d postgres -v ON_ERROR_STOP=1 -f $tempInContainer
    if ($LASTEXITCODE -ne 0) { throw 'Role creation failed' }

    # 004 replaces the direct approval-table grant from 003.
    foreach ($name in @('002_mcp_app_access.sql', '004_mcp_active_approvals.sql')) {
        $migration = Join-Path $projectRoot "data/ingestion/migrations/$name"
        Get-Content -Raw -LiteralPath $migration | docker compose exec -T -e PGPASSWORD=$settings['APP_MIGRATOR_PASSWORD'] postgres `
            psql -U app_migrator -d analytics_app -v ON_ERROR_STOP=1
        if ($LASTEXITCODE -ne 0) { throw "Grant migration failed: $name" }
    }
} finally {
    Remove-Item -LiteralPath $temp -ErrorAction SilentlyContinue
    docker compose exec -T postgres rm -f /tmp/uc09_role.sql 2>$null | Out-Null
}

Write-Output 'mcp_app_access created and grants applied.'
Write-Output 'Verify with: docker compose exec -T postgres psql -U bootstrap_admin -d postgres -c "SELECT rolname FROM pg_roles WHERE rolname LIKE ''mcp_%'';"'
