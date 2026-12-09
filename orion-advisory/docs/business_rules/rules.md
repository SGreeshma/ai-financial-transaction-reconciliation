# Business rules

## Original UC2 business description

### UC2 Transaction Unit Bad Amount Copilot

**OPERATIONS**

Correct transaction type, unit price and amount exceptions accurately before custom import.

**PROBLEM**

The QID-28638 scrub requires analysts to interpret free-text notes, correct Sweep transactions, Mergers and Cash Lieu transaction types line by line, identify records that must remain untouched, and update price and amount fields for custom import without editing Units. Manual interpretation can cause inconsistent mappings, missed exclusions and incorrect transaction updates.

**AI SOLUTION**

A guided copilot classifies each note against the approved Buy and Sell mappings, Mergers, Fees and Cash In Lieu activities, identifies protected or exception records, validates price-table and calculated-amount values, and prepares transaction-update output for review. Analysts approve the recommendations before the custom import is submitted, with decisions recorded in the checklist.

**Business value**
- Faster, consistent interpretation of notes and transaction types.
- Lower risk of changing protected, zero-value or excluded records.
- Reduced manual effort when preparing transaction-update imports.

**AI patterns demonstrated**

Rule-based mapping, Data validation, Text classification, Guided import, Exception flagging.

## Mappings

| Rule | Side | Notes | Target type |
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

Notes are matched whole, ignoring case, repeated spaces and trailing punctuation. There is no fuzzy matching.

## Exclusions and order of evaluation

Protected → reversed → explicit exclusions (paydown, liquidation) → zero values → manual-review rules →
mappings → unknown. Every matched rule is kept as a reason, not only the deciding one.

A manual-review rule overrides a mapping, so an ambiguous note is never auto-mapped. Two equal-priority
mappings that disagree also go to manual review.

Protected, excluded, zero-value and reversed rows cannot be edited, approved or exported. Protection rules
cannot be deactivated.

## Deliberately unmapped (manual review)

Fees, FC_CIL / cash in lieu / fractional notes, distributions, contributions, adjustments with extra text, and
anything unknown.

## Interpretations made while building — please confirm

- "Paydown" and "liquidation" are detected in Notes **or** Transaction Type, as a whole word or phrase.
- "Reversed" is detected in Notes, Transaction Type or Transaction Status.
- A transaction ID repeated in a file, or still live from an earlier upload, is an exception.
- Source problems (missing or unknown identifiers, unreadable values, currency or scope mismatch, duplicates)
  cannot be overridden; the row is rejected and a corrected file uploaded.

## Rule lifecycle

Draft → submit → approve by a different user → the previous version is superseded. Every step is written to
`rule_version_history`. Rule or setting changes apply to uploads processed afterwards, not to existing batches.
