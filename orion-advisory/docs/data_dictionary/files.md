# Data files

Database tables and columns: [database_columns.md](database_columns.md).

## QID-28638 scrub (template layout; the production layout is unknown, so columns are mapped at upload)

| Column | Type | Required | Meaning / relationship |
|---|---|---|---|
| Transaction ID | text | yes | Source identifier, never changed |
| Household ID / Name | text | no | `households` |
| Person ID | text | no | `persons` |
| Account Number | text | yes | `accounts.account_number` |
| Account Name | text | no | |
| Security ID | text | yes | `securities.security_id` |
| Security Symbol / Description | text | no | |
| Transaction Date | date YYYY-MM-DD | yes | |
| Effective Date | date | no | Defaults to Transaction Date |
| Transaction Type | text | yes | Original type |
| Transaction Side | Buy or Sell | yes | Used by mappings |
| Description, Notes | text | yes (column) | Preserved exactly; Notes drive rules |
| Units, Unit Price, Amount | decimal | yes | Original values |
| Currency | ISO code | yes | Must equal the account currency |
| Custodian | text | no | |
| Price Table Price | decimal | yes | Proposed price source |
| Calculated Amount Price Table | decimal | yes | Validated against units × price |
| Transaction Status | text | no | "Reversed" is skipped |

## Other files in `data/`

| File | Purpose |
|---|---|
| master/households, persons, accounts, securities | Master data loaded by the seed |
| master/reconciliation_rules | Rule set loaded by the seed |
| master/transaction_types, custodian_reference, currency_precision, price_methodologies | Reference tables |
| sample_uploads/backend_transaction_history, corporate_actions_sample, price_reference_sample, outstanding_balances_sample | Readable copies of seeded data. **There is no upload screen for these.** |
| import_templates/custom_import_template | Demonstration downstream layout; the real specification was not provided |
| expected_outputs/* | Hand-authored expected results used by the tests |

## Source authority

The mapping and exclusion rules come from the project brief. Everything else is invented demonstration data.
