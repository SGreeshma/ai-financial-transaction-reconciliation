"""SYNTHETIC demonstration data only. Nothing here is Orion Advisory data or approved policy.

Expected outputs are typed by hand (not produced by the engine) so tests can verify the engine against them.
"""
BUY_TARGETS = [
    ("BUY_ADJUSTMENTS", "Adjustments", "Buy - Merge In Exchange"),
    ("BUY_STOCK_DIVIDEND", "Stock dividend", "Buy - Stock Split"),
    ("BUY_REINVESTED_DIVIDEND", "Reinvested to dividend", "Buy - Dividend Reinvested"),
    ("BUY_EXPIRED", "Expired", "Buy - Expired"),
    ("BUY_MERGER", "Merger", "Buy - Merge In Exchange"),
]
SELL_TARGETS = [
    ("SELL_MERGER", "merger", "Sell - merge out exchange"),
    ("SELL_ADJUSTMENT", "Adjustment", "Sell - merge out exchange"),
    ("SELL_EXPIRED", "Expired", "Sell - Expired"),
    ("SELL_TRANSFER_SECURITIES", "Transfer securities", "Sell - merge out exchange"),
]
RULE_COLUMNS = ["rule_code", "rule_name", "rule_category", "transaction_side", "notes_pattern", "match_type",
                "match_field", "target_transaction_type", "priority", "manual_review_required", "description"]
ANY = "notes,transaction_type"


def rules():
    result = []
    for side, mappings in (("Buy", BUY_TARGETS), ("Sell", SELL_TARGETS)):
        for code, note, target in mappings:
            result.append((code, f"{side} note '{note}'", "MAPPING", side, note, "NORMALIZED", "notes", target,
                           50, "false", "Original business mapping"))
    result += [
        ("PROTECT_LIVE_DOWNLOADING", "Merging to live downloading: leave untouched", "PROTECTED", "",
         "merging to live downloading", "PHRASE", "notes", "", 10, "false", "Original exclusion rule"),
        ("REVERSED_TRANSACTION", "Reversed: skip", "REVERSED", "", "reversed", "PHRASE",
         "notes,transaction_type,transaction_status", "", 20, "false", "Original exclusion rule"),
        ("IGNORE_PAYDOWN", "Paydown: leave in scrub", "EXCLUSION", "", "paydown", "PHRASE", ANY, "", 30,
         "false", "Original exclusion rule"),
        ("LEAVE_LIQUIDATION", "Liquidation: leave in scrub", "EXCLUSION", "", "liquidation", "PHRASE", ANY, "",
         31, "false", "Original exclusion rule"),
        ("ZERO_PRICE_TABLE_PRICE", "Price Table Price is zero: leave in scrub", "ZERO_VALUE", "", "",
         "FIELD_ZERO", "price_table_price", "", 40, "false", "Original exclusion rule"),
        ("ZERO_CALCULATED_AMOUNT", "Calculated Amount Price Table is zero: leave in scrub", "ZERO_VALUE", "", "",
         "FIELD_ZERO", "calculated_amount_price_table", "", 41, "false", "Original exclusion rule"),
        ("MANUAL_FEES", "Fees: mapping not confirmed", "MANUAL_REVIEW", "", r"\bfees?\b", "REGEX", ANY, "", 60,
         "true", "Unconfirmed: awaiting business decision"),
        ("MANUAL_FC_CIL", "FC_CIL / cash in lieu: mapping not confirmed", "MANUAL_REVIEW", "",
         "fc_cil|cash[ -]in[ -]lieu|fractional", "REGEX", ANY, "", 60, "true",
         "Unconfirmed: awaiting business decision"),
        ("MANUAL_UNKNOWN_DISTRIBUTION", "Distribution: mapping not confirmed", "MANUAL_REVIEW", "",
         "distribution", "PHRASE", "notes", "", 60, "true", "Unconfirmed"),
        ("MANUAL_UNKNOWN_CONTRIBUTION", "Contribution: mapping not confirmed", "MANUAL_REVIEW", "",
         "contribution", "PHRASE", "notes", "", 60, "true", "Unconfirmed"),
        ("MANUAL_AMBIGUOUS_ADJUSTMENT", "Adjustment with extra text: ambiguous", "MANUAL_REVIEW", "",
         r"adjustments?\W+\w|\w\W+adjustments?", "REGEX", "notes", "", 61, "true", "Unconfirmed"),
        ("UNKNOWN_MAPPING", "No approved mapping: manual review", "MANUAL_REVIEW", "", "", "NORMALIZED",
         "notes", "", 999, "true", "Applied by the engine when nothing else matches"),
    ]
    return [dict(zip(RULE_COLUMNS, r)) for r in result]


