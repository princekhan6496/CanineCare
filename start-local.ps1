$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
if (-not (Test-Path '.venv/Scripts/python.exe')) { throw 'Run .\setup-windows.ps1 first.' }
docker compose up -d db
if ($LASTEXITCODE -ne 0) { throw 'Docker Compose could not start PostgreSQL.' }
& .\.venv\Scripts\python.exe -m pip check
Push-Location backend
& ..\.venv\Scripts\python.exe -m alembic upgrade head
& ..\.venv\Scripts\python.exe -m app.seed
Pop-Location
Write-Host 'Open three terminals and run:'
Write-Host '1) cd backend; ..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000'
Write-Host '2) cd backend; ..\.venv\Scripts\python.exe -m app.workers.run'
Write-Host '3) cd frontend; npm run dev'
