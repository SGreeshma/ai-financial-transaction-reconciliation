# Data

**Everything here is SYNTHETIC.** It is not Orion Advisory data and must not be treated as real.

`master/`, `sample_uploads/`, `expected_outputs/` and `import_templates/` are written by
`python -m seed.seed --files-only` (from `backend/`); edit `backend/seed/data.py`, not the files.
`runtime/` holds the local database, uploads and exports, and is not committed.

Columns, types and relationships: [../docs/data_dictionary/files.md](../docs/data_dictionary/files.md).
Pending business decisions: [../docs/financial_methodology/methodology.md](../docs/financial_methodology/methodology.md).
