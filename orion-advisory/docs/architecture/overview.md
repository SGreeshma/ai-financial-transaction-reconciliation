# Architecture

```
React + MUI (frontend/)  --/api-->  FastAPI routers (app/api)
                                      |
        uploads  reconciliation  corporate_actions  offsets  imports  ai  --> Amazon Bedrock + Guardrails (optional)
                                      |
              financial_engine and rules_engine (pure: no database, web or AI)
                                      |
                         SQLAlchemy models --> SQLite (Alembic; PostgreSQL-compatible design)
```

## Three data layers

| Layer | Where | Protection |
|---|---|---|
| Original | `uploaded_transaction_rows`, `transactions`, retained source file | Database triggers block update of source columns and delete |
| Proposed | `proposed_transaction_changes` (one per uploaded row or history record), `proposed_new_transactions`, `offset_records` | Never written back to source |
| Approved | `approved_*` columns, set only by a checker | Only these feed the import |

Units protection: the request schema rejects unknown fields, the proposal table has no units column, the engine
takes units only as input, and import validation recomputes amount from the original units.

## Security

scrypt password hashes; signed 8-hour bearer tokens; role checks in the API and services; maker-checker.
The AI layer masks identifiers, applies guardrails to input and output, discards model-supplied prices and
amounts, unknown types, rules and transaction IDs, and writes only advisory text and a usage log.
Not provided: login rate limiting, password change, HTTPS termination. Do not expose this to a network as is.

Added beyond the entities in the brief: `corporate_action_positions` (holdings evidence) and
`outstanding_items` (balances to offset).