def table(columns, *rows):
    return [dict(zip(columns.split("|"), r)) for r in rows]


HOUSEHOLDS = table("household_id|household_name|status|region",
                   ("H300101", "Household Sample 01", "ACTIVE", "DEMO North"),
                   ("H300102", "Household Sample 02", "ACTIVE", "DEMO South"))
PERSONS = table("person_id|household_id|first_name|last_name|display_name|status",
                ("P300101", "H300101", "Sample", "Person 01", "Sample Person 01", "ACTIVE"),
                ("P300102", "H300102", "Sample", "Person 02", "Sample Person 02", "ACTIVE"))
ACCOUNTS = table(
    "account_number|household_id|person_id|account_name|account_type|custodian|account_status|open_date|currency",
    ("DEMO-ACC-0001", "H300101", "P300101", "Sample Taxable 01", "Taxable", "DEMO Custodian North", "OPEN",
     "2020-01-15", "USD"),
    ("DEMO-ACC-0002", "H300101", "P300101", "Sample IRA 01", "IRA", "DEMO Custodian North", "OPEN",
     "2021-03-01", "USD"),
    ("DEMO-ACC-0003", "H300102", "P300102", "Sample Taxable 02", "Taxable", "DEMO Custodian South", "OPEN",
     "2019-07-20", "USD"),
    ("DEMO-ACC-0004", "H300102", "P300102", "Sample Trust 02", "Trust", "DEMO Custodian South", "OPEN",
     "2022-11-05", "INR"))
SECURITIES = table(
    "security_id|symbol|security_name|asset_type|exchange|currency|CUSIP|ISIN|SEDOL",
    *[(f"SEC-DEMO-{s}", s, n, "Equity", "DEMO", "USD", f"DEMO{s}01", f"DEMOISIN{s}1", f"DEMO{s}")
      for s, n in (("ABC", "ABC Corporation"), ("XYZ", "XYZ Holdings"), ("DEF", "DEF Industries"),
                   ("GHI", "GHI Financial"))])

TYPES = [("Buy", "Buy"), ("Sell", "Sell"), ("Sell Exchange", "Sell"), ("Buy - Merge In Exchange", "Buy"),
         ("Buy - Stock Split", "Buy"), ("Buy - Dividend Reinvested", "Buy"), ("Buy - Expired", "Buy"),
         ("Sell - merge out exchange", "Sell"), ("Sell - Expired", "Sell"), ("Buy Merge In Exchange", "Buy"),
         ("Sell Merge Out Exchange", "Sell"), ("Buy Stock Split", "Buy"), ("Dividend Reinvested", "Buy"),
         ("Expired", ""), ("Paydown", "Sell"), ("Liquidation", "Sell"), ("Transfer Securities", ""),
         ("Fees", ""), ("Cash in Lieu", "Sell"), ("Stock Split", "Buy"), ("Merger", ""), ("Merger Cash", "Sell"),
         ("Spin-off", "Buy")]
TRANSACTION_TYPES = table("transaction_type|side", *TYPES)
CUSTODIANS = table("custodian|delivered_unit_places|fractional_policy|policy_status",
                   ("DEMO Custodian North", "0", "CASH_IN_LIEU", "DEMO - pending confirmation"),
                   ("DEMO Custodian South", "0", "CASH_IN_LIEU", "DEMO - pending confirmation"))
