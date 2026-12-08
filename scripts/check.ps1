$ErrorActionPreference = 'Stop'

Set-Location (Split-Path -Parent $PSScriptRoot)

docker compose ps
docker compose exec app python -m etl.validate
Write-Host 'Open http://localhost:8501 after validation passes.'

