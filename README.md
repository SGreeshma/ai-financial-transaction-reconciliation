# Transaction Reconciliation Copilot

This project is a web application for reviewing financial transaction exceptions and reconciling account history. Analysts can upload CSV or Excel files, compare proposed corrections with source records, and record decisions on corrections, corporate actions, and new transactions.

The frontend uses React, TypeScript, and Vite. The backend uses FastAPI, SQLAlchemy, and SQLite for local development. The repository includes synthetic demo data, and local mode runs without AWS credentials.

## Quick start on Windows

Install Python 3.12 and Node.js 20 or later. From the repository root, run setup in PowerShell.

```powershell
Set-Location (Get-ChildItem -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'scripts/setup.ps1') } | Select-Object -First 1 -ExpandProperty FullName)
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

From the application directory, run these commands in separate terminals.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-backend.ps1
powershell -ExecutionPolicy Bypass -File scripts\start-frontend.ps1
```

Open [the application](http://localhost:5173/advisory/), sign in as `analyst` using the demo password from `.env`, and choose a client household. Start in **Upload** with a sample file or run reconciliation from **Dashboard** against seeded account history.

See the README in the application directory for the full workflow, testing, and optional Amazon Bedrock setup. FastAPI serves the [interactive API reference](http://127.0.0.1:8000/docs) while the backend is running.
