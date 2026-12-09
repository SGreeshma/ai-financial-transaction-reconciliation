"""Decimal-only money handling. Floats are rejected everywhere in this package."""
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation

ROUNDING_MODES = {
    "ROUND_HALF_UP": ROUND_HALF_UP,
    "ROUND_HALF_EVEN": ROUND_HALF_EVEN,
    "ROUND_DOWN": ROUND_DOWN,
}
DEFAULT_CURRENCY_PRECISION = {"USD": 2, "INR": 2, "EUR": 2, "GBP": 2, "JPY": 0}
PRICE_PLACES = 6
UNIT_PLACES = 6


def parse_decimal(value) -> Decimal | None:
    """Parse source text into Decimal. Blank gives None; anything unreadable raises ValueError."""
    if value is None:
        return None
    if isinstance(value, float):
        raise TypeError("float is not allowed in financial calculations")
    if isinstance(value, (Decimal, int)):
        return Decimal(value)
    text = str(value).strip()
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    try:
        number = Decimal(text.replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError(f"not a number: {value!r}") from exc
    if not number.is_finite():
        raise ValueError(f"not a finite number: {value!r}")
    return -number if negative else number


def round_places(value: Decimal, places: int, mode: str = "ROUND_HALF_UP") -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUNDING_MODES[mode])


def round_money(value: Decimal, currency: str, precision: dict | None = None,
                mode: str = "ROUND_HALF_UP") -> Decimal:
    table = precision or DEFAULT_CURRENCY_PRECISION
    if currency not in table:
        raise ValueError(f"no currency precision configured for {currency!r}")
    return round_places(value, int(table[currency]), mode)


def round_price(value: Decimal, mode: str = "ROUND_HALF_UP") -> Decimal:
    return round_places(value, PRICE_PLACES, mode)


def round_units(value: Decimal, places: int = UNIT_PLACES) -> Decimal:
    return round_places(value, places, "ROUND_HALF_UP")


def plain(value: Decimal | None) -> str | None:
    """Fixed-point string without exponent notation."""
    return None if value is None else format(value, "f")