PRECISION = table("currency|decimal_places", ("USD", "2"), ("INR", "2"), ("EUR", "2"), ("GBP", "2"), ("JPY", "0"))
METHODOLOGIES = table("code|description|status",
                      ("ARITHMETIC_AVERAGE", "Sum of eligible prices / count", "DEMO default - pending approval"),
                      ("WEIGHTED_AVERAGE", "Sum(units x price) / sum(units)", "Available"),
                      ("MEDIAN", "Median eligible price", "Available"),
                      ("APPROVED_REFERENCE_SOURCE", "Approved price_references entry", "Available"))

MASTER_FILES = {
    "households.csv": HOUSEHOLDS, "persons.csv": PERSONS, "accounts.csv": ACCOUNTS, "securities.csv": SECURITIES,
    "reconciliation_rules.csv": rules(), "transaction_types.csv": TRANSACTION_TYPES,
    "custodian_reference.csv": CUSTODIANS, "currency_precision.csv": PRECISION,
    "price_methodologies.csv": METHODOLOGIES,
}

# ---- backend history ------------------------------------------------------
HISTORY_COLUMNS = ("transaction_id|account_number|security_symbol|effective_date|transaction_type|"
                   "transaction_side|notes|units|unit_price|amount|currency|transaction_status|event_id")
_A1, _A2, _A3, _A4 = (f"DEMO-ACC-000{i}" for i in range(1, 5))


