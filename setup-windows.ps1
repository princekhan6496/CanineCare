$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'Python launcher not found. Install Python 3.11.11.' }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js not found. Install Node.js 22 LTS.' }
$pyVersion = (& py -3.11 --version 2>&1)
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 is required.' }
if ($pyVersion -notmatch "3\.11\.11") { throw "This project pins Python 3.11.11; found $pyVersion" }
Write-Host "Using $pyVersion"
if (-not (Test-Path '.venv')) { py -3.11 -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
& .\.venv\Scripts\python.exe -m pip install -r backend/requirements-ai-cpu.txt
& .\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
& .\.venv\Scripts\python.exe -m pip check
if (-not (Test-Path 'backend/.env')) { Copy-Item 'backend/.env.example' 'backend/.env' }
if (-not (Test-Path 'frontend/.env.local')) { Copy-Item 'frontend/.env.local.example' 'frontend/.env.local' }
Push-Location frontend
npm install
if ($LASTEXITCODE -ne 0) { throw 'npm install failed. Check Node.js version and npm registry connectivity.' }
Pop-Location
Write-Host 'Setup complete. Start PostgreSQL with: docker compose up -d db'
