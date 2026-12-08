$ErrorActionPreference = 'Stop'

Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Docker is not available. Install and start Docker Desktop, then open a new PowerShell window.'
}

if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
    Write-Host 'Created .env from the safe local template.'
}

Write-Host 'Starting MySQL, MongoDB, the ETL loader, and Streamlit...'
docker compose up --build

