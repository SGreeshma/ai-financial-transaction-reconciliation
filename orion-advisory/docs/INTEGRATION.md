# Orion Advisory – Integration Guide

Transaction Reconciliation Copilot for the **QID-28638** transaction scrub (UC2 "Transaction Unit Bad Amount").

This guide describes the application as it is in branch `u2-updates`. It covers what the application does, how a
reconciliation flows from start to finish, and what a system or team connecting to it needs to know: the inbound
file, the API, the outbound custom-import package, the AI (Amazon Bedrock) connection and the configuration.

> **Status.** All data in the repository is synthetic. Rules and calculation choices marked *DEMO* or *please
> confirm* are not approved business policy. See [§17 Known gaps](#17-known-gaps-and-decisions-still-open)
> before using it with real data.

---

## Contents

1. [Purpose and use cases](#1-purpose-and-use-cases)
2. [Architecture](#2-architecture)
3. [Installation and running](#3-installation-and-running)
4. [Configuration (environment variables)](#4-configuration-environment-variables)
5. [Users, roles and authentication](#5-users-roles-and-authentication)
6. [Data model and the three data layers](#6-data-model-and-the-three-data-layers)
7. [End-to-end application workflow](#7-end-to-end-application-workflow)
8. [Inbound integration: the transaction file](#8-inbound-integration-the-transaction-file)
9. [Rules engine](#9-rules-engine)
10. [Calculations and price consolidation](#10-calculations-and-price-consolidation)
11. [Review workflow: statuses and actions](#11-review-workflow-statuses-and-actions)
12. [Corporate actions, new transactions and offsets](#12-corporate-actions-new-transactions-and-offsets)
13. [Outbound integration: the custom import package](#13-outbound-integration-the-custom-import-package)
14. [AI integration (Amazon Bedrock and Guardrails)](#14-ai-integration-amazon-bedrock-and-guardrails)
15. [API reference](#15-api-reference)
16. [Audit, checklist and traceability](#16-audit-checklist-and-traceability)
17. [Known gaps and decisions still open](#17-known-gaps-and-decisions-still-open)
18. [Integration checklist](#18-integration-checklist)

---

## 1. Purpose and use cases

### 1.1 Business problem

The QID-28638 scrub lists transactions whose type, unit price or amount is wrong. Analysts must read free-text
notes, decide the correct transaction type (Sweeps, Mergers, Cash in Lieu, …), leave protected records untouched,
correct price and amount **without ever changing Units**, and prepare a custom import file for the downstream
accounting system. Doing this by hand leads to inconsistent mappings, missed exclusions and wrong updates.

### 1.2 What the application does

- Classifies each note against approved Buy/Sell mappings, mergers, fees and cash-in-lieu activity.
- Identifies records that must stay untouched (protected, reversed, paydown, liquidation, zero values).
- Checks the price and the calculated amount against the price table or a consolidated reference price.
- Reconciles uploaded scrub rows **and** the stored account history together.
- Checks corporate actions (split, merger, spin-off, cash in lieu) and proposes missing legs.
- Tracks outstanding balances and proposes offsets.
- Lets the Analyst accept, edit, reject or investigate each proposal, with a reason recorded for every decision.
- Produces the custom import file only from approved values.
- Optionally explains a row with an AI copilot (advisory only — it never changes values).

### 1.3 Use cases

| # | Use case | Trigger | Outcome |
|---|---|---|---|
| UC-1 | **Transaction type correction** | Note matches an approved mapping (e.g. Buy + "Merger") | Type proposed (e.g. `Buy - Merge In Exchange`); price and amount validated |
| UC-2 | **Price / amount correction** | Price Table Price differs from Unit Price, or amount ≠ units × price | Price from price table; amount = original units × price; units unchanged |
| UC-3 | **Price consolidation** | Type is `Sell Exchange` | Price = consolidation of comparable trades (average by default); exception if it differs from the price table |
| UC-4 | **Protected record** | Note contains "merging to live downloading" | `PROTECTED` – never edited, approved or exported |
| UC-5 | **Reversed transaction** | "reversed" in notes, type or status | `SKIPPED_REVERSED` – left untouched |
| UC-6 | **Paydown / liquidation** | Word in notes or type | `EXCLUDED` – left in the scrub |
| UC-7 | **Zero values** | Price Table Price = 0 or Calculated Amount = 0 | `ZERO_VALUE` – left in the scrub |
| UC-8 | **Manual review** | Fees, FC_CIL / cash in lieu / fractional, distribution, contribution, ambiguous adjustment, unknown note, conflicting mappings | `MANUAL_REVIEW` – Analyst decides; a reason is required |
| UC-9 | **Data exception** | Missing ID/date/units/security, unknown account, currency mismatch, out-of-scope row, duplicate, amount mismatch | `EXCEPTION` – source problems cannot be overridden; reject and re-upload |
| UC-10 | **Existing history reconciliation** | Run reconciliation on a scope | Stored transactions assessed with the same rules; most become `NO_ACTION` (reference evidence) |
| UC-11 | **Upload ↔ history linking** | Uploaded row has the same account + transaction ID as a stored record | History record becomes `LINKED_TO_UPLOAD`; only the upload row is correctable |
| UC-12 | **Stock split** | Corporate event `STOCK_SPLIT` | Expected additional units; missing leg can be proposed as a new transaction |
| UC-13 | **Merger** | Event `MERGER` | Outgoing, incoming and cash legs; fraction paid as cash in lieu |
| UC-14 | **Spin-off** | Event `SPIN_OFF` | Child units and cost allocation; missing child leg proposable |
| UC-15 | **Cash in lieu / fractional shares** | Event `FRACTIONAL` or merger/spin-off remainder | Fraction × approved fractional price; no price → no proposal |
| UC-16 | **Offset** | Outstanding balance on account + security + currency + event + date | Offset proposal with evidence, then decision |
| UC-17 | **Custom import** | Approved proposals in a batch or account | Balancing lines (Adjustment / Update) generated, approved, downloaded, downstream result recorded |
| UC-18 | **AI explanation / investigation** | Analyst asks about a row | Masked, guarded model call; structured advice shown, never applied |

---

## 2. Architecture

```
Browser (React + MUI, Vite dev server :5173)
        │  /api/*  (proxied to the backend)
        ▼
FastAPI backend (:8000)  ── app/api: system · operations · rules_ai · workspace
        │
        ├── uploads ── reconciliation ── corporate_actions ── offsets ── imports ── ai ──► Amazon Bedrock
        │                                                                             + Guardrails (optional)
        ├── rules_engine       (pure: rule matching, no I/O)
        ├── financial_engine   (pure: Decimal calculations, no I/O)
        ▼
SQLAlchemy models ──► SQLite (data/runtime/orion.db), schema managed by Alembic (PostgreSQL-compatible design)
```

| Layer | Location | Notes |
|---|---|---|
| Frontend | `frontend/src` | One folder per screen under `features/` |
| API routers | `backend/app/api` | All routes under `/api` |
| Domain services | `backend/app/{uploads,reconciliation,corporate_actions,offsets,imports,ai,services}` | |
| Rule matching | `backend/app/rules_engine/engine.py` | Deterministic, no fuzzy matching |
| Calculations | `backend/app/financial_engine` | `Decimal` only; floats are rejected |
| Database | `backend/app/models`, `backend/migrations` | Migrations `0001`–`0005` |
| Seed data | `backend/seed`, `data/master` | Synthetic households, accounts, securities, rules |
| Runtime files | `data/runtime/` | Database, stored uploads, export packages |

**Ports:** backend `8000`, frontend `5173`. The frontend reaches the backend through the Vite proxy; set
`ORION_API` (or use `start-frontend.ps1 -ApiPort`) if the backend runs elsewhere. CORS allows only
`http://localhost:5173` and `http://127.0.0.1:5173`.

---

## 3. Installation and running

**Requirements:** Python 3.12+, Node 20+. No AWS account is needed in local AI mode.

### Windows (PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1            # venv, packages, .env, database, seed, npm
powershell -ExecutionPolicy Bypass -File scripts\start-backend.ps1    # terminal 1 → http://127.0.0.1:8000
powershell -ExecutionPolicy Bypass -File scripts\start-frontend.ps1   # terminal 2 → http://localhost:5173
```

Other ports: `start-backend.ps1 -Port 8765` and `start-frontend.ps1 -Port 5199 -ApiPort 8765`.

### Manual (any OS)

```bash
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt   # .venv/bin on macOS/Linux
cp .env.example .env
cd backend
../.venv/Scripts/python -m seed.seed            # migrate, write sample files, seed an empty database
../.venv/Scripts/python -m uvicorn app.main:app --port 8000
cd ../frontend && npm install && npm run dev
```

- `python -m seed.seed --reset` deletes and reseeds the local database (development only).
- Interactive API docs (OpenAPI/Swagger): `http://127.0.0.1:8000/docs`.
- Health check: `GET /api/health` → `{"status": "ok"}`.
- Tests: `cd backend && ../.venv/Scripts/python -m pytest -q`; frontend: `cd frontend && npm run build`.

> The seed rewrites the sample `.xlsx` files under `data/` on every run, so `git pull` may report local
> changes to them. They are generated files: `git checkout -- data` and pull again.

---

## 4. Configuration (environment variables)

The backend reads `orion-advisory/.env` (only this file) at start-up. Values already set in the process
environment win. **Never commit `.env`.** Restart the backend after any change.

| Variable | Default | Purpose |
|---|---|---|
| `ORION_ENV` | `development` | `development` seeds the demo user and enables development-only switches; anything else is treated as production |
| `ORION_SECRET_KEY` | random per start | Signs login tokens. Set a long random value, or every restart signs everyone out |
| `ORION_DEV_PASSWORD` | `OrionDemo!2026` | Password of the seeded `analyst` user (development only) |
| `DATABASE_URL` | `sqlite:///data/runtime/orion.db` | SQLAlchemy URL |
| `ORION_DATA_DIR` | `orion-advisory/data` | Master data, samples, templates |
| `ORION_RUNTIME_DIR` | `<data>/runtime` | Database, stored uploads (`uploads/`), export packages (`exports/`) |
| `ORION_AI_MODE` | `local` | `local` = no model call, rule-based checklist only; `bedrock` = call Amazon Bedrock |
| `AWS_REGION` | `us-east-1` | Region of the model, guardrail and API key |
| `BEDROCK_MODEL_ID` | – | e.g. `amazon.nova-pro-v1:0` (or an inference profile ID) |
| `BEDROCK_GUARDRAIL_ID` | – | Guardrail ID (short ID, not the name) |
| `BEDROCK_GUARDRAIL_VERSION` | – | Number only, e.g. `1` (not "Version 1"), or `DRAFT` |
| `BEDROCK_ALLOW_NO_GUARDRAIL` | `false` | `true` lets the model be called with no guardrail. **Ignored unless `ORION_ENV=development`** |
| `AWS_BEARER_TOKEN_BEDROCK` | – | Short-term Bedrock API key (expires with the IAM session, max 12 h, region-bound) |
| `BEDROCK_AUTO_REFRESH_TOKEN` | `true` | If AWS CLI credentials exist on the machine, generate a fresh key for every request |
| `BEDROCK_TIMEOUT_SECONDS` | `30` | Model read timeout |
| `BEDROCK_MAX_TOKENS` | `700` | Maximum reply tokens |
| `ORION_API` (frontend) | `http://127.0.0.1:8000` | Backend address used by the Vite proxy |

Database-held settings (table `application_settings`, read through `GET /api/reference`):
`transaction_types`, `custodian_reference`, `currency_precision`, `price_methodologies`, `rounding_mode`,
`pricing_methodology`, `price_matching`, `import_mapping`, `ai_pricing`. There is no settings editor in the
current UI; they are loaded by the seed.

---

## 5. Users, roles and authentication

### 5.1 Users and roles

Since migration `0005_analyst_only` there is **one role, `ANALYST`**, and one seeded user:

| Username | Role | Password |
|---|---|---|
| `analyst` | ANALYST | value of `ORION_DEV_PASSWORD` (default `OrionDemo!2026`) |

- The user is created only when `ORION_ENV=development`.
- The earlier `checker`, `admin` and `auditor` users are deactivated by the migration. There is **no separate
  checker step**: the Analyst's acceptance is the final approval (maker-checker was removed in this branch).
- There is no user-management or password-change endpoint in this branch.

### 5.2 Authentication

```http
POST /api/auth/login
Content-Type: application/json

{"username": "analyst", "password": "…"}
```

Response:

```json
{"token": "<body>.<signature>", "username": "analyst", "display_name": "…", "roles": ["ANALYST"]}
```

Send the token on every other call: `Authorization: Bearer <token>`.

- Tokens are HMAC-SHA256 signed with `ORION_SECRET_KEY` and expire after **8 hours**.
- Passwords are stored as scrypt hashes.
- Unauthenticated endpoints: `POST /api/auth/login`, `GET /api/auth/demo`, `GET /api/health`.
- `401` = missing/expired token; `403` = role missing.
- Failed and successful logins are written to the audit log.

---

## 6. Data model and the three data layers

| Layer | Tables | Rule |
|---|---|---|
| **Original** | `uploaded_transaction_rows`, `transactions`, retained source file | Never updated or deleted (database triggers block it) |
| **Proposed** | `proposed_transaction_changes`, `proposed_new_transactions`, `offset_records` | Engine output; never written back to the source |
| **Approved** | `approved_*` columns on the proposal | Set only by an Analyst decision; the only values that feed the import, as balancing lines next to the booked transaction ([§13.4](#134-balancing-lines-the-booked-transaction-is-never-overwritten)) |

**Units are never changed.** The request schemas reject unknown fields (a client cannot send units), the
proposal table has no units column, the engine takes units only as input, and the import recomputes the amount
from the original units.

Main tables:

| Group | Tables |
|---|---|
| Master data | `households`, `persons`, `accounts`, `securities`, `price_references` |
| Source data | `upload_batches`, `uploaded_transaction_rows`, `transactions` (stored history) |
| Rules | `reconciliation_rules`, `rule_version_history` |
| Proposals | `proposed_transaction_changes`, `proposed_new_transactions`, `offset_records`, `outstanding_items` |
| Corporate actions | `corporate_actions`, `corporate_action_positions` |
| Processing | `reconciliation_runs`, `processing_checklist`, `import_batches`, `import_row_errors` |
| Security & audit | `application_users`, `application_roles`, `user_role_assignments`, `approval_history`, `audit_logs` |
| AI | `ai_conversations`, `ai_interaction_logs` |
| Configuration | `application_settings` |

Full column list: [data_dictionary/database_columns.md](data_dictionary/database_columns.md).

**Seeded demo data:** 2 households (`H300101` Household Sample 01, `H300102` Household Sample 02), 2 persons,
4 accounts (`DEMO-ACC-0001`…`0004`; `0004` is INR), 4 securities (`SEC-DEMO-ABC/XYZ/DEF/GHI`), 64 history
transactions, 4 corporate events, 5 outstanding items, 33 sample scrub rows.

**Numeric values in the API are decimal strings** (e.g. `"177.610000"`), never JSON numbers.

---

## 7. End-to-end application workflow

### 7.1 Screens (current UI)

| Screen | Route | Contents |
|---|---|---|
| Login | – | Username/password; "Use Analyst demo account" in development |
| Client selection | `/clients` | Choose household (then person/account in the header) |
| Dashboard (Overview) | `/` | Scope summary, pre-run checks, **Run Reconciliation** |
| Review | `/review` | Tabs: **Review Queue**, **Corporate Actions**, **New Transaction Proposals**, **AI Investigation** |
| Accepted Transactions | `/accepted` | Every accepted correction (booked vs accepted values, adjustment, import lines, who/when/why, import status) and every accepted new transaction, for the selected scope. Read-only |
| Transactions | `/transactions` | Uploaded and stored records with their status |
| Upload | `/uploads` | Samples/templates, upload, column mapping, batches, checklist CSV |
| Rules | `/rules` | Rule set, rule test, version history |
| Security | `/securities` | Security reference and prices |

Custom Import, Offsets, Processing Checklist, Price Consolidation and Files & Exports pages exist in
`frontend/src/features` but are **not linked in the navigation** of this branch. Their APIs work
(see [§15](#15-api-reference)).

### 7.2 Flow

```mermaid
flowchart TD
    A[Login] --> B[Select household / person / account]
    B --> C[Upload scrub file<br/>preview + column mapping]
    C --> D[Batch created<br/>rows stored as text, SHA-256 kept]
    D --> E[Automatic reconciliation<br/>upload batch + stored history of scope]
    B --> E2[Run Reconciliation on Dashboard<br/>preflight → run]
    E2 --> E
    E --> F{Rules engine<br/>per record}
    F -->|Protected / Reversed / Excluded / Zero| L[Locked – left untouched]
    F -->|No trigger on history| N[NO_ACTION – evidence only]
    F -->|Mapped / price check| R[NEEDS_REVIEW]
    F -->|Manual-review rule / unknown| M[MANUAL_REVIEW]
    F -->|Data problem| X[EXCEPTION]
    R & M & X --> Q[Review Queue<br/>evidence · calculation · AI copilot]
    Q -->|accept / edit_accept| AP[APPROVED – final]
    Q -->|edit / request_evidence / investigate| IP[IN_PROGRESS]
    IP --> Q
    Q -->|reject| RJ[REJECTED]
    AP --> G[Generate custom import]
    G --> H[Import GENERATED → Analyst approves]
    H --> I[Download XLSX / CSV package]
    I --> J[Load into downstream system]
    J --> K[Record result: IMPORTED or FAILED]
    B --> CA[Corporate actions: evaluate legs → propose missing legs → accept/reject]
    B --> OF[Offsets: group balances → propose offset → approve/reject]
```

### 7.3 Step by step (with API calls)

| Step | Who | UI | API |
|---|---|---|---|
| 1. Sign in | Analyst | Login | `POST /api/auth/login` |
| 2. Choose scope | Analyst | Client selection | `GET /api/clients`, `GET /api/master` |
| 3. Preview file | Analyst | Upload | `POST /api/uploads/preview` (multipart) |
| 4. Upload with mapping | Analyst | Upload | `POST /api/uploads` (multipart). Runs reconciliation of the batch and the scope's history, creates the checklist |
| 5. (Re)run reconciliation | Analyst | Dashboard | `POST /api/reconciliation/preflight` then `POST /api/reconciliation/run` |
| 6. Work the queue | Analyst | Review Queue | `GET /api/queue` or `GET /api/workbench`, `GET /api/workbench/{id}` |
| 7. Ask AI (optional) | Analyst | Review Queue / AI Investigation | `POST /api/ai/investigate/{id}`, `POST /api/ai/explain/{id}` |
| 8. Decide | Analyst | Review Queue | `POST /api/workbench/{id}/action`, `POST /api/workbench/bulk` |
| 9. Corporate actions | Analyst | Corporate Actions / New Transaction Proposals | `GET /api/corporate-actions`, `POST …/{id}/propose`, `POST …/{id}/action`, `POST /api/new-transactions/{id}/action` |
| 10. Offsets | Analyst | (API) | `GET /api/offsets`, `POST /api/offsets`, `POST /api/offsets/{id}/action` |
| 11. Checklist | Analyst | Upload → Checklist CSV | `GET /api/checklist/{batch_id}`, `POST /api/checklist/items/{item_id}` |
| 12. Generate import | Analyst | (API) | `GET /api/imports/preview/{batch_id}`, `POST /api/imports` |
| 13. Approve import | Analyst | (API) | `POST /api/imports/{id}/action` `{"action":"approve"}` |
| 14. Download | Analyst | (API) | `GET /api/imports/{id}/download/{kind}` |
| 15. Record downstream result | Analyst | (API) | `POST /api/imports/{id}/action` `{"action":"imported"}` or `"failed"` |
| 16. Audit | Anyone signed in | – | `GET /api/audit/events`, `GET /api/audit` |

Re-running reconciliation is idempotent: it creates no duplicates and refreshes only proposals nobody has acted
on. Batches that already have a generated import are not re-assessed.

---

## 8. Inbound integration: the transaction file

### 8.1 File rules

| Rule | Value |
|---|---|
| Formats | `.csv` (UTF-8, BOM allowed) or `.xlsx` (worksheet selectable; first sheet by default) |
| Maximum size | 10 MB |
| Maximum rows | 20,000 |
| Header row | Required; duplicate headers are rejected |
| Duplicate file | Same SHA-256 as an earlier upload → `409 duplicate file` |
| Storage | File kept byte for byte in `data/runtime/uploads/<sha256>.<ext>`; every cell stored as text |
| XLSX numbers | Stored by value (`15.00` → `15`); the display format remains only in the retained file |
| Negative numbers | `-12.5` or `(12.5)`; thousands separators `,` are removed |

### 8.2 Columns (template layout)

Column names are mapped at upload, so the source may use different headers. Download the template from
`GET /api/files/template?fmt=xlsx|csv`.

| Field key | Default header | Required | Meaning |
|---|---|---|---|
| `transaction_id` | Transaction ID | yes | Source identifier, never changed |
| `household_id` | Household ID | no | |
| `household_name` | Household Name | no | |
| `person_id` | Person ID | no | |
| `account_number` | Account Number | yes | Must exist in `accounts` and be inside the selected scope |
| `account_name` | Account Name | no | |
| `security_id` | Security ID | yes | Must exist in `securities` |
| `security_symbol` | Security Symbol | no | |
| `security_description` | Security Description | no | |
| `transaction_date` | Transaction Date | yes | `YYYY-MM-DD` |
| `effective_date` | Effective Date | no | Defaults to the transaction date |
| `transaction_type` | Transaction Type | yes | Original type |
| `transaction_side` | Transaction Side | yes | `Buy` or `Sell` – used by mappings |
| `description` | Description | yes | Preserved exactly |
| `notes` | Notes | yes | Free text that drives the rules |
| `units` | Units | yes | Original units – **never changed** |
| `unit_price` | Unit Price | yes | Original price |
| `amount` | Amount | yes | Original amount |
| `currency` | Currency | yes | ISO code; must equal the account currency |
| `custodian` | Custodian | no | |
| `price_table_price` | Price Table Price | yes | Price source for the correction |
| `calculated_amount_price_table` | Calculated Amount Price Table | yes | Checked against \|units\| × Price Table Price |
| `transaction_status` | Transaction Status | no | "Reversed" is skipped |

### 8.3 Upload calls

**Preview** – returns worksheets, headers, the first 10 rows, a suggested mapping, field list, mapping problems
and `duplicate_of`:

```bash
curl -H "Authorization: Bearer $TOKEN" -F "file=@scrub.xlsx" -F "worksheet=" \
     http://127.0.0.1:8000/api/uploads/preview
```

**Upload** – `mapping` is a JSON object *field key → source header*. `household_id`, `person_id` and
`account_id` are the **database IDs** from `GET /api/master` (not the business codes). `account_id` is
optional; the person must belong to the household and the account to the person.

```bash
curl -H "Authorization: Bearer $TOKEN" \
     -F "file=@scrub.xlsx" \
     -F 'mapping={"transaction_id":"Transaction ID","account_number":"Account Number", … }' \
     -F "household_id=1" -F "person_id=1" -F "account_id=" -F "worksheet=" \
     http://127.0.0.1:8000/api/uploads
```

Response: the batch (`batch_id` like `BATCH-0001`, `processing_status`, `import_status`, counts, …).

Only the scrub file can be uploaded. History, corporate-action, price-reference and outstanding-balance data are
loaded by the seed (`data/sample_uploads/*` are readable copies); there is no upload endpoint for them.

---

## 9. Rules engine

Source: `backend/app/rules_engine/engine.py`; rule set: `data/master/reconciliation_rules.csv`.

### 9.1 Evaluation order

Rules are evaluated by category, then by `priority` (lower wins), then by rule code. **Every matched rule is
kept as a reason**, not only the deciding one.

| Rank | Category | Outcome |
|---|---|---|
| 1 | `PROTECTED` | `PROTECTED` |
| 2 | `REVERSED` | `SKIPPED_REVERSED` |
| 3 | `EXCLUSION` | `EXCLUDED` |
| 4 | `ZERO_VALUE` | `ZERO_VALUE` |
| 5 | `MAPPING` | Type proposed (`MAPPED`, or manual review if the rule says so) |
| 6 | `MANUAL_REVIEW` | `MANUAL_REVIEW` – **overrides a mapping**, so an ambiguous note is never auto-mapped |
| – | nothing matched | `MANUAL_REVIEW` with `UNKNOWN_MAPPING` |

Two equal-priority mappings with different targets → `MANUAL_REVIEW` with `CONFLICTING_MAPPINGS`.

### 9.2 Match types

| Type | Meaning |
|---|---|
| `NORMALIZED` | Equal after lower-casing, collapsing spaces and trimming ` .;:,!-` |
| `EXACT` / `CASE_INSENSITIVE` | Exact text / exact ignoring case |
| `PHRASE` | Whole word or phrase anywhere in the normalised text |
| `REGEX` | Case-insensitive regular expression |
| `FIELD_ZERO` | The named numeric field equals zero |

A rule may also be limited by side, account, security, existing transaction type and effective dates. Only
active, approved rules within their dates apply. Rule changes apply to later runs, not existing batches.

### 9.3 Seeded rules

| Rule | Side | Pattern | Result |
|---|---|---|---|
| BUY_ADJUSTMENTS | Buy | Adjustments | Buy - Merge In Exchange |
| BUY_STOCK_DIVIDEND | Buy | Stock dividend | Buy - Stock Split |
| BUY_REINVESTED_DIVIDEND | Buy | Reinvested to dividend | Buy - Dividend Reinvested |
| BUY_EXPIRED | Buy | Expired | Buy - Expired |
| BUY_MERGER | Buy | Merger | Buy - Merge In Exchange |
| SELL_MERGER | Sell | merger | Sell - merge out exchange |
| SELL_ADJUSTMENT | Sell | Adjustment | Sell - merge out exchange |
| SELL_EXPIRED | Sell | Expired | Sell - Expired |
| SELL_TRANSFER_SECURITIES | Sell | Transfer securities | Sell - merge out exchange |
| PROTECT_LIVE_DOWNLOADING | – | "merging to live downloading" | Protected |
| REVERSED_TRANSACTION | – | "reversed" in notes/type/status | Skipped |
| IGNORE_PAYDOWN / LEAVE_LIQUIDATION | – | "paydown" / "liquidation" in notes/type | Excluded |
| ZERO_PRICE_TABLE_PRICE / ZERO_CALCULATED_AMOUNT | – | field = 0 | Zero value |
| MANUAL_FEES, MANUAL_FC_CIL, MANUAL_UNKNOWN_DISTRIBUTION, MANUAL_UNKNOWN_CONTRIBUTION, MANUAL_AMBIGUOUS_ADJUSTMENT | – | fees; fc_cil / cash in lieu / fractional; distribution; contribution; adjustment + extra text | Manual review |

Rules API: `GET /api/rules`, `POST /api/rules/{id}/test`, `GET /api/rules/history/{rule_code}`. Creating and
revising rules is not exposed in this branch.

---

## 10. Calculations and price consolidation

All arithmetic uses Python `Decimal`. Prices and units keep 6 decimals; money uses the currency precision
table (USD/EUR/GBP/INR 2, JPY 0). Rounding mode is a setting (default `ROUND_HALF_UP`).

### 10.1 Uploaded row

1. **Price source**
   - Type in `price_matching.consolidation_types` (default `Sell Exchange`) → consolidated price (§10.3). If it
     differs from the Price Table Price → exception `PRICE_TABLE_DIFFERS_FROM_CONSOLIDATED_PRICE`.
   - Otherwise → **Price Table Price** (`PRICE_TABLE_PRICE`). Blank → `MISSING_REFERENCE_PRICE`.
   - Negative price → `NEGATIVE_PRICE`.
2. **Proposed amount** = \|original units\| × price, rounded, signed like the original amount (like the units if
   the amount is blank or zero).
3. **Check** Calculated Amount Price Table: its magnitude must equal the proposed amount exactly (no tolerance),
   else `CALCULATED_AMOUNT_MISMATCH`; sign must agree, else `SIGN_MISMATCH`; blank → `MISSING_CALCULATED_AMOUNT`.
4. Stored with the proposal: inputs, outputs, method, reference IDs, price and amount differences, rule and rule
   version.

### 10.2 Stored history record

| Record | Result |
|---|---|
| Protected / reversed / excluded / zero by a rule | Left untouched |
| No trigger | `NO_ACTION` – reference evidence only |
| Mapping changes the type only | Type proposed; recorded price retained (`RECORDED_PRICE_RETAINED`) |
| `Sell Exchange` | Consolidated price |
| Amount ≠ units × price, or blank / zero value | Approved reference price (`APPROVED_REFERENCE_PRICE`); none → `MISSING_REFERENCE_PRICE` |
| Booking differs from its corporate action | `EXCEPTION` (`CORPORATE_ACTION_DIFFERENCE` / `_UNEXPLAINED`) |
| Duplicate ID in history | `EXCEPTION` (`DUPLICATE_TRANSACTION`) |
| Manual-review rule | `MANUAL_REVIEW` |

### 10.3 Price consolidation

Eligible comparables: same security, effective date and currency; same account (household-wide only if
configured); comparable types (Sell, Sell Exchange); consistent amount; positive price; non-zero units; not the
target itself; not duplicate or reversed. Methods: arithmetic average (default), Σ(units×price)/Σ\|units\|,
median, or a single approved `price_references` entry. No eligible evidence → no price. Rejected candidates are
shown with their reason (`GET /api/price-consolidation`).

---

## 11. Review workflow: statuses and actions

### 11.1 Proposal statuses (`final_status`)

| Status | Meaning | Actionable |
|---|---|---|
| `NEEDS_REVIEW` | Valid proposal awaiting decision | yes |
| `MANUAL_REVIEW` | Rule requires a human decision | yes (reason required to accept) |
| `EXCEPTION` | Data/validation problem | accept only if not a source problem (reason required) |
| `IN_PROGRESS` | Edited, awaiting evidence, or under investigation | yes |
| `APPROVED` | Final – values copied to `approved_*` | no |
| `REJECTED` | Rejected with a reason | no |
| `PROTECTED`, `EXCLUDED`, `ZERO_VALUE`, `SKIPPED_REVERSED` | Locked – never edited, approved or exported | no |
| `NO_ACTION` | History record with nothing to correct | evidence only |
| `LINKED_TO_UPLOAD` | History record handled on its uploaded row | no |
| `NOT_EVALUATED` | History record not yet reconciled (listing only) | – |

Queue tabs: *Needs review* (`NEEDS_REVIEW`, `MANUAL_REVIEW`), *In progress*, *Approved*, *Exceptions*
(`EXCEPTION` + locked), *Rejected*.

### 11.2 Actions – `POST /api/workbench/{id}/action`

Body: `{"action": "...", "reason": "...", "proposed_transaction_type": "...", "proposed_unit_price": "12.34"}`
(price as a decimal string; no units field exists).

| Action | Result | Reason |
|---|---|---|
| `accept` (alias `approve`) | `APPROVED`; proposed values copied to approved values | required for `EXCEPTION` / `MANUAL_REVIEW` |
| `edit_accept` | Override type/price, recompute amount, then `APPROVED` | as above |
| `edit` | Override type/price, recompute amount → `IN_PROGRESS` (`EDITED`) | required |
| `reject` | `REJECTED` | required |
| `request_evidence` | `IN_PROGRESS` (`EVIDENCE_REQUESTED`) | required |
| `investigate` | `IN_PROGRESS` (`INVESTIGATING`) | required |
| `comment` | No change; comment recorded in history | required |

Acceptance is refused (`409`) when: the row is locked or already approved; type, price or amount is missing;
it is a duplicate; it has a source blocker (`CURRENCY_MISMATCH`, `OUTSIDE_SELECTED_*`, `MISSING_TRANSACTION_ID`,
`UNKNOWN_ACCOUNT`, `MISSING_SECURITY_ID`, `UNKNOWN_SECURITY`, `MISSING_UNITS`, `MISSING_DATE`, `INVALID_*`,
`HISTORY_MISMATCH`, `ALREADY_PROPOSED_ON_HISTORY`, `CORPORATE_ACTION_*`); the same transaction ID is already
approved on another row; or the batch is already imported.

### 11.3 Bulk approval – `POST /api/workbench/bulk`

`{"ids": [1,2,3], "action": "approve", "reason": "..."}` → `{"bulk_id": "BULK-…", "done": [...], "failed":
[{"id": …, "error": "…"}]}`. Each item is processed independently. Eligible only if status is `NEEDS_REVIEW` or
`IN_PROGRESS`, type/price/amount present, no source problem or duplicate, and price evidence not missing.
`MANUAL_REVIEW` and `EXCEPTION` items are never bulk-approved.

---

## 12. Corporate actions, new transactions and offsets

### 12.1 Corporate actions

Events (`corporate_actions`) with holdings (`corporate_action_positions`) produce **expected legs** per account,
compared with stored transactions tagged to the same event:

| Event | Expected legs | Booked types matched |
|---|---|---|
| `STOCK_SPLIT` a:b | `SPLIT_UNITS` (additional units only; price × b/a) | Stock Split, Buy - Stock Split |
| `MERGER` | `OUTGOING`, `INCOMING` (units × ratio, whole units), `CASH` (cash per share), `CASH_IN_LIEU` (fraction) | Sell - merge out exchange / Buy - Merge In Exchange / Merger Cash / Cash in Lieu |
| `SPIN_OFF` | `SPINOFF_CHILD` (parent units × ratio; value × allocation), `CASH_IN_LIEU` | Spin-off, Cash in Lieu |
| `FRACTIONAL` | `CASH_IN_LIEU` = fraction × approved fractional price | Cash in Lieu |

Leg status: `MATCHED` (booked units/amount equal expected), `DIFFERENCE` (partial or different booking —
investigate), `MISSING` (nothing booked). Only a `MISSING` leg with a known price and amount is **proposable**.
Fractional delivery follows the custodian table. No approved price → no proposal.

API: `GET /api/corporate-actions` (evaluation), `POST /api/corporate-actions/{id}/propose` (creates
`proposed_new_transactions` with IDs `NEW-…`, never duplicates), `POST /api/corporate-actions/{id}/action`
`{"action": "accept"|"reject", "comment": …}`.

### 12.2 New transaction proposals

`GET /api/new-transactions`; decide with `POST /api/new-transactions/{id}/action`
`{"action": "accept"|"reject", "comment": …}` (`PENDING_ANALYST` → `APPROVED` / `REJECTED`; reject needs a
comment). **Approved new transactions are not yet written to the custom import** (no downstream specification).

### 12.3 Offsets

Outstanding items are grouped by account, security, currency, event and date. Offset = −remaining balance;
a partial offset must have the opposite sign and not exceed it, and respect currency decimals.

`POST /api/offsets`:

```json
{"group_key": "<from GET /api/offsets>", "amount": "-125.00", "reason": "…", "evidence": "…",
 "transaction_ids": ["<IDs from the group>"]}
```

Reason, evidence and supporting IDs are mandatory; only one pending offset per group. Decide with
`POST /api/offsets/{id}/action` `{"action": "approve"|"reject", "comment": …}`. Approved offsets are not yet in
the custom import.

---

## 13. Outbound integration: the custom import package

This is the hand-off to the downstream accounting system. The business procedure it supports:
1. Enter Transaction ID. 2. Put the Price Table Price in Unit Price. 3. Put the Calculated Amount Price Table in
Amount. 4. Save. 5. Click *New Import* in the Custom Import tab.

### 13.1 Lifecycle

```mermaid
stateDiagram-v2
    [*] --> GENERATED: POST /api/imports
    GENERATED --> APPROVED: action approve
    GENERATED --> REJECTED: action reject (comment required)
    APPROVED --> IMPORTED: action imported
    APPROVED --> FAILED: action failed
```

The source upload batch carries the same status in `import_status` (`NOT_GENERATED` before generation).

### 13.2 Generating

- Preview: `GET /api/imports/preview/{batch_id}` (upload batch) or `GET /api/imports/preview-history/{account_id}`
  (history corrections of one account).
- Generate: `POST /api/imports` with **exactly one** of `{"batch_id": n}` or `{"account_id": n}`. Returns the
  import batch (`import_batch_id` like `IMP-0001`). `409` if no approved rows are ready.

A row is exported only if **all** hold: status `APPROVED` with an Analyst acceptance; transaction ID, type, unit
price, amount and currency present; unit price > 0; approved amount equals *original units × approved price*
(value and sign); not a duplicate transaction ID in the export; not already in an active import
(`GENERATED`/`APPROVED`/`IMPORTED`); booked amount + adjustment equals the approved amount. Everything else goes
to `rejected_rows.csv` with reasons. Locked rows are never exported.

### 13.3 Files (`data/runtime/exports/<IMP-…>/`)

| `kind` for download | File | Released |
|---|---|---|
| `import` | `approved_import.xlsx` (sheet "Custom Import", all cells text) | after approval |
| `import_csv` | `approved_import.csv` (UTF-8 with BOM) | after approval |
| `rejected` | `rejected_rows.csv` – Source Row, Transaction ID, Status, Reasons | always |
| `exceptions` | `exception_report.csv` – rejected rows that were not approved | always |
| `checklist` | `checklist.csv` – Category, Item, Transaction ID, Status, Reason, Resolved By, Comment, Evidence | always |
| `summary` | `import_summary.csv` – batch, source, source SHA-256, counts, mapping status | always |
| `all` | `package.zip` with every released file | always (import files only if approved) |

`GET /api/imports/{id}/download/{kind}` — every download is audited. Downloading the import file before
approval returns `403`.

### 13.4 Balancing lines: the booked transaction is never overwritten

Each approved correction becomes one or two **lines**. The booked transaction keeps its units, price and
amount; the correction is added beside it so the totals balance.

| Line | When | Transaction ID | Replaces Transaction ID | Units | Unit Price | Amount |
|---|---|---|---|---|---|---|
| **Update** | The approved transaction type differs from the booked type | booked ID | – | booked units | booked price | booked amount |
| **Adjustment** | The approved amount differs from the booked amount | temporary `ADJ-nnnnnn` | booked ID | `0` | blank | approved − booked amount |

- Balance rule: **booked amount + adjustment amount = approved amount**, and units stay as booked (adjustment
  units are 0). The app checks this for every row before exporting; a row that does not balance is rejected.
- A type-only correction produces only an Update line; a price-only correction only an Adjustment line; a
  correction of both produces Update then Adjustment.
- An approved row whose values equal the booked values has nothing to import and is listed as rejected.
- `ADJ-nnnnnn` is a **temporary ID** (stable per proposal: `ADJ-` + proposal ID, six digits). The accounting
  system assigns the real transaction ID when it loads the line and links it through *Replaces Transaction ID*.
- The preview (`GET /api/imports/preview/…`) returns, per transaction, `lines` (the rendered lines) and
  `balance` (`booked_amount`, `adjustment_amount`, `corrected_amount`, `approved_amount`, `booked_units`,
  `units_after`, `balanced`), plus `total_lines`. The summary file reports the number of import lines.

Example: HIST-0004 booked Sell, 5 units, price 0, amount 0; approved price 20.00 → amount 100.00.

| Action | Transaction ID | Replaces Transaction ID | Transaction Type | Units | Unit Price | Amount |
|---|---|---|---|---|---|---|
| Adjustment | ADJ-000001 | HIST-0004 | Sell | 0 | | 100.00 |

Booked 0.00 + adjustment 100.00 = 100.00; units 5 + 0 = 5.

### 13.5 Import columns (default mapping)

| Column | Source | Notes |
|---|---|---|
| Action | `line_action` | `Update` or `Adjustment` (always included) |
| Transaction ID | `transaction_id` | Booked ID (Update) or temporary `ADJ-` ID (Adjustment) (always included) |
| Replaces Transaction ID | `replaces_transaction_id` | Booked ID on Adjustment lines (always included) |
| Transaction Type | `transaction_type` | Approved type |
| Units | `units` | Booked units (Update) or `0` (Adjustment) – booked units are **never changed** |
| Unit Price | `unit_price` | Booked price (Update) or blank (Adjustment) |
| Amount | `amount` | Booked amount (Update) or the difference (Adjustment) |
| Description | `description` | Original description, exactly |
| Currency | `currency` | |

Other sources available for mapping: `account_number`, `security_id`, `transaction_date`. The mapping is the
`import_mapping` setting (`columns: [{"column", "source"}]`) and is marked **DEMO**: the real downstream file
specification was not provided and must be confirmed before production. Mappings saved in the earlier layout
(`approved_unit_price`, `approved_amount`, `original_units`, `approved_transaction_type`) are read as `unit_price`,
`amount`, `units` and `transaction_type`, and the three always-included columns are added in front.

CSV safety: values starting with `=`, `+`, `@` or a tab are prefixed with `'` to prevent formula injection.

---

## 14. AI integration (Amazon Bedrock and Guardrails)

### 14.1 Principles

- **Advisory only.** The AI explains and suggests; it never sets type, price, amount or status. Model-supplied
  prices, amounts, unknown types, unknown rules and unknown transaction IDs are discarded.
- **Masking before sending.** Account numbers, names, household/person IDs, emails, SSNs and numbers of 8+
  digits are replaced with tokens (`ACCT_1`, `NUMBER_1`, …) and restored only in the displayed answer.
- **Guardrail on input and output** (`ApplyGuardrail`, source `INPUT` then `OUTPUT`). Any block or error →
  no model answer is used; the row falls back to the rule-based checklist and manual review.
- **Fails closed.** No guardrail configured → no model call (except the development switch below).
- Every request is logged in `ai_interaction_logs` (tokens, request ID, latency, guardrail outcome, error).

### 14.2 Modes

| `ORION_AI_MODE` | Behaviour |
|---|---|
| `local` (default) | No AWS call. The copilot shows a rule-based checklist, labelled as such, with no confidence |
| `bedrock` | Masked prompt → guardrail (input) → `Converse` (temperature 0, JSON only) → guardrail (output) → validated |

Development only: `BEDROCK_ALLOW_NO_GUARDRAIL=true` with `ORION_ENV=development` skips both guardrail checks
(logged as guardrail outcome `SKIPPED`). Ignored in any other environment.

### 14.3 AWS set-up

1. **Model access:** enable the model (e.g. Amazon Nova Pro) in the region.
2. **Guardrail** (same region), designed for reconciliation text:
   - Content filters: Hate, Insults, Sexual, Violence High; Misconduct Medium; **Prompt attacks Medium** (input).
   - Denied topics: none, or one narrow topic (e.g. "recommending buying/selling a security for investment
     gain"). Do **not** deny broad trading or financial topics — a denied topic `PersonalisedTradeInstructions`
     blocked legitimate reconciliation answers in testing.
   - Sensitive information: SSN, card, bank account, email, phone → **Mask** (not Block). Leave the Name filter
     off (it can mask security names).
   - Contextual grounding / Automated Reasoning: off.
   - Publish a version and use its number.
3. **IAM permissions** for the identity behind the key (see `orion-bedrock-policy.json`):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {"Effect": "Allow", "Action": "bedrock:CallWithBearerToken", "Resource": "*"},
    {"Effect": "Allow", "Action": "bedrock:ApplyGuardrail",
     "Resource": "arn:aws:bedrock:<region>:<account-id>:guardrail/<guardrail-id>"},
    {"Effect": "Allow", "Action": "bedrock:InvokeModel",
     "Resource": "arn:aws:bedrock:<region>::foundation-model/<model-id>"}
  ]
}
```

4. **Credentials** — one of:
   - Short-term Bedrock API key in `AWS_BEARER_TOKEN_BEDROCK`. It expires with the console session that created
     it (often 1 h for federated sessions, max 12 h) and works only in its region.
   - AWS CLI credentials on the server (`aws configure` with an access key, or `aws configure sso`, profile
     `default`). With `BEDROCK_AUTO_REFRESH_TOKEN=true` the app generates a fresh key per request.

### 14.4 AI endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/ai/status` | Mode, region, model, `guardrail_configured`, `guardrail_skipped`, recorded usage |
| GET | `/api/ai/health` | Verified connection state (cached 15 min) |
| POST | `/api/ai/test` (alias `/api/ai/test-connection`) | Force a real connectivity request |
| POST | `/api/ai/investigate/{change_id}` | Copilot investigation; body `{"question": "…"}` (≤ 500 chars, optional) |
| GET | `/api/ai/investigations/{change_id}` | Conversation history for a proposal |
| POST | `/api/ai/explain/{change_id}` | Structured recommendation for one proposal |
| POST | `/api/ai/query` | Question over one batch: `{"batch_id": n, "question": "…"}` |
| GET | `/api/ai/logs`, `/api/ai/performance` | Usage log and performance summary |
| POST | `/api/ai/cost-estimate` | Monthly cost estimate from volumes and token sizes |

Investigation reply (validated JSON): `possible_scenarios` (scenario from the allowed list, certainty
`likely`/`possible`), `next_steps` (3–5), `required_evidence`, `suggested_outcome`, `confidence`
(High/Medium/Low, based on completeness of evidence), `confidence_reason`, `answer`, `evidence_transaction_ids`.
Lines containing numbers or IDs not present in the evidence are removed.

Scenarios: Existing transaction correction · New transaction required · Stock split · Merger · Spin-off · Cash in
Lieu · Offset · Price correction · Transaction type correction · No change required · Manual investigation.

### 14.5 Connection states and error codes

Header state: **Connected** (only after a real successful request), **Unavailable**, **Guardrails unavailable**,
**Request failed**.

| Code | Meaning / fix |
|---|---|
| `MODE_LOCAL` | `ORION_AI_MODE=local` – set `bedrock` |
| `MODEL_NOT_CONFIGURED` | Set `BEDROCK_MODEL_ID` |
| `GUARDRAIL_NOT_CONFIGURED` | Set guardrail ID and version (or the development switch) |
| `GUARDRAIL_ERROR:…AccessDeniedException` | Missing `bedrock:ApplyGuardrail`, wrong ID/version/region — **or an invalid/expired key**, because the guardrail is the first AWS call |
| `GUARDRAIL_BLOCKED` | Guardrail blocked input or output — review denied topics and filters |
| `MODEL_UNAVAILABLE:…AccessDeniedException` | Missing `bedrock:InvokeModel`, model not enabled, or invalid key |
| `MODEL_TIMEOUT` | No reply within `BEDROCK_TIMEOUT_SECONDS` |
| `INVALID_JSON` | Model reply not in the required structure; discarded |
| "Bearer Token has expired" / "Authentication failed" | Generate a new key or configure CLI credentials; restart |

---

## 15. API reference

Base URL `http://127.0.0.1:8000/api`. JSON unless stated. All endpoints except login, `auth/demo` and `health`
require `Authorization: Bearer <token>`. Mutating endpoints require the `ANALYST` role.

**Errors:** `{"detail": "<message>"}` with `400` (validation/business rule), `401` (sign in), `403` (role or
file not released), `404` (not found), `409` (conflict: duplicate, locked, already decided), `422` (request body
schema — unknown fields are rejected).

| Area | Method | Path | Body / query |
|---|---|---|---|
| Auth | POST | `/auth/login` | `username`, `password` |
| | GET | `/auth/me` | |
| | GET | `/auth/demo` | (no auth) development sign-in help |
| System | GET | `/health` | (no auth) |
| | GET | `/dashboard` | |
| | GET | `/master` | households, persons, accounts, securities, price references |
| | GET | `/reference` | settings and reference tables |
| | GET | `/transactions` | `?account_id=&security_id=` stored history |
| Workspace | GET | `/clients` | households for selection |
| | GET | `/overview` | `?household_id=&person_id=&account_id=` |
| | GET | `/queue` | `?household_id=&person_id=&account_id=` |
| | GET | `/records`, `/records/{key}` | `?household_id=` |
| | GET | `/accepted` | `?household_id=&person_id=&account_id=` accepted corrections, accepted new transactions, summary |
| Uploads | GET | `/uploads/samples`, `/uploads/samples/{name}` | sample files |
| | POST | `/uploads/preview` | multipart `file`, `worksheet` |
| | POST | `/uploads` | multipart `file`, `mapping` (JSON), `household_id`, `person_id`, `account_id?`, `worksheet` |
| | GET | `/batches` | |
| | GET | `/files/template` | `?fmt=xlsx\|csv` |
| | GET | `/files/batches/{batch_id}/exceptions.csv`, `/checklist.csv` | |
| Reconciliation | POST | `/reconciliation/preflight` | `household_id`, `person_id`, `account_id`, `security_id`, `batch_id`, `source` |
| | POST | `/reconciliation/run` | same; `source` = `BOTH` (default) \| `UPLOADED` \| `HISTORY` |
| | GET | `/workbench` | `?batch_id=&household_id=&person_id=&account_id=&security_id=` |
| | GET | `/workbench/{change_id}` | detail with evidence and calculation |
| | POST | `/workbench/{change_id}/action` | `action`, `reason`, `proposed_transaction_type`, `proposed_unit_price` |
| | POST | `/workbench/bulk` | `ids`, `action` = `approve`, `reason` |
| | GET | `/price-consolidation` | |
| Corporate actions | GET | `/corporate-actions` | |
| | POST | `/corporate-actions/{id}/propose` | |
| | POST | `/corporate-actions/{id}/action` | `action` = `accept`\|`reject`, `comment` |
| | GET | `/new-transactions` | |
| | POST | `/new-transactions/{id}/action` | `action` = `accept`\|`reject`, `comment` |
| Offsets | GET | `/offsets` | |
| | POST | `/offsets` | `group_key`, `amount?`, `reason`, `evidence`, `transaction_ids` |
| | POST | `/offsets/{id}/action` | `action` = `approve`\|`reject`, `comment` |
| Checklist | GET | `/checklist/{batch_id}` | |
| | POST | `/checklist/items/{item_id}` | `comment`, `evidence?`, `complete` |
| Import | GET | `/imports/preview/{batch_id}`, `/imports/preview-history/{account_id}` | |
| | GET | `/imports` | |
| | POST | `/imports` | `batch_id` **or** `account_id` |
| | POST | `/imports/{id}/action` | `action` = `approve`\|`reject`\|`imported`\|`failed`, `comment` |
| | GET | `/imports/{id}/download/{kind}` | `import`, `import_csv`, `rejected`, `exceptions`, `checklist`, `summary`, `all` |
| Rules | GET | `/rules` | |
| | POST | `/rules/{id}/test` | |
| | GET | `/rules/history/{rule_code}` | |
| AI | see [§14.4](#144-ai-endpoints) | | |
| Audit | GET | `/audit/events` | `?limit=` (≤ 5000) |
| | GET | `/audit` | `?entity_type=&limit=` (≤ 2000) |

The OpenAPI schema at `/docs` (or `/openapi.json`) is always the authoritative list.
`docs/api_documentation/api.md` still lists some endpoints removed in this branch (users, settings, approvals,
rule create/revise).

---

## 16. Audit, checklist and traceability

- **Audit log** (`audit_logs`): every login, upload, run, proposal change, decision, AI request, import
  generation, decision and download — with actor, before/after values, reason and a per-event hash. Source records
  are protected from update and delete by database triggers.
- **Approval history** (`approval_history`): every decision on proposals, events, new transactions, offsets and
  imports.
- **Reproducibility:** each proposal stores rule and version, method, inputs, outputs and reference IDs; the source
  file is kept with its SHA-256.
- **Processing checklist** (per upload batch), automatic items refreshed from data and annotatable by the
  Analyst:

| Category | Items |
|---|---|
| INTAKE | Source file uploaded · Scope confirmed · Column mapping completed · Duplicate upload checked |
| PRECHECK | Protected identified · Zero price identified · Zero amount identified · Reversed skipped · Paydowns untouched · Liquidations untouched |
| RULES | Buy mappings applied · Sell mappings applied · Unknown mappings reviewed |
| FINANCIAL | Price references validated · Calculated amounts validated |
| REVIEW | Existing changes · Account history · New transactions · Corporate actions · Fractional shares · Offsets |
| APPROVAL | Analyst decisions completed |
| IMPORT | Custom import validated · Export generated · Downstream import status recorded |

---

## 17. Known gaps and decisions still open

**Needs a business decision**
- Real downstream custom-import file specification (current layout is DEMO).
- Rounding mode, amount sign convention, zero-tolerance amount check, consolidation method and comparable types.
- Mapping for fees, FC_CIL / cash in lieu, distributions and contributions (currently manual review).
- Fractional-share and spin-off price conventions.

**Not built in this branch**
- Approved new transactions and offsets are not included in the custom import.
- Corporate-action differences on booked rows are shown, not turned into approvable changes.
- No upload of history, corporate-action, price-reference or balance files (seed only); no master-data editing.
- No user management, password change, login rate limiting or per-user client entitlement.
- Single `ANALYST` role; no independent checker (four-eyes) approval.
- Custom Import, Offsets, Checklist, Price Consolidation and Files pages are not in the navigation.
- Lists are filtered and paged in the browser; large histories will be slow.
- PostgreSQL not exercised; frontend bundle not code-split.

**Security**
- No HTTPS termination; do not expose the app to a network as is.
- Keep `.env`, API keys and AWS access keys out of the repository.

---

## 18. Integration checklist

| # | Item | Done |
|---|---|---|
| 1 | `.env` created from `.env.example`; `ORION_SECRET_KEY` set | ☐ |
| 2 | Database migrated and seeded (`python -m seed.seed`) | ☐ |
| 3 | Backend on `:8000`, frontend on `:5173`, `/api/health` returns `ok` | ☐ |
| 4 | Login works; token sent as `Authorization: Bearer` | ☐ |
| 5 | Households, persons, accounts and securities present for the data to be uploaded | ☐ |
| 6 | Source file columns mapped to the required fields (§8.2); currency matches account | ☐ |
| 7 | Rule set reviewed against business mappings (§9.3) | ☐ |
| 8 | Price Table Price and Calculated Amount populated; consolidation types confirmed | ☐ |
| 9 | Downstream import column layout confirmed and `import_mapping` updated | ☐ |
| 10 | Import lifecycle agreed: generate → approve → download → record `imported`/`failed` | ☐ |
| 11 | AI: model enabled, guardrail created and versioned, IAM policy attached, credentials configured | ☐ |
| 12 | `GET /api/ai/health` shows **Connected** (or `local` mode chosen deliberately) | ☐ |
| 13 | `BEDROCK_ALLOW_NO_GUARDRAIL=false` and `ORION_ENV=production` outside development | ☐ |
| 14 | Open decisions in §17 signed off by the business | ☐ |