def _history():
    day, rows = "2026-02-16", []

    def add(acct, sym, date, kind, side, units, price, amount, notes="", status="Posted", event="", ccy="USD",
            txn=None):
        rows.append((txn or f"HIST-{len(rows) + 1:04d}", acct, sym, date, kind, side, notes, units, price, amount,
                     ccy, status, event))

    add(_A1, "ABC", day, "Sell", "Sell", "10", "20.00", "200.00")                       # 0001 comparable
    add(_A1, "ABC", day, "Sell", "Sell", "20", "20.00", "400.00")                       # 0002 comparable
    add(_A1, "ABC", day, "Sell", "Sell", "30", "20.00", "600.00")                       # 0003 comparable
    add(_A1, "ABC", day, "Sell", "Sell", "5", "0", "0", "zero price")                   # 0004
    add(_A3, "ABC", day, "Sell", "Sell", "12", "30.00", "360.00", "other custodian")    # 0005
    add(_A1, "ABC", day, "Sell", "Sell", "10", "20.00", "200.00", "duplicate", "Duplicate", txn="HIST-0001")
    add(_A1, "ABC", day, "Buy", "Buy", "8", "99.00", "792.00")                          # buy: not comparable
    add(_A1, "ABC", day, "Dividend Reinvested", "Buy", "1", "20.00", "0", "zero amount")
    add(_A1, "ABC", day, "Sell", "Sell", "3", "", "", "missing reference price")
    add(_A4, "ABC", day, "Sell", "Sell", "7", "1650.00", "11550.00", ccy="INR")
    # corporate-action custodian actuals
    add(_A1, "XYZ", "2026-03-16", "Sell - merge out exchange", "Sell", "-10", "30.00", "-300.00", "merger",
        event="CA-DEMO-MERGER")
    add(_A1, "DEF", "2026-03-16", "Buy - Merge In Exchange", "Buy", "2", "40.00", "80.00", "Merger",
        event="CA-DEMO-MERGER")
    add(_A2, "XYZ", "2026-03-16", "Sell - merge out exchange", "Sell", "-100", "30.00", "-3000.00", "merger",
        event="CA-DEMO-MERGER")
    add(_A2, "DEF", "2026-03-16", "Buy - Merge In Exchange", "Buy", "24", "40.00", "960.00", "Merger",
        event="CA-DEMO-MERGER")
    add(_A2, "XYZ", "2026-03-20", "Merger Cash", "Sell", "0", "2.00", "200.00", event="CA-DEMO-MERGER")
    add(_A3, "XYZ", "2026-04-20", "Buy - Merge In Exchange", "Buy", "2", "12.00", "24.00", "Merger",
        event="CA-DEMO-FRAC")
    add(_A3, "XYZ", "2026-04-20", "Cash in Lieu", "Sell", "0.5", "100.00", "50.00", "FC_CIL",
        event="CA-DEMO-FRAC")
    # general coverage
    kinds = [("Buy", "Buy"), ("Sell", "Sell"), ("Buy Merge In Exchange", "Buy"),
             ("Sell Merge Out Exchange", "Sell"), ("Buy Stock Split", "Buy"), ("Dividend Reinvested", "Buy"),
             ("Expired", "Sell"), ("Paydown", "Sell"), ("Liquidation", "Sell"), ("Transfer Securities", "Sell"),
             ("Fees", "Sell"), ("Cash in Lieu", "Sell"), ("Stock Split", "Buy"), ("Merger", "Buy"),
             ("Spin-off", "Buy")]
    accounts, symbols = (_A1, _A2, _A3), ("ABC", "XYZ", "DEF", "GHI")
    for i in range(40):
        kind, side = kinds[i % len(kinds)]
        units, price = 5 + i, 10 + i % 7
        sign = -1 if i % 9 == 4 else 1
        add(accounts[i % 3], symbols[i % 4], f"2026-01-{5 + i % 20:02d}", kind, side, str(sign * units),
            f"{price}.00", f"{sign * units * price}.00")
    # records on account history that themselves need (or must not get) reconciliation
    add(_A2, "ABC", day, "Sell", "Sell", "4", "20.00", "80.00", "other account", txn="HIST-X002")
    add(_A1, "XYZ", "2026-02-12", "Sell", "Sell", "10", "8.00", "80.00", "Adjustment", txn="HIST-E01")
    add(_A1, "DEF", "2026-02-12", "Buy", "Buy", "10", "12.00", "100.00", txn="HIST-E02")
    add(_A2, "GHI", "2026-02-12", "Buy", "Buy", "10", "7.00", "50.00", txn="HIST-E03")
    add(_A1, "XYZ", "2026-02-12", "Buy", "Buy", "10", "5.00", "50.00", "merging to live downloading",
        txn="HIST-E04")
    add(_A2, "XYZ", "2026-02-13", "Sell", "Sell", "4", "9.00", "36.00", txn="HIST-E05")
    add(_A2, "XYZ", "2026-02-13", "Sell Exchange", "Sell", "5", "3.00", "15.00", "Transfer securities",
        txn="HIST-E06")
    return table(HISTORY_COLUMNS, *rows)


HISTORY = _history()

CORPORATE_ACTIONS = table(
    "event_id|event_type|source_symbol|target_symbol|effective_date|record_date|payment_date|exchange_ratio|"
    "distribution_ratio|cash_per_old_share|allocation_percentage|fractional_price|source_document|source_reference",
    ("CA-DEMO-SPLIT", "STOCK_SPLIT", "ABC", "", "2026-03-02", "2026-02-27", "2026-03-02", "2", "", "", "", "",
     "SYNTHETIC split notice", "DEMO-REF-1"),
    ("CA-DEMO-MERGER", "MERGER", "XYZ", "DEF", "2026-03-16", "2026-03-13", "2026-03-20", "0.25", "", "2.00", "",
     "100.00", "SYNTHETIC merger notice", "DEMO-REF-2"),
    ("CA-DEMO-SPIN", "SPIN_OFF", "DEF", "GHI", "2026-04-06", "2026-04-02", "2026-04-08", "", "0.2", "", "0.15", "",
     "SYNTHETIC spin-off notice", "DEMO-REF-3"),
    ("CA-DEMO-FRAC", "FRACTIONAL", "ABC", "XYZ", "2026-04-20", "2026-04-17", "2026-04-22", "0.25", "", "", "",
     "100.00", "SYNTHETIC entitlement notice", "DEMO-REF-4"))
