# Creates the nexus role, database and pgvector extension in your
# local PostgreSQL. Usage:
#
#   .\scripts\setup_db.ps1 -PostgresPassword "your-postgres-password"
#
# If pgvector is not installed on the server, install it first
# (https://github.com/pgvector/pgvector) or use docker-compose.yml.

param(
    [Parameter(Mandatory = $true)]
    [string]$PostgresPassword
)

$psql = "C:\Program Files\PostgreSQL\17\bin\psql.exe"
if (-not (Test-Path $psql)) {
    $found = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $found) { Write-Error "psql.exe not found"; exit 1 }
    $psql = $found.FullName
}

$env:PGPASSWORD = $PostgresPassword

Write-Host "Creating role 'nexus'..."
& $psql -U postgres -h localhost -v ON_ERROR_STOP=1 -c `
  "DO `$`$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'nexus') THEN CREATE ROLE nexus LOGIN PASSWORD 'nexus'; ALTER ROLE nexus WITH CREATEDB; END IF; END `$`$;"

Write-Host "Creating database 'nexus_dev_ai'..."
& $psql -U postgres -h localhost -v ON_ERROR_STOP=1 -c `
  "SELECT 'CREATE DATABASE nexus_dev_ai OWNER nexus' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'nexus_dev_ai')\gexec"

Write-Host "Enabling pgvector extension..."
& $psql -U postgres -h localhost -d nexus_dev_ai -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS vector;"
if ($LASTEXITCODE -ne 0) {
    Write-Warning "pgvector extension is not available. Install it from https://github.com/pgvector/pgvector then re-run."
    exit 1
}

Write-Host "`nDone. backend/.env DATABASE_URL is already configured for this setup." -ForegroundColor Green
