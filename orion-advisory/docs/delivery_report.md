# Delivery report

One consolidated report covering the ten phases; work was not paused between phases.

| Phase | Delivered | Verified by |
|---|---|---|
| 1 Foundation | FastAPI, React shell, Alembic schema and triggers, roles, login | test_workflow, migration check and downgrade |
| 2 Master data | Households, persons, accounts, securities, reference tables, seed | test_upload |
| 3 Rules | Mappings, exclusions, priority, versions, approval, test, UI | test_rules |
| 4 Upload | CSV/XLSX, worksheet and column mapping, preview, pre-checks, batches | test_upload |
| 5 Reconciliation | Workbench, detail panel, exceptions, review | test_workflow, browser walkthrough |
| 6 Financial engine | Correction, consolidation, validation | test_financial |
| 7 Corporate actions | Split, merger, spin-off, fraction / cash in lieu | test_corporate_offsets, test_financial |
| 8 Operations | Offsets, checklist, approval, custom import | test_corporate_offsets, test_workflow |
| 9 AI | Bedrock and Guardrails client, masking, structured output, logs, cost estimate | test_ai (stand-in client only) |
| 10 Validation | Backend tests, frontend build, headless Edge walkthrough, documentation | see below |

APIs: [api.md](api_documentation/api.md). Database: [database_columns.md](data_dictionary/database_columns.md).
Screens: the 13 sidebar items plus Price Consolidation. Seed: 2 households, 2 persons, 4 accounts, 4 securities,
64 history transactions, 4 corporate events, 5 outstanding items, 33 sample scrub rows.

## Known gaps

**Not verified**
- Amazon Bedrock and Guardrails have never been called; no credentials were used.
- PostgreSQL has not been run, including the PostgreSQL form of the protection triggers.
- The browser walkthrough did not exercise rule editing, settings or user creation in the UI.
- Rounding and import-mapping setting changes have no automated test.

**Not built**
- No create/edit screens for households, persons, accounts, securities, corporate events, holdings, price
  references or outstanding items; no upload of the history, event, price or balance sample files. These load
  from the seed only.
- Approved **new** transactions and offsets are not included in the custom import (no specification).
- Corporate-action differences on existing custodian rows are displayed, not turned into approvable changes.
- Transaction types, custodian policies and currency precision are view-only.
- Uploads that already have a generated import are not re-assessed, and the same file cannot be re-uploaded.
- The processing checklist is per upload batch. History has one summary item; history imports have an empty
  checklist file.
- AI batch questions cover uploaded rows only.
- No cross-account corporate-action rules: matching never crosses accounts unless the household price scope is set,
  and never crosses households.
- AI explains and answers; it does not fill in proposals.
- AI cost estimation uses one price set; it does not switch prices by model or region.
- Tables search, sort and page in the browser, which will not scale to large histories.
- No login rate limiting or password change.

**Needs a business decision** — see [methodology](financial_methodology/methodology.md) and
[rules](business_rules/rules.md), plus the real downstream import specification and production file layout.

## Acceptance criteria

All 34 are addressed locally, with these qualifications: 27 (Guardrails configurable) is untested against AWS;
31 (audit history) covers changes and decisions, not read access; 33 (navigation) was checked by opening every
sidebar item.

## Addendum: existing account history

Uploaded and stored transactions are reconciled together; see
[methodology](financial_methodology/methodology.md#existing-account-history-interpretation--please-confirm).
Migration `0003` upgrades earlier databases. Verified by `tests/test_account_history.py` and a headless Edge run
(select account, correct a history record, approve, generate its import). Two behaviours changed: price references
now default to the same account (previously same custodian, which could cross households), and the detail panel
shows only the account's own history.

## Addendum: workspace redesign (supersedes earlier screen names and AI statements)

**Screens.** Login, client selection, Overview, Review Queue (with proposal detail and AI Copilot), Approval Queue
(checker), Transactions, Uploads, Existing Transaction Changes, New Transaction Proposals, Corporate Actions, Price
Consolidation, Offset Management, Processing Checklist, Custom Import, Rules & Reference, Security Reference,
Calculation Methodologies, Audit Trail, AI Observability, Users & Roles, Files & Exports, Application Settings.
The Workbench, Dashboard, Households and AI Copilot pages were replaced.

**APIs added** (see [api.md](api_documentation/api.md)): `auth/demo`, `clients`, `overview`,
`reconciliation/preflight`, `queue`, `records`, `ai/health`, `ai/test`, `ai/investigate`, `ai/investigations`,
`ai/performance`, `approvals`, `audit/events`, `files/*`. `reconciliation/run` now takes `batch_id` and `source`.
New workflow action: `comment`.

**Database** (migration `0004`, upgrades in place): `households.region`, `audit_logs.event_hash`,
`reconciliation_runs`, `ai_conversations`, `approval_batches`.

**Verification.** 114 backend tests; frontend type check and build; a headless Edge walkthrough from login through
upload, run, AI request, analyst acceptance, bulk approval, import and download, plus a read-only auditor.
Upgrade from `0002` was checked on a copy of an existing database.

**Live AWS result** (Amazon Nova Pro, us-east-1, guardrail version 1, synthetic data): connection, structured
investigation and guardrail input blocking succeeded. Some legitimate replies were blocked by the denied topic
`PersonalisedTradeInstructions`. Later in the same session AWS rejected the API key ("Authentication failed"), so
the final walkthrough exercised the unavailable path in the AI panel, not a successful answer on screen.

**Known limitations**
- The reference screenshots were not available; the layout follows the written description.
- Bulk approval covers changes to existing transactions only. New legs, events, offsets and imports are approved
  individually. Approved new transactions and offsets are still not in the custom import (no specification).
- Corporate-action differences on booked rows are shown, not turned into approvable changes.
- Event hashes cover each event separately (not chained); events recorded before `0004` have none.
- Lists filter and page in the browser; the Transactions and Review Queue endpoints return all rows.
- Approval Queue, Audit Trail and AI Observability are not limited to the selected client, and any signed-in user
  can read every household (no per-user client entitlement).
- AI replies containing values or IDs absent from the evidence are trimmed; this check is textual, not a proof of
  accuracy. No accuracy figure is reported: there is no labelled evaluation set.
- No login rate limiting. PostgreSQL has not been run. The frontend bundle is not code-split.