POSITIONS = table("event_id|account_number|units_held|price_before|evidence",
                  ("CA-DEMO-SPLIT", _A1, "100", "100.00", "SYNTHETIC holdings statement 2026-02-27"),
                  ("CA-DEMO-MERGER", _A1, "10", "30.00", "SYNTHETIC holdings statement 2026-03-13"),
                  ("CA-DEMO-MERGER", _A2, "100", "30.00", "SYNTHETIC holdings statement 2026-03-13"),
                  ("CA-DEMO-SPIN", _A1, "100", "50.00", "SYNTHETIC holdings statement 2026-04-02"),
                  ("CA-DEMO-FRAC", _A3, "10", "20.00", "SYNTHETIC holdings statement 2026-04-17"))
PRICE_REFERENCES = table(
    "security_symbol|effective_date|reference_price|currency|reference_source|approval_status",
    ("ABC", "2026-02-16", "20.00", "USD", "SYNTHETIC price file", "APPROVED"),
    ("DEF", "2026-03-16", "40.00", "USD", "SYNTHETIC price file", "APPROVED"),
    ("XYZ", "2026-04-20", "12.00", "USD", "SYNTHETIC price file", "APPROVED"),
    ("DEF", "2026-02-12", "12.00", "USD", "SYNTHETIC price file", "APPROVED"))
OUTSTANDING = table(
    "account_number|security_symbol|event_id|effective_date|signed_amount|currency|source_transaction_id|source",
    (_A1, "XYZ", "CA-DEMO-MERGER", "2026-03-16", "500.00", "USD", "OUT-0001", "SYNTHETIC suspense ledger"),
    (_A1, "XYZ", "CA-DEMO-MERGER", "2026-03-16", "-380.00", "USD", "OUT-0002", "SYNTHETIC suspense ledger"),
    (_A2, "DEF", "", "2026-03-20", "-75.50", "USD", "OUT-0003", "SYNTHETIC suspense ledger"),
    (_A3, "ABC", "", "2026-02-27", "200.00", "USD", "OUT-0004", "SYNTHETIC suspense ledger"),
    (_A3, "ABC", "", "2026-02-27", "-200.00", "USD", "OUT-0005", "SYNTHETIC suspense ledger"))

