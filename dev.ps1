# Starts the Flask backend (port 5000) and the Vite frontend (port 3000) together.
# Usage from the repo root:  .\dev.ps1
# Ctrl+C stops both.

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"

# First-time setup, skipped once the venv and node_modules exist.
if (-not (Test-Path $python)) {
    Write-Host "Creating backend virtualenv..."
    python -m venv (Join-Path $backend ".venv")
    & $python -m pip install -r (Join-Path $backend "requirements.txt")
}
if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Host "Installing frontend packages..."
    Push-Location $frontend
    npm install
    Pop-Location
}

foreach ($port in 5000, 3000) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        Write-Host "Port $port is already in use. Stop whatever is running there and try again." -ForegroundColor Red
        exit 1
    }
}

Write-Host "Starting backend on http://localhost:5000" -ForegroundColor Cyan
$api = Start-Process -FilePath $python -ArgumentList "run.py" -WorkingDirectory $backend -NoNewWindow -PassThru

try {
    Write-Host "Starting frontend on http://localhost:3000" -ForegroundColor Cyan
    Push-Location $frontend
    npm run dev
}
finally {
    Pop-Location
    # /T also stops the Flask debug reloader's child process.
    taskkill /PID $api.Id /T /F *> $null
    Write-Host "Stopped backend and frontend."
}
