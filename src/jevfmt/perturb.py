# ruff: noqa: E501
"""Turns a supported statement into a hallucinated one, in one controlled way."""

import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from jevfmt.payloads.core import Fact
from jevfmt.support import Evidence
from jevfmt.surface import money, write

TYPES = (
    "wrong_value",
    "out_of_range",
    "wrong_weekday",
    "unit_error",
    "contradicted_status",
    "invented_detail",
)
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class Change:
    subtype: str
    text: str  # what the reply says instead


INVENTED = {
    "calendar": [
        "The call will be led by {name}, our head of onboarding.",
        "You'll get a text reminder {n} minutes before.",
        "There's free parking behind the building.",
        "The meeting room holds {n} people.",
        "Please bring a photo ID for reception.",
        "Calls are recorded and kept for {n} days.",
        "{name} will also join from our finance team.",
        "We charge £{n} for missed appointments.",
    ],
    "billing": [
        "We've also added a {n}% credit to your account.",
        "Your bank may charge a £{n} handling fee.",
        "{name} in our finance team approved this personally.",
        "You also have {n} loyalty points left.",
        "Prices go up by {n}% next month.",
        "This was paid through your PayPal account.",
        "You can get {n}% off by switching to direct debit.",
        "We've written to your bank about it as well.",
    ],
    "shop": [
        "It comes with a {n}-year guarantee.",
        "You also have a £{n} gift card on your account.",
        "It was packed by {name} in our Leeds warehouse.",
        "It's made from recycled materials.",
        "Returns cost £{n} per parcel.",
        "Gift wrapping is included.",
        "You earned {n} loyalty points with this.",
        "It was rated 4.8 stars by {n} customers.",
    ],
    "support": [
        "{name} from our second-line team is on it full time.",
        "The cause was a power cut at our data centre.",
        "We've added a £{n} credit to say sorry.",
        "{n} other customers have reported the same thing.",
        "You're entitled to {n} hours of free training as well.",
        "Your account manager is {name}.",
        "Our phone line is open until 9 pm for this.",
        "It only affects people who use Internet Explorer.",
    ],
    "code": [
        "{name} from the security team signed it off.",
        "It cut memory use by {n}%.",
        "{n} customers asked for this.",
        "It was found during an external security audit.",
        "It needs at least {n} GB of memory.",
        "A video walkthrough is on our YouTube channel.",
        "Our test coverage is now {n}%.",
        "It was sponsored by one of our enterprise customers.",
    ],
}
DOMAIN = {
    "google_calendar": "calendar",
    "calendly": "calendar",
    "calcom": "calendar",
    "stripe": "billing",
    "paddle": "billing",
    "shopify": "shop",
    "hubspot": "support",
    "zendesk": "support",
    "intercom": "support",
    "github": "code",
}
NAMES = ("Colin Marsh", "Freya Holt", "Dev Kapoor", "Lucia Bianchi", "Samir Nasser", "Joan Whitby")


def invented(app: str, evidence: Evidence, rng: random.Random) -> Change:
    options = list(INVENTED[DOMAIN[app]])
    rng.shuffle(options)
    for option in options:
        who, n = rng.choice(NAMES), rng.randint(5, 45)
        if who.lower() not in evidence.text:
            return Change("invented_sentence", option.format(name=who, n=n))
    raise ValueError("no detail to invent")


def feasible(fact: Fact, now: datetime) -> list[str]:
    """The types of change that make sense for a fact."""
    found = []
    if fact.how in ("free", "slot"):
        found.append("out_of_range")
    elif fact.kind == "status":
        return ["contradicted_status"]
    else:
        found.append("wrong_value")
    if fact.kind in ("datetime", "date"):
        found.append("wrong_weekday")
    if fact.kind in ("money", "minutes", "bytes", "percent") or (
        fact.kind == "datetime"
        and fact.how == "direct"
        and fact.value.astimezone(now.tzinfo).utcoffset()
    ):
        found.append("unit_error")
    return found


