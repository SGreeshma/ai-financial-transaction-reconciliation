"""SYNTHETIC volume upload: a ~300-row scrub file for demos. Not used by the seed or the tests.

Usage (from backend/):  python -m seed.volume [--rows 300] [--out PATH]

Rows are generated with a fixed random seed, so the file is the same every run. Every row path the engine
knows is represented: approved mappings (Needs Review), protected / excluded / reversed / zero-value rows,
manual-review notes and exceptions (duplicate, missing security, currency mismatch, amount mismatch).
Upload it for household "Household Sample 01" (accounts DEMO-ACC-0001 / DEMO-ACC-0002).
"""
import argparse
import random
from decimal import Decimal
from pathlib import Path

from . import data
from .seed import write_csv, write_xlsx

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "data" / "sample_uploads" / "QID-volume_sample_scrub.xlsx"
SYMBOLS = ("ABC", "XYZ", "DEF", "GHI")
CENT = Decimal("0.01")

# share of the file per scenario; the remainder becomes approved mappings
SCENARIOS = [  # (weight per 300 rows, scenario)
    (15, "protected"), (12, "paydown"), (12, "liquidation"), (10, "reversed"), (10, "zero_price"),
    (8, "zero_amount"), (10, "fees"), (8, "cash_in_lieu"), (6, "distribution"), (6, "contribution"),
    (8, "ambiguous"), (10, "unknown"), (5, "missing_security"), (5, "currency"), (8, "amount_mismatch"),
]
DUPLICATES_PER_300 = 8
UNKNOWN_NOTES = ["Broker note: see attached", "Custodian query pending", "Reorg memo 2026", "See ops ticket",
                 "Corporate reorganisation", "Statement correction requested"]
AMBIGUOUS_NOTES = ["Adjustment pending custodian letter", "Adjustments per statement", "Year end adjustment",
                   "Adjustment awaiting confirmation"]


def _money(value) -> str:
    return str(Decimal(value).quantize(CENT))


class _Builder:
    def __init__(self, seed: int):
        self.rand = random.Random(seed)
        self.count = 0

    def units(self, fractional_ok=True) -> Decimal:
        whole = Decimal(self.rand.randint(1, 400))
        return whole + Decimal("0.5") if fractional_ok and self.rand.random() < 0.1 else whole

    def price(self, low=2, high=150, even_cents=False) -> Decimal:
        cents = self.rand.randint(low * 100, high * 100)
        return Decimal(cents - cents % 2 if even_cents else cents) / 100

    def row(self, *, kind, side, notes, account=None, symbol=None, units=None, booked=None, table=None,
            table_amount=None, currency="USD", status="Posted", txn=None, negative=False):
        units = units if units is not None else self.units()
        fractional = units != units.to_integral_value()
        booked = booked if booked is not None else self.price(even_cents=fractional)
        table = table if table is not None else self.price(even_cents=fractional)
        if negative:
            units = -units
        amount = _money(units * booked)
        table_amount = table_amount if table_amount is not None else _money(units * table)
        self.count += 1
        return (txn or f"VOL-{self.count:05d}", account or self.rand.choice((1, 2)),
                SYMBOLS[self.rand.randrange(4)] if symbol is None else symbol,
                f"2026-02-{self.rand.randint(2, 27):02d}", kind, side, notes, str(units), str(booked), amount,
                currency, str(table), str(table_amount), status)


def build(rows: int = 300, seed: int = 28638) -> list[tuple]:
    b = _Builder(seed)
    scale = rows / 300
    plan = [(name, max(1, round(weight * scale))) for weight, name in SCENARIOS]
    duplicates = max(1, round(DUPLICATES_PER_300 * scale))
    mappings = rows - sum(n for _, n in plan) - duplicates
    if mappings < 1:
        raise SystemExit("--rows too small")

    result = []
    targets = [("Buy", note) for _, note, _ in data.BUY_TARGETS] + [("Sell", note) for _, note, _ in data.SELL_TARGETS]
    for i in range(mappings):
        side, note = targets[i % len(targets)]
        result.append(b.row(kind=side, side=side, notes=note, negative=side == "Sell" and b.rand.random() < 0.15))

    side = lambda: b.rand.choice(("Buy", "Sell"))  # noqa: E731
    for name, n in plan:
        for _ in range(n):
            s = side()
            if name == "protected":
                result.append(b.row(kind=s, side=s, notes="Account merging to live downloading"))
            elif name == "paydown":
                result.append(b.row(kind="Sell", side="Sell", notes="Paydown"))
            elif name == "liquidation":
                result.append(b.row(kind="Sell", side="Sell", notes=b.rand.choice(("liquidation", "Liquidation"))))
            elif name == "reversed":
                result.append(b.row(kind="Buy", side="Buy", notes="Merger", status="Reversed"))
            elif name == "zero_price":
                result.append(b.row(kind="Buy", side="Buy", notes="Adjustments", table=Decimal("0"),
                                    table_amount="100.00"))
            elif name == "zero_amount":
                result.append(b.row(kind="Buy", side="Buy", notes="Merger", table_amount="0"))
            elif name == "fees":
                result.append(b.row(kind="Fees", side="Sell", notes=b.rand.choice(("Fee", "Fees")),
                                    units=Decimal(1)))
            elif name == "cash_in_lieu":
                result.append(b.row(kind="Sell", side="Sell", units=Decimal("0.5"),
                                    notes=b.rand.choice(("FC_CIL", "Cash in lieu", "Fractional share entitlement"))))
            elif name == "distribution":
                result.append(b.row(kind="Buy", side="Buy", notes="Unknown distribution"))
            elif name == "contribution":
                result.append(b.row(kind="Buy", side="Buy", notes="Unknown contribution"))
            elif name == "ambiguous":
                result.append(b.row(kind=s, side=s, notes=b.rand.choice(AMBIGUOUS_NOTES)))
            elif name == "unknown":
                result.append(b.row(kind=s, side=s, notes=b.rand.choice(UNKNOWN_NOTES)))
            elif name == "missing_security":
                result.append(b.row(kind="Buy", side="Buy", notes="Adjustments", symbol=""))
            elif name == "currency":
                result.append(b.row(kind="Buy", side="Buy", notes="Adjustments", account=1, currency="INR",
                                    booked=b.price(500, 1500), table=b.price(500, 1500)))
            elif name == "amount_mismatch":
                good = b.row(kind="Buy", side="Buy", notes="Adjustments")
                result.append(good[:12] + (_money(Decimal(good[12]) + b.rand.randint(1, 50)),) + good[13:])

    # exact repeats of earlier approved-mapping rows (same transaction ID)
    result += [result[i] for i in b.rand.sample(range(mappings), duplicates)]
    b.rand.shuffle(result)
    return result


def scrub_rows(entries: list[tuple]) -> list[dict]:
    saved = data.SCRUB
    try:
        data.SCRUB = entries
        return data.scrub_rows()
    finally:
        data.SCRUB = saved


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", type=int, default=300)
    parser.add_argument("--seed", type=int, default=28638)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    rows = scrub_rows(build(args.rows, args.seed))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.suffix.lower() == ".csv":
        write_csv(args.out, rows)
    else:
        write_xlsx(args.out, rows, data.NUMERIC_COLUMNS, "QID volume SYNTHETIC")
    print(f"wrote {len(rows)} rows to {args.out}")


if __name__ == "__main__":
    main()
