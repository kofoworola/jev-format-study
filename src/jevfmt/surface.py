"""How the facts in a draft reply are written."""

import random
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from jevfmt.payloads.core import SYMBOLS, Fact

STYLES = ("long24", "long12", "short")


def clock(t: datetime, style: str) -> str:
    if style == "long12":
        return f"{t.hour % 12 or 12}:{t:%M} {'am' if t.hour < 12 else 'pm'}"
    return f"{t:%H:%M}"


def day(d: date, style: str, today: date, weekday: str | None = None) -> str:
    name = weekday or f"{d:%A}"
    year = f" {d.year}" if d.year != today.year else ""
    if style == "short":
        return f"{name[:3]} {d.day} {d:%b}{year}"
    return f"{name} {d.day} {d:%B}{year}"


def money(amount: Decimal, currency: str) -> str:
    return f"{SYMBOLS[currency]}{amount:,.2f}"


def write(fact: Fact, value: Any, style: str, now: datetime, weekday: str | None = None) -> str:
    """value, in the way that a reply would state this kind of fact."""
    today = now.date()
    match fact.kind:
        case "datetime":
            t = value.astimezone(now.tzinfo)
            joint = ", " if style == "short" else " at "
            return f"{day(t.date(), style, today, weekday)}{joint}{clock(t, style)}"
        case "time":
            return clock(value.astimezone(now.tzinfo), style)
        case "date":
            return day(value, style, today, weekday)
        case "money":
            return money(value, fact.currency)
        case "minutes":
            return f"{value} minute{'s' * (value != 1)}"
        case "percent":
            return f"{value}%"
        case "bytes":
            return f"{value} MB"
        case "count":
            return str(value)
    return str(value)


def pick_style(rng: random.Random) -> str:
    return rng.choice(STYLES)
