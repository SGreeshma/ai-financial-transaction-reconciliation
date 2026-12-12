param([int]$Port = 5173, [int]$ApiPort = 8000)
Set-Location (Join-Path (Split-Path $PSScriptRoot -Parent) 'frontend')
$env:RECONCILIATION_API = "http://127.0.0.1:$ApiPort"
npx vite --port $Port --strictPort