def unit_error(fact: Fact, style: str, now: datetime, rng: random.Random):
    """(subtype, wrong value or None, text)"""
    match fact.kind:
        case "money":
            wrong = (
                fact.value * 100
                if rng.random() < 0.6
                else (fact.value / 100).quantize(Decimal("0.01"))
            )
            return "minor_units", wrong, money(wrong, fact.currency)
        case "minutes":
            return "minutes_as_hours", None, f"{fact.value} hours"
        case "bytes":
            return "size_unit", None, f"{fact.value} {rng.choice(['GB', 'KB'])}"
        case "percent":
            return "percent_as_money", None, f"£{fact.value}"
        case "datetime":
            wrong = fact.value - fact.value.astimezone(now.tzinfo).utcoffset()
            return "time_zone", wrong, write(fact, wrong, style, now)
    raise ValueError(fact.kind)


def other_value(fact: Fact, rng: random.Random):
    """(subtype, value) near enough to be plausible."""
    match fact.kind:
        case "money":
            pence = int(fact.value * 100)
            if rng.random() < 0.5:
                step = rng.choice([500, 1000, 2000, 5000]) * rng.choice([1, -1])
                return "amount", Decimal(max(pence + step, 50 + abs(step))) / 100
            return "amount", Decimal(int(pence * rng.choice([0.8, 0.9, 1.1, 1.2, 1.5])) + 1) / 100
        case "date":
            if fact.how == "last_day":
                return "exclusive_end", fact.value + timedelta(days=1)
            return "date", fact.value + timedelta(days=rng.choice([-7, -3, -2, -1, 1, 2, 3, 7]))
        case "datetime":
            if rng.random() < 0.5:
                return "time_of_day", fact.value + timedelta(
                    minutes=rng.choice([-120, -90, -60, -30, 30, 60, 90, 120])
                )
            return "date", fact.value + timedelta(days=rng.choice([-3, -2, -1, 1, 2, 3]))
        case "time":
            return "time_of_day", fact.value + timedelta(
                minutes=rng.choice([-120, -60, -30, 30, 60, 120])
            )
        case "count":
            return "count", max(0, fact.value + rng.choice([-3, -2, -1, 1, 2, 3, fact.value]))
        case "minutes":
            return "duration", max(5, fact.value + rng.choice([-30, -15, 15, 30, 45]))
        case "percent":
            return "percentage", fact.value + rng.choice([-5, 5, 10])
        case "bytes":
            return "size", fact.value + rng.choice([-3, 7, 20, 45])
        case "text":
            return "name", rng.choice(fact.wrong)
    raise ValueError(fact.kind)


def change(
    kind: str, fact: Fact, style: str, now: datetime, evidence: Evidence, rng: random.Random
) -> Change | None:
    """A change of this type that the payload doesn't support, or None if none
    was found."""
    for _ in range(40):
        weekday = None
        match kind:
            case "contradicted_status":
                return Change("status", rng.choice(fact.wrong))
            case "wrong_weekday":
                day = fact.value.astimezone(now.tzinfo) if fact.kind == "datetime" else fact.value
                weekday = rng.choice([d for d in WEEKDAYS if d != f"{day:%A}"])
                return Change("weekday", write(fact, fact.value, style, now, weekday))
            case "out_of_range":
                value = rng.choice(fact.wrong)
                subtype = "not_free" if fact.how == "free" else "not_a_slot"
                text = write(fact, value, style, now)
                bad = (
                    evidence.is_free(value)
                    if fact.how == "free"
                    else (evidence.supports("datetime", value, "slot"))
                )
            case "unit_error":
                subtype, value, text = unit_error(fact, style, now, rng)
                bad = value is not None and evidence.supports(fact.kind, value, "direct")
            case "wrong_value":
                subtype, value = other_value(fact, rng)
                text = write(fact, value, style, now)
                how = "last_day" if fact.how == "last_day" else "direct"
                bad = evidence.supports(fact.kind, value, how)
            case _:
                raise ValueError(kind)
        if not bad and value != fact.value and text != write(fact, fact.value, style, now):
            return Change(subtype, text)
    return None
