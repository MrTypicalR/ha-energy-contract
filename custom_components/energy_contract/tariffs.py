"""Tariff arithmetic without Home Assistant, so tests can run anywhere.

A tariff sheet holds the prices that start on its valid_from date. A sheet does not need every price: what it leaves
out carries on from the sheets before it. So a network operator's new grid costs on 1 January can be a sheet with only
those two amounts, while the supplier's prices stay.

sheet = {"valid_from": "YYYY-MM-DD", "name": str, <price fields>, "netting": "on" | "off"}
"""

from __future__ import annotations

import calendar
from collections.abc import Callable, Iterable
from datetime import date
from typing import Any

PER_KWH = ("electricity_normal", "electricity_low", "electricity_single", "return_compensation", "return_costs")
PER_M3 = ("gas",)
PER_DAY = ("electricity_delivery_day", "electricity_grid_day", "gas_delivery_day", "gas_grid_day")
PER_MONTH = ("electricity_delivery_month", "gas_delivery_month")
GAS_FIXED = ("gas_delivery_day", "gas_grid_day", "gas_delivery_month")
REDUCTION = "tax_reduction_day"
NUMBERS = PER_KWH + PER_M3 + PER_DAY + PER_MONTH + (REDUCTION,)
NETTING = "netting"


def iso_date(value: Any) -> str:
    """A date as YYYY-MM-DD, or "" when it is not a valid date."""
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(str(value or "")[:10]).isoformat()
    except ValueError:
        return ""


def clean_sheet(raw: dict[str, Any]) -> dict[str, Any]:
    """A sheet with only known fields; empty or invalid numbers are left out, so they carry on."""
    sheet: dict[str, Any] = {"valid_from": iso_date(raw.get("valid_from"))}
    name = str(raw.get("name") or "").strip()
    if name:
        sheet["name"] = name[:100]
    for key in NUMBERS:
        value = raw.get(key)
        if value is None or value == "":
            continue
        try:
            number = float(str(value).replace(",", ".")) if isinstance(value, str) else float(value)
        except (TypeError, ValueError):
            continue
        if number == number and abs(number) != float("inf"):
            sheet[key] = number
    if raw.get(NETTING) in ("on", "off"):
        sheet[NETTING] = raw[NETTING]
    return sheet


def _ordered(sheets: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    # sorted() is stable: two sheets on the same day apply in the order they were added.
    return sorted((s for s in sheets if s.get("valid_from")), key=lambda s: s["valid_from"])


def effective(sheets: Iterable[dict[str, Any]], day: str) -> dict[str, Any] | None:
    """The prices on a day: every sheet up to that day, later ones overriding what they fill in. None before the first."""
    applicable = [s for s in _ordered(sheets) if s["valid_from"] <= day]
    if not applicable:
        return None
    out: dict[str, Any] = {}
    for sheet in applicable:
        for key in (*NUMBERS, NETTING):
            if key in sheet:
                out[key] = sheet[key]
    out["valid_from"] = applicable[-1]["valid_from"]
    if applicable[-1].get("name"):
        out["name"] = applicable[-1]["name"]
    return out


def next_change(sheets: Iterable[dict[str, Any]], day: str) -> str | None:
    """The first date after day on which a sheet starts."""
    later = [s["valid_from"] for s in _ordered(sheets) if s["valid_from"] > day]
    return later[0] if later else None


def fixed_per_day(prices: dict[str, Any] | None, day: str) -> float | None:
    """Fixed costs of one day: the daily amounts, plus monthly amounts spread over the days of that month, minus the
    energy tax reduction."""
    if prices is None:
        return None
    when = date.fromisoformat(day)
    days_in_month = calendar.monthrange(when.year, when.month)[1]
    total = sum(prices.get(k, 0.0) for k in PER_DAY)
    total += sum(prices.get(k, 0.0) for k in PER_MONTH) / days_in_month
    total -= prices.get(REDUCTION, 0.0)
    return round(total, 6)


def gas_fixed_per_day(prices: dict[str, Any] | None, day: str) -> float | None:
    """The part of the fixed costs of one day that is for gas. The rest, with the tax reduction, is for electricity."""
    if prices is None:
        return None
    return fixed_per_day({key: prices[key] for key in GAS_FIXED if key in prices}, day)


def fixed_month_to_date(
    sheets: list[dict[str, Any]],
    day: str,
    per_day: Callable[[dict[str, Any] | None, str], float | None] = fixed_per_day,
) -> float | None:
    """Fixed costs from the 1st of the month up to and including day, each day with the prices of that day."""
    when = date.fromisoformat(day)
    total = 0.0
    found = False
    for number in range(1, when.day + 1):
        current = when.replace(day=number).isoformat()
        value = per_day(effective(sheets, current), current)
        if value is not None:
            total += value
            found = True
    return round(total, 2) if found else None


def electricity_price(prices: dict[str, Any] | None, low: bool | None) -> float | None:
    """Price per kWh. low is None without a tariff sensor: then the single tariff (or normal) counts."""
    if prices is None:
        return None
    if low is None:
        return prices.get("electricity_single", prices.get("electricity_normal"))
    value = prices.get("electricity_low" if low else "electricity_normal")
    return value if value is not None else prices.get("electricity_single")


def return_price(prices: dict[str, Any] | None, low: bool | None) -> float | None:
    """What a returned kWh is worth: with netting the electricity price, otherwise the compensation; minus the return
    costs."""
    if prices is None:
        return None
    base = electricity_price(prices, low) if prices.get(NETTING) == "on" else prices.get("return_compensation")
    if base is None:
        return None
    return round(base - prices.get("return_costs", 0.0), 6)
