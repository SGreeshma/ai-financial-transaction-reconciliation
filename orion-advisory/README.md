# Orion Advisory – Transaction Reconciliation Copilot

Reconciliation of QID-28638 transaction amount exceptions, price consolidation, corporate actions, offsets,
maker-checker approval and custom import preparation.

**All data in this repository is synthetic. Business policies marked "DEMO" are not approved Orion policy.**
Read [Known gaps](docs/delivery_report.md#known-gaps) before relying on it.

## Requirements

Python 3.12, Node 20 or later. No AWS account is needed for local mode.

## Install, initialise and run (Windows PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1            # venv, packages, .env, database, seed, npm
powershell -ExecutionPolicy Bypass -File scripts\start-backend.ps1    # terminal 1, http://127.0.0.1:8000
powershell -ExecutionPolicy Bypass -File scripts\start-frontend.ps1   # terminal 2, http://localhost:5173/advisory/
```

If a port is busy: `start-backend.ps1 -Port 8765` and `start-frontend.ps1 -Port 5199 -ApiPort 8765`.

Manual equivalent (any OS):

```bash
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt   # .venv/bin on macOS/Linux
cp .env.example .env
cd backend
../.venv/Scripts/python -m seed.seed          # migrate, write data files, seed an empty database
../.venv/Scripts/python -m uvicorn app.main:app --port 8000
cd ../frontend && npm install && npm run dev
```

`python -m seed.seed --reset` deletes the local SQLite database and reseeds it (development only).
The database and uploaded files live in `data/runtime/`.

## Development login

Users `analyst`. Password: `ORION_DEV_PASSWORD` from `.env`
(default `OrionDemo!2026`). They are created only when `ORION_ENV=development`.
Set `ORION_SECRET_KEY` to keep sessions valid across backend restarts.

## Walkthrough

1. Sign in (the login page lists the development accounts) and choose a client household.
2. **Uploads** (analyst): download a sample or template, upload it, check the column mapping, run pre-checks.
3. **Overview**: choose scope and data, check the pre-run list, **Run Reconciliation**. Re-running creates no duplicates.
4. **Review Queue**: open a card to compare original and proposed values and evidence. **Ask AI** opens the copilot.
   Accept, reject, request information, edit, or comment. Source records never change.
5. Sign in as **checker**: **Approval Queue** → decide individually, or create a bulk batch of eligible proposals.
6. **Custom Import**: analyst generates; checker approves; XLSX and CSV are then downloadable; analyst records the
   downstream result. **Files & Exports** collects every download.
7. **Corporate Actions**, **New Transaction Proposals**, **Offset Management** and **Processing Checklist** cover the
   other reconciliation work; **Audit Trail** and **AI Observability** show what happened.

The CSV and XLSX samples hold the same rows. Uploading the second after the first flags its rows as duplicates;
that is intended.

## Reconciling existing account history

**Run Reconciliation** on the Overview reconciles its pending uploads and stored history
together (analyst; or press *Run reconciliation*). Uploading a scrub does the same for the selected scope.
Running it again creates nothing new. History corrections go through the same approvals and are exported from
**Custom Import → Account history corrections**. Try account `DEMO-ACC-0001` or `0002`; the `HIST-E..`
records show the cases.

**Upgrading a database created before this change:** the start script migrates it in place and keeps your
data. It will not contain the new demonstration history records; use `python -m seed.seed --reset` if you want
them (this deletes the local database).

## Amazon Bedrock and Guardrails

The app reads **`orion-advisory/.env` only** (not the repository root `.env`). With `ORION_AI_MODE=local` (default)
no model is called: the copilot shows a rule-based checklist labelled as such, with no confidence.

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

The header shows the backend-verified state: Connected, Unavailable, Guardrails unavailable or Request failed. It is
"Connected" only after a real request succeeded (rechecked every 15 minutes). An authenticated Analyst can test it under
**AI Observability → Test Bedrock connectivity**.

If answers are often blocked, check the guardrail's denied topics. In testing, a denied topic named
`PersonalisedTradeInstructions` blocked some reconciliation advice.

## Tests

```bash
cd backend && ../.venv/Scripts/python -m pytest -q
cd ../frontend && npm run build          # type check and production build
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
| `docs/` | [Architecture](docs/architecture/overview.md) · [Business rules](docs/business_rules/rules.md) · [Methodology](docs/financial_methodology/methodology.md) · [Data dictionary](docs/data_dictionary/files.md) · [API](docs/api_documentation/api.md) · [User guide](docs/user_guide/guide.md) · [Delivery report](docs/delivery_report.md) |