# ---- QID-28638 sample scrub ----------------------------------------------
# id, account, symbol, date, type, side, notes, units, price, amount, currency, table price, table amount, status
_D = "2026-02-10"
SCRUB = [
    ("QID-0001", 1, "ABC", _D, "Buy", "Buy", "Adjustments", "100", "15.00", "1500.00", "USD", "20.00", "2000.00"),
    ("QID-0002", 1, "ABC", _D, "Buy", "Buy", "Stock dividend", "10", "5.00", "50.00", "USD", "12.50", "125.00"),
    ("QID-0003", 1, "XYZ", _D, "Buy", "Buy", "Reinvested to dividend", "4.5", "10.00", "45.00", "USD", "11.20",
     "50.40"),
    ("QID-0004", 1, "XYZ", _D, "Buy", "Buy", "Expired", "20", "1.00", "20.00", "USD", "2.00", "40.00"),
    ("QID-0005", 1, "DEF", _D, "Buy", "Buy", "Merger", "25", "8.00", "200.00", "USD", "9.60", "240.00"),
    ("QID-0006", 1, "DEF", _D, "Sell", "Sell", "merger", "30", "7.00", "210.00", "USD", "8.00", "240.00"),
    ("QID-0007", 2, "GHI", _D, "Sell", "Sell", "Adjustment", "40", "5.00", "200.00", "USD", "6.25", "250.00"),
    ("QID-0008", 2, "GHI", _D, "Sell", "Sell", "Expired", "15", "3.00", "45.00", "USD", "3.40", "51.00"),
    ("QID-0009", 2, "ABC", _D, "Sell", "Sell", "Transfer securities", "60", "2.00", "120.00", "USD", "2.50",
     "150.00"),
    ("QID-0010", 1, "ABC", _D, "Buy", "Buy", "Account merging to live downloading", "10", "9.00", "90.00", "USD",
     "10.00", "100.00"),
    ("QID-0011", 1, "XYZ", _D, "Sell", "Sell", "Paydown", "10", "9.00", "90.00", "USD", "10.00", "100.00"),
    ("QID-0012", 1, "XYZ", _D, "Sell", "Sell", "liquidation", "10", "9.00", "90.00", "USD", "10.00", "100.00"),
    ("QID-0013", 1, "DEF", _D, "Buy", "Buy", "Adjustments", "10", "9.00", "90.00", "USD", "0", "100.00"),
    ("QID-0014", 1, "DEF", _D, "Buy", "Buy", "Merger", "10", "9.00", "90.00", "USD", "5.00", "0"),
    ("QID-0015", 1, "GHI", _D, "Buy", "Buy", "Merger", "10", "9.00", "90.00", "USD", "10.00", "100.00", "Reversed"),
    ("QID-0016", 1, "GHI", _D, "Sell", "Sell", "FC_CIL", "0.5", "90.00", "45.00", "USD", "100.00", "50.00"),
    ("QID-0017", 1, "ABC", _D, "Fees", "Sell", "Fee", "1", "20.00", "20.00", "USD", "25.00", "25.00"),
    ("QID-0018", 1, "ABC", _D, "Buy", "Buy", "Unknown distribution", "2", "9.00", "18.00", "USD", "10.00",
     "20.00"),
    ("QID-0019", 1, "ABC", _D, "Buy", "Buy", "Unknown contribution", "3", "9.00", "27.00", "USD", "10.00",
     "30.00"),
    ("QID-0020", 1, "ABC", "2026-02-16", "Sell Exchange", "Sell", "Transfer securities", "50", "15.00", "750.00",
     "USD", "20.00", "1000.00"),
    ("QID-0021", 2, "XYZ", _D, "Sell", "Sell", "Adjustment", "100", "15.00", "1500.00", "USD", "20.00", "2000.00"),
    ("QID-0022", 2, "XYZ", _D, "Buy", "Buy", "Merger", "80", "12.50", "100.00", "USD", "12.50", "1000.00"),
    ("QID-0001", 1, "ABC", _D, "Buy", "Buy", "Adjustments", "100", "15.00", "1500.00", "USD", "20.00", "2000.00"),
    ("QID-0024", 1, "", _D, "Buy", "Buy", "Adjustments", "10", "9.00", "90.00", "USD", "10.00", "100.00"),
    ("QID-0025", 1, "GHI", "2026-02-20", "Sell Exchange", "Sell", "Transfer securities", "10", "9.00", "90.00",
     "USD", "10.00", "100.00"),
    ("QID-0026", 1, "ABC", _D, "Buy", "Buy", "Adjustments", "10", "750.00", "7500.00", "INR", "800.00",
     "8000.00"),
    ("QID-0027", 2, "DEF", _D, "Sell", "Sell", "Adjustment", "-35", "4.00", "-140.00", "USD", "4.20", "-147.00"),
    ("QID-0028", 1, "DEF", "2026-03-16", "Buy", "Buy", "Merger", "25", "1.00", "25.00", "USD", "40.00", "1000.00"),
    ("QID-0029", 1, "XYZ", "2026-03-16", "Sell", "Sell", "merger", "100", "1.00", "100.00", "USD", "10.00",
     "1000.00"),
    ("QID-0030", 1, "DEF", "2026-03-16", "Buy", "Buy", "Fractional share entitlement", "0.5", "1.00", "0.50",
     "USD", "40.00", "20.00"),
    ("QID-0031", 1, "XYZ", _D, "Buy", "Buy", "Adjustments", "10", "9.00", "90.00", "USD", "10.00", "105.00"),
    ("QID-0032", 1, "XYZ", _D, "Sell", "Sell", "Adjustment pending custodian letter", "10", "9.00", "90.00",
     "USD", "10.00", "100.00"),
    ("QID-0033", 1, "GHI", _D, "Buy", "Buy", "Broker note: see attached", "10", "9.00", "90.00", "USD", "10.00",
     "100.00"),
]

