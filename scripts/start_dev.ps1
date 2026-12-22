# Starts both Twiggy Commerce API (:8000) and Twiggy MCP Server (:8001/mcp)
# Usage from repository root:
#   .\scripts\start_dev.ps1

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$Uvicorn = Join-Path $RepoRoot ".venv\Scripts\uvicorn.exe"
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $Uvicorn)) {
    throw "Virtual environment not found at $Uvicorn. Run py -3.12 -m venv .venv and pip install -r backend\requirements.txt first."
}

$EnvFile = Join-Path $RepoRoot "backend\.env"
if (-not (Test-Path $EnvFile)) {
    Copy-Item (Join-Path $RepoRoot "backend\.env.example") $EnvFile
    $Secret = & $Python -c "import secrets; print(secrets.token_urlsafe(32))"
    (Get-Content $EnvFile) -replace "CHANGE_ME_GENERATE_A_STRONG_RANDOM_SECRET", $Secret | Set-Content $EnvFile
    Write-Host "Created backend\.env with a fresh local JWT secret."
}

Write-Host "Starting Twiggy Commerce API on http://127.0.0.1:8000 ..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$RepoRoot'; & '$Uvicorn' app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000"

Write-Host "Starting Twiggy MCP Server on http://127.0.0.1:8001/mcp ..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$RepoRoot'; & '$Uvicorn' mcp_server.server:app --host 127.0.0.1 --port 8001"

Write-Host ""
Write-Host "Ready!"
Write-Host "  Swagger UI : http://127.0.0.1:8000/docs"
Write-Host "  API Health : http://127.0.0.1:8000/api/health"
Write-Host "  MCP Health : http://127.0.0.1:8001/health"
Write-Host "  MCP URL    : http://127.0.0.1:8001/mcp"
