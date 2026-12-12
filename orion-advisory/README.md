# Orion Advisory – Transaction Reconciliation Copilot

AI Reconciliation helps analysts review QID-28638 transaction exceptions, reconcile account history, and decide on proposed corrections, corporate actions, and new transactions.

**All data in this repository is synthetic. Business policies marked "DEMO" are not approved Orion policy.**
Confirm business rules and the downstream import specification before using the application with production data.

## Requirements

Python 3.12, Node 20 or later. No AWS account is needed for local mode.

## Install, initialise and run (Windows PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1            # venv, packages, .env, database, seed, npm
powershell -ExecutionPolicy Bypass -File scripts\start-backend.ps1    # terminal 1, http://127.0.0.1:8000
powershell -ExecutionPolicy Bypass -File scripts\start-frontend.ps1   # terminal 2, http://localhost:5173/advisory/
```

If a port is busy: `start-backend.ps1 -Port 8765` and `start-frontend.ps1 -Port 5199 -ApiPort 8765`.

Manual setup (Windows PowerShell, from this directory):

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
cd backend
& ..\.venv\Scripts\python.exe -m seed.seed
& ..\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

In a second terminal, open `frontend/`, run `npm install` and `npm run dev`, then visit <http://localhost:5173/advisory/>.

`python -m seed.seed --reset` deletes the local SQLite database and reseeds it (development only).
The database and uploaded files live in `data/runtime/`.

## Development login

Sign in as `analyst` using `ORION_DEV_PASSWORD` from `.env`
(default `OrionDemo!2026`). The demo account is created when `ORION_ENV=development`.
Set `ORION_SECRET_KEY` to keep sessions valid across backend restarts.

## Walkthrough

1. Sign in and select a client household. Use the person and account filters to narrow the workspace.
2. Open **Upload** to download a sample scrub, upload it, and check its column mapping and preview. Batch exceptions and checklists are available on the same screen.
3. Open **Dashboard** and select **Run Reconciliation** to process pending uploads and existing account history for the selected scope.
4. Open **Review Queue** to compare original and proposed values, inspect evidence, and record a decision. **Ask AI** helps investigate a proposal. Use the **Corporate Actions**, **New Transaction Proposals**, and **AI Investigation** tabs for their respective workflows.
5. Open **Accepted Transactions** to view accepted corrections and new transactions. Use **Transactions**, **Rules**, **Security**, **AI Traces**, and **Stats** to inspect source history, rules, security reference data, AI activity, and reconciliation totals.

The CSV and XLSX samples hold the same rows. Uploading the second after the first flags its rows as duplicates;
that is intended.

For a history-only example, select `DEMO-ACC-0001` or `DEMO-ACC-0002` and look for transactions whose IDs start with `HIST-E`. Accepted corrections are stored separately from the source records.

## API reference

With the backend running, open <http://127.0.0.1:8000/docs> for the interactive API reference or <http://127.0.0.1:8000/openapi.json> for the OpenAPI schema.

## Amazon Bedrock and Guardrails

Set AI configuration in this application's `.env`. The default `ORION_AI_MODE=local` uses a rule-based checklist.

```
ORION_AI_MODE=bedrock
AWS_REGION=<region>
BEDROCK_MODEL_ID=<model or inference profile ID enabled in your account>
BEDROCK_GUARDRAIL_ID=<guardrail id>
BEDROCK_GUARDRAIL_VERSION=<version>
AWS_BEARER_TOKEN_BEDROCK=<short-term Bedrock API key>
BEDROCK_AUTO_REFRESH_TOKEN=true
```

Never commit `.env`. Short-term keys expire with the IAM session (up to 12 hours) and work only in the region where
they were created. The app uses the official token generator to refresh when AWS source credentials are configured;
otherwise it uses the configured short-term token and reports authentication failures after a real request. The IAM
identity needs `bedrock:InvokeModel` and `bedrock:ApplyGuardrail`. Without a guardrail, or if the guardrail fails or
blocks, no model answer is used.

Analysts can check the backend connection under **Review Queue → AI Investigation → Test Bedrock connectivity**.

If answers are often blocked, check the guardrail's denied topics. In testing, a denied topic named
`PersonalisedTradeInstructions` blocked some reconciliation advice.

## Tests

```powershell
cd backend
& ..\.venv\Scripts\python.exe -m pytest -q
cd ../frontend
npm run build
```

If pytest reports `PermissionError` under `%TEMP%\pytest-of-<user>`, add `--basetemp=.pytest_tmp`.

## Layout

| Path | Contents |
|---|---|
| `backend/app/financial_engine` | Decimal calculations, no I/O |
| `backend/app/rules_engine` | Rule matching, no I/O |
| `backend/app/{reconciliation,corporate_actions,offsets,uploads,imports,ai}` | Domain services |
| `backend/{migrations,seed,tests}` | Schema, synthetic data, tests |
| `frontend/src/features` | One folder per screen |
| `data/` | Master, sample, expected-output and template files ([guide](data/README.md)) |
