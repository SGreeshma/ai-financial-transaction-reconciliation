param([int]$Port = 8000)
Set-Location (Join-Path (Split-Path $PSScriptRoot -Parent) 'backend')
& ..\.venv\Scripts\python.exe -m seed.seed
& ..\.venv\Scripts\python.exe -m uvicorn app.main:app --port $Port --reload
