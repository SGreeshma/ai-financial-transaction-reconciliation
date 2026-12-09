"""Authoritative financial calculations. Pure functions, no database, API or AI access."""
from decimal import Decimal

from .money import UNIT_PLACES, round_money, round_places, round_price, round_units

ZERO = Decimal(0)


def signed_amount(units: Decimal, price: Decimal, sign_source: Decimal | None, currency: str,
                  precision=None, mode="ROUND_HALF_UP") -> Decimal:
    """|units| x price, rounded. The sign follows the source amount, else the units.

    This sign convention is a demonstration default pending business confirmation.
    """
    if price < 0:
        raise ValueError("price cannot be negative")
    magnitude = round_money(abs(units) * price, currency, precision, mode)
    reference = sign_source if sign_source not in (None, ZERO) else units
    return -magnitude if reference < 0 else magnitude


def correct_existing(units, original_price, original_amount, new_price, currency,
                     precision=None, mode="ROUND_HALF_UP", new_units=None) -> dict:
    """Correction of a booked transaction: amount = |units| x price, signed like the booking.

    `units` are the booked units. `new_units` (optional) are approved corrected units; the booked record is
    still never changed - a unit correction is exported as an adjustment line with the unit difference.
    """
    used = units if new_units is None else new_units
    amount = signed_amount(used, new_price, original_amount, currency, precision, mode)
    return {
        "units": used,
        "proposed_unit_price": new_price,
        "proposed_amount": amount,
        "price_difference": None if original_price is None else new_price - original_price,
        "amount_difference": None if original_amount is None else amount - original_amount,
    }


def new_leg_amount(new_units, price, currency, precision=None, mode="ROUND_HALF_UP") -> Decimal:
    return round_money(new_units * price, currency, precision, mode)


def arithmetic_average(references: list[tuple[Decimal, Decimal]]) -> Decimal:
    """references = [(units, price)]."""
    if not references:
        raise ValueError("no eligible reference prices")
    return round_price(sum((p for _, p in references), ZERO) / len(references))


def weighted_average(references) -> Decimal:
    total_units = sum((abs(u) for u, _ in references), ZERO)
    if total_units == 0:
        raise ValueError("weighted average needs non-zero units")
    return round_price(sum((abs(u) * p for u, p in references), ZERO) / total_units)


def median_price(references) -> Decimal:
    prices = sorted(p for _, p in references)
    if not prices:
        raise ValueError("no eligible reference prices")
    middle = len(prices) // 2
    if len(prices) % 2:
        return round_price(prices[middle])
    return round_price((prices[middle - 1] + prices[middle]) / 2)


METHODS = {
    "ARITHMETIC_AVERAGE": arithmetic_average,
    "WEIGHTED_AVERAGE": weighted_average,
    "MEDIAN": median_price,
}


def consolidate_price(methodology: str, references, approved_source_price: Decimal | None = None) -> Decimal:
    if methodology == "APPROVED_REFERENCE_SOURCE":
        if approved_source_price is None:
            raise ValueError("no approved reference price for this security and date")
        return approved_source_price
    if methodology not in METHODS:
        raise ValueError(f"unknown pricing methodology {methodology!r}")
    return METHODS[methodology](references)


def stock_split(units_before, price_before, ratio_new, ratio_old, currency, precision=None) -> dict:
    """a:b split: units x a/b, price x b/a."""
    if ratio_new <= 0 or ratio_old <= 0:
        raise ValueError("split ratio must be positive")
    units_after = round_units(units_before * ratio_new / ratio_old)
    price_after = round_price(price_before * ratio_old / ratio_new)
    return {
        "units_before": units_before,
        "units_after": units_after,
        "additional_units": units_after - units_before,
        "price_before": price_before,
        "price_after": price_after,
        "value_before": round_money(units_before * price_before, currency, precision),
        "value_after": round_money(units_after * price_after, currency, precision),
    }


def fractional_entitlement(total_entitlement: Decimal, delivery_places: int = 0) -> dict:
    """Split an entitlement into delivered units (rounded down) and the fraction."""
    whole = round_places(total_entitlement, delivery_places, "ROUND_DOWN")
    return {"total_entitlement": total_entitlement, "whole_units": whole,
            "fractional_units": total_entitlement - whole}


def cash_in_lieu(fractional_units, fractional_price, currency, precision=None, mode="ROUND_HALF_UP") -> Decimal:
    return round_money(fractional_units * fractional_price, currency, precision, mode)


def merger(outgoing_units, exchange_ratio=None, cash_per_old_share=None, currency="USD",
           precision=None, delivery_places: int = 0) -> dict:
    """Stock and cash legs are computed independently."""
    result = {"outgoing_units": outgoing_units, "total_entitlement": None, "whole_units": None,
              "fractional_units": None, "cash_consideration": None}
    if exchange_ratio is not None and exchange_ratio != 0:
        total = round_units(outgoing_units * exchange_ratio)
        result.update(fractional_entitlement(total, delivery_places))
    if cash_per_old_share is not None and cash_per_old_share != 0:
        result["cash_consideration"] = round_money(outgoing_units * cash_per_old_share, currency, precision)
    return result


def spin_off(parent_units, parent_price, distribution_ratio, allocation_percentage, currency,
             precision=None, delivery_places: int = 0) -> dict:
    """allocation_percentage is a fraction between 0 and 1 (0.15 means 15%)."""
    if not ZERO <= allocation_percentage <= 1:
        raise ValueError("allocation percentage must be between 0 and 1")
    value_before = round_money(parent_units * parent_price, currency, precision)
    child_value = round_money(value_before * allocation_percentage, currency, precision)
    parent_after = value_before - child_value  # subtraction avoids double counting after rounding
    total = round_units(parent_units * distribution_ratio)
    result = fractional_entitlement(total, delivery_places)
    result.update(parent_value_before=value_before, parent_value_after=parent_after,
                  child_value=child_value, combined_value=parent_after + child_value,
                  child_price=round_price(child_value / total) if total else None)
    return result


def outstanding(amounts) -> Decimal:
    return sum(amounts, ZERO)


def offset(outstanding_amount: Decimal, existing_offsets: Decimal = ZERO,
           requested: Decimal | None = None) -> dict:
    """Full offset by default; a partial offset must oppose the balance and not exceed it."""
    remaining = outstanding_amount + existing_offsets
    if remaining == 0:
        raise ValueError("nothing is outstanding; an offset would be a duplicate")
    proposed = -remaining if requested is None else requested
    if proposed == 0 or (proposed > 0) == (remaining > 0):
        raise ValueError("offset must have the opposite sign to the outstanding balance")
    if abs(proposed) > abs(remaining):
        raise ValueError("offset cannot exceed the outstanding balance")
    return {"outstanding": remaining, "proposed_offset": proposed, "residual": remaining + proposed}


__all__ = ["UNIT_PLACES"] + [n for n in dir() if not n.startswith("_")]
