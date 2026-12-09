# Financial methodology

All arithmetic uses Python `Decimal`; the engine rejects floats. SQLite stores decimals as text and PostgreSQL
as `NUMERIC(30,10)`. Prices and units keep 6 decimals; money uses the currency precision table.

## Pending business decisions

These are configurable demonstration choices, **not** approved policy.

| Topic | Current behaviour |
|---|---|
| Rounding | ROUND_HALF_UP (configurable) |
| Sign of corrected amount | \|units\| × price, signed like the original amount (like units if the original is zero or blank) |
| Calculated Amount check | Magnitude must equal \|units\| × Price Table Price exactly; no tolerance |
| Consolidation method | Arithmetic average (configurable) |
| Comparable types | Sell, Sell Exchange; same account (household-wide is an explicit setting) |
| Types that trigger consolidation | Sell Exchange |
| Fractional shares | Whole units delivered, remainder paid as cash, per custodian table |
| Spin-off child price | Child value / total (unrounded) child entitlement |
| Price of a stock-split leg | Post-split price |

## Existing correction

Proposed amount = existing units × approved price (rounded, signed). Price difference = proposed − original;
amount difference = proposed − original. Units are never an output: the proposal table has no units column.

## Price consolidation

Eligible: same security, effective date and currency; configured account/custodian scope and types; same
corporate-action context; recorded amount consistent with units x price; not the target itself; not duplicate or reversed; positive price; non-zero units.
Rejected candidates are shown with the reason. Methods: arithmetic average, Σ(units×price)/Σunits (absolute
units), median, or a single approved `price_references` entry. No eligible evidence means no price.

If the consolidated price differs from the Price Table Price, the row is an exception.

## Corporate actions

- **Split a:b** — units × a/b; price × b/a; only the additional units are proposed.
- **Merger** — outgoing units, incoming = units × ratio (whole delivered, fraction as cash), cash = units × cash
  per old share. Legs are computed independently.
- **Spin-off** — child units = parent units × ratio; child value = parent value × allocation; parent after =
  parent before − child value, so nothing is double counted.
- **Cash in lieu** — fraction × approved fractional price. No price means no proposal.

Expected legs are compared with custodian transactions tagged to the same event and account, summed per
security and type. A new row is proposed only when **no** matching booking exists; a partial booking is a
difference to investigate. Cash booked without the event tag is not detected.

## Offsets

Outstanding = sum of signed items grouped by account, security, currency, event and date. Offset = −remaining;
partial offsets must have the opposite sign and not exceed it. Evidence, reason and supporting IDs from the
group are mandatory; only one offset may be pending per group.

## Reproducibility

Each proposal stores the rule and version, method, inputs, outputs and reference IDs. The source file is kept
byte for byte with its SHA-256, and each row is stored as text. For XLSX, a numeric cell is stored by value
(`15.00` is read as `15`); the display format remains only in the retained file.

## Existing account history (interpretation — please confirm)

The same rules, price service and calculation are used as for uploads. History has no Price Table Price, so:

| Stored record | Result |
|---|---|
| Protected, reversed or excluded by a rule | Left untouched |
| No trigger below | No action; available as reference evidence |
| Approved mapping changes the type only | Type proposed; recorded price and amount retained |
| Sell Exchange type | Consolidated price from eligible references |
| Amount differs from units x price, or blank / zero value | Price from an approved price reference; without one, no price is proposed |
| Booking differs from its corporate action | Exception; cannot be overridden from the workbench |
| Manual-review rule matches, or duplicate ID | Manual review / exception |

An unrecognised note on an otherwise consistent history record does **not** make it eligible. Cash legs and
event bookings are checked against the corporate action, not as units x price.

**Linking:** an uploaded row with the same account and transaction ID as a history record is the same
transaction. Only the upload row is correctable; if units, price, amount or security disagree it is blocked.
Reject it and run reconciliation again to work on the stored record instead.

**Re-running** refreshes only proposals nobody has acted on, and audits each change. Uploads with a generated
import are not re-assessed.
