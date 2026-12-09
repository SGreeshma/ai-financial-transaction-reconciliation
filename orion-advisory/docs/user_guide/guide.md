# User guide

## Roles
| Role | Can do |
|---|---|
| Analyst | Upload, accept, edit, reject, propose legs and offsets, generate imports, record downstream result |
| Checker | Approve or reject proposals, new rows, events, offsets, imports and rules |
| Administrator | Rules, pricing method, rounding, import mapping, AI prices, users |
| Auditor | Read only |

## Both sources
Pick a household, person, account or security. *Source* shows *Upload* or *Account history*. Tabs filter by
source and by status. **No Action** records need no correction and serve as evidence (you may still edit one,
with a reason). **Linked to upload** records are handled on their uploaded row.

## Workbench statuses
Needs Review (including manual review) → Pending Approval → Approved. *In Progress* holds edited rows and
those waiting for evidence or investigation. *Exceptions* holds data problems and rows left untouched.

## Common tasks
- **Wrong price:** open the row, *Edit proposed values*, give a reason, then *Accept*.
- **Unmapped note:** edit to choose the type, state the evidence, accept.
- **Bad source data** (missing security, currency mismatch, duplicate): reject, correct the file, upload again.
- **Change your mind before approval:** *Withdraw*.
- **Import:** download is released only after checker approval; then record imported or failed.

## Custom import procedure (as supplied)
1. Enter transaction ID. 2. Enter Price Table Price in Unit Price column. 3. Enter Calculated Amount Price Table
in Amount column. 4. Save. 5. Click New Import in the Custom Import tab.

Price Consolidation is opened from the Workbench or Rules & Reference.
