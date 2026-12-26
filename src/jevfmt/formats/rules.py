"""What a provider's formatting rules say. engine.py applies them.

The rules for one app live in formats/<app>.py as RULES. They say what the
provider's API documentation says about its fields, and nothing about the
cases in the dataset.

A path names a field by its keys, joined with dots. List positions are left
out. It matches any field whose path ends with it: "price.amount" matches
data[0].items[2].price.amount.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class Money:
    amount: Decimal  # in the main unit, such as pounds
    currency: str


@dataclass(frozen=True)
class Span:
    """A time range. The end is exclusive."""

    start: datetime
    end: datetime


@dataclass(frozen=True)
class MoneyField:
    """minor: the field counts pence or cents. currency: a literal such as
    "GBP", or "@key" for the nearest field called key, looking outwards."""

    minor: bool
    currency: str


@dataclass(frozen=True)
class RangeField:
    """An object that holds a time range worth splitting by day, such as a
    busy time or an event. Leave out billing periods.

    parent      path of the object, or "" for any object with both keys
    start, end  keys in it, which may be dotted ("start.dateTime"). Values are
                ISO datetimes, or ISO dates where the end date is exclusive
    """

    parent: str
    start: str
    end: str


@dataclass(frozen=True)
class Context:
    """What an implied-facts function can use besides the response."""

    args: dict
    now: datetime  # in the study's time zone


# Facts that follow from a response without being written in it, as (label,
# value) pairs. A value is text, a number, a datetime, a date, a Span, a Money,
# or a list of these. The engine formats them.
Implied = list[tuple[str, Any]]


@dataclass(frozen=True)
class Rules:
    # Fields that say nothing about the customer's question: IDs that only
    # software uses, etags, links to API resources, type markers, and so on.
    noise: frozenset[str]
    # Integer fields that hold Unix times in seconds. ISO values are found
    # without being listed.
    unix_times: frozenset[str] = frozenset()
    money: dict[str, MoneyField] = field(default_factory=dict)
    ranges: tuple[RangeField, ...] = ()
    # Whether a response is an error.
    is_error: Callable[[Any], bool] = lambda response: False
    # By action name. Never called for an error.
    implied: dict[str, Callable[[Any, Context], Implied]] = field(default_factory=dict)


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def parse_date(value: str) -> date:
    return date.fromisoformat(value)