SCRUB_COLUMNS = ["Transaction ID", "Household ID", "Household Name", "Person ID", "Account Number",
                 "Account Name", "Security ID", "Security Symbol", "Security Description", "Transaction Date",
                 "Effective Date", "Transaction Type", "Transaction Side", "Description", "Notes", "Units",
                 "Unit Price", "Amount", "Currency", "Custodian", "Price Table Price",
                 "Calculated Amount Price Table", "Transaction Status"]
NUMERIC_COLUMNS = {"Units", "Unit Price", "Amount", "Price Table Price", "Calculated Amount Price Table"}


def scrub_rows():
    names = {s["symbol"]: s["security_name"] for s in SECURITIES}
    result = []
    for entry in SCRUB:
        txn, acct, symbol, date, kind, side, notes, units, price, amount, ccy, table_price, table_amount = entry[:13]
        status = entry[13] if len(entry) > 13 else "Posted"
        account = ACCOUNTS[acct - 1]
        result.append(dict(zip(SCRUB_COLUMNS, [
            txn, "H300101", "Household Sample 01", "P300101", account["account_number"], account["account_name"],
            f"SEC-DEMO-{symbol}" if symbol else "", symbol, names.get(symbol, "Unidentified security"), date, date,
            kind, side, f"SYNTHETIC {side} of {names.get(symbol, 'unidentified security')} - {txn}", notes, units,
            price, amount, ccy, account["custodian"], table_price, table_amount, status])))
    return result


# ---- expected results (hand-authored) ------------------------------------
_BM, _SM = "Buy - Merge In Exchange", "Sell - merge out exchange"
# (source row, transaction id, status, proposed type, proposed price, proposed amount)
EXPECTED_CHANGES = [
    (2, "QID-0001", "NEEDS_REVIEW", _BM, "20.00", "2000.00"),
    (3, "QID-0002", "NEEDS_REVIEW", "Buy - Stock Split", "12.50", "125.00"),
    (4, "QID-0003", "NEEDS_REVIEW", "Buy - Dividend Reinvested", "11.20", "50.40"),
    (5, "QID-0004", "NEEDS_REVIEW", "Buy - Expired", "2.00", "40.00"),
    (6, "QID-0005", "NEEDS_REVIEW", _BM, "9.60", "240.00"),
    (7, "QID-0006", "NEEDS_REVIEW", _SM, "8.00", "240.00"),
    (8, "QID-0007", "NEEDS_REVIEW", _SM, "6.25", "250.00"),
    (9, "QID-0008", "NEEDS_REVIEW", "Sell - Expired", "3.40", "51.00"),
    (10, "QID-0009", "NEEDS_REVIEW", _SM, "2.50", "150.00"),
    (21, "QID-0020", "NEEDS_REVIEW", _SM, "20.00", "1000.00"),
    (22, "QID-0021", "NEEDS_REVIEW", _SM, "20.00", "2000.00"),
    (23, "QID-0022", "NEEDS_REVIEW", _BM, "12.50", "1000.00"),
    (28, "QID-0027", "NEEDS_REVIEW", _SM, "4.20", "-147.00"),
    (29, "QID-0028", "NEEDS_REVIEW", _BM, "40.00", "1000.00"),
    (30, "QID-0029", "NEEDS_REVIEW", _SM, "10.00", "1000.00"),
]
# (source row, transaction id, status, reason code that must be recorded)
EXPECTED_EXCEPTIONS = [
    (11, "QID-0010", "PROTECTED", "PROTECT_LIVE_DOWNLOADING"),
    (12, "QID-0011", "EXCLUDED", "IGNORE_PAYDOWN"),
    (13, "QID-0012", "EXCLUDED", "LEAVE_LIQUIDATION"),
    (14, "QID-0013", "ZERO_VALUE", "ZERO_PRICE_TABLE_PRICE"),
    (15, "QID-0014", "ZERO_VALUE", "ZERO_CALCULATED_AMOUNT"),
    (16, "QID-0015", "SKIPPED_REVERSED", "REVERSED_TRANSACTION"),
    (17, "QID-0016", "MANUAL_REVIEW", "MANUAL_FC_CIL"),
    (18, "QID-0017", "MANUAL_REVIEW", "MANUAL_FEES"),
    (19, "QID-0018", "MANUAL_REVIEW", "MANUAL_UNKNOWN_DISTRIBUTION"),
    (20, "QID-0019", "MANUAL_REVIEW", "MANUAL_UNKNOWN_CONTRIBUTION"),
    (24, "QID-0001", "EXCEPTION", "DUPLICATE_TRANSACTION"),
    (25, "QID-0024", "EXCEPTION", "MISSING_SECURITY_ID"),
    (26, "QID-0025", "EXCEPTION", "MISSING_REFERENCE_PRICE"),
    (27, "QID-0026", "EXCEPTION", "CURRENCY_MISMATCH"),
    (31, "QID-0030", "MANUAL_REVIEW", "MANUAL_FC_CIL"),
    (32, "QID-0031", "EXCEPTION", "CALCULATED_AMOUNT_MISMATCH"),
    (33, "QID-0032", "MANUAL_REVIEW", "MANUAL_AMBIGUOUS_ADJUSTMENT"),
    (34, "QID-0033", "MANUAL_REVIEW", "UNKNOWN_MAPPING"),
]
# (event, account, leg, units, price, amount) - legs the custodian has not booked
EXPECTED_NEW = [
    ("CA-DEMO-SPLIT", _A1, "SPLIT_UNITS", "100", "50", "5000.00"),
    ("CA-DEMO-MERGER", _A1, "CASH", "0", "2.00", "20.00"),
    ("CA-DEMO-MERGER", _A1, "CASH_IN_LIEU", "0.5", "100.00", "50.00"),
    ("CA-DEMO-SPIN", _A1, "SPINOFF_CHILD", "20", "37.5", "750.00"),
]
_DONE = ["SOURCE_UPLOADED", "SCOPE_CONFIRMED", "MAPPING_COMPLETED", "DUPLICATE_CHECKED", "PROTECTED_IDENTIFIED",
         "ZERO_PRICE_IDENTIFIED", "ZERO_AMOUNT_IDENTIFIED", "REVERSED_SKIPPED", "PAYDOWNS_UNTOUCHED",
         "LIQUIDATIONS_UNTOUCHED", "BUY_MAPPINGS", "SELL_MAPPINGS", "NEW_REVIEWED", "OFFSETS_REVIEWED"]
_OPEN = ["HISTORY_REVIEWED", "UNKNOWN_REVIEWED", "PRICE_REFERENCES", "AMOUNTS_VALIDATED", "EXISTING_REVIEWED", "CORPORATE_REVIEWED",
         "FRACTIONAL_REVIEWED", "ANALYST_COMPLETED", "IMPORT_VALIDATED", "EXPORT_GENERATED",
         "DOWNSTREAM_RECORDED"]
EXPECTED_CHECKLIST = [(c, "COMPLETE") for c in _DONE] + [(c, "PENDING") for c in _OPEN]

# (history transaction id, status, proposed type, proposed price, proposed amount) - hand-authored
EXPECTED_HISTORY = [
    ("HIST-E01", "NEEDS_REVIEW", _SM, "8.00", "80.00"),        # approved mapping changes the type only
    ("HIST-E02", "NEEDS_REVIEW", "Buy", "12.00", "120.00"),    # amount wrong; approved reference price
    ("HIST-E03", "EXCEPTION", "Buy", None, None),              # amount wrong; no price evidence
    ("HIST-E04", "PROTECTED", None, None, None),
    ("HIST-E05", "NO_ACTION", None, None, None),               # reference only
    ("HIST-E06", "NEEDS_REVIEW", _SM, "9.00", "45.00"),        # consolidated from HIST-E05
]
