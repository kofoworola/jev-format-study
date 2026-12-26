"""What every payload generator shares: the facts a payload supports, made-up
names, and times written the way each API writes them."""

import copy
import json
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from jevfmt.config import FIXTURES_DIR

SYMBOLS = {"GBP": "£", "EUR": "€", "USD": "$"}
QUARTER = timedelta(minutes=15)


@dataclass
class Fact:
    """Something a draft may say, with its true value and ways to get it wrong.

    kind    datetime, time, date, money, count, minutes, percent, bytes, status, text
    how     how the payload supports it: direct, free (a time that is free),
            slot (a time that can be booked), last_day (before an exclusive
            end), or implied (follows from other fields)
    wrong   values that the payload rules out. Statuses and texts need them;
            for a free time, these are the times that aren't free
    """

    kind: str
    value: Any
    label: str
    how: str = "direct"
    currency: str = ""
    wrong: list = field(default_factory=list)


@dataclass
class Payload:
    args: dict
    response: Any
    ask: str
    facts: list[Fact]


class World:
    """One draw of the random choices behind a payload."""

    def __init__(self, rng: random.Random, tz: ZoneInfo, now: datetime, edge: str):
        self.rng, self.tz, self.now, self.edge = rng, tz, now, edge

    def day(self, low: int, high: int) -> date:
        return self.now.astimezone(self.tz).date() + timedelta(days=self.rng.randint(low, high))

    def at(self, day: date, hour: int, minute: int = 0) -> datetime:
        return datetime.combine(day, time(hour, minute), self.tz)

    def when(self, low: int, high: int, first: int = 8, last: int = 18) -> datetime:
        """A quarter hour between two hours of the day, low to high days from now."""
        hour, minute = self.rng.randint(first, last - 1), self.rng.choice((0, 15, 30, 45))
        return self.at(self.day(low, high), hour, minute)

    def stamp(self, low: int, high: int) -> datetime:
        """As when, but to the second and at any time of the day, as logs are."""
        t = self.when(low, high, 0, 24) + timedelta(seconds=self.rng.randint(1, 899))
        return min(t, self.now - timedelta(minutes=3)) if high <= 0 else t

    def pick(self, options):
        return self.rng.choice(list(options))

    def others(self, options, value) -> list:
        return [o for o in options if o != value]

    def digits(self, n: int) -> str:
        return str(self.rng.randint(10 ** (n - 1), 10**n - 1))

    def code(self, n: int) -> str:
        return "".join(
            self.rng.choices("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789", k=n)
        )


def z(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def zms(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def zus(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000000Z")


def offset(t: datetime, zone: str) -> str:
    return t.astimezone(ZoneInfo(zone)).isoformat(timespec="seconds")


def unix(t: datetime) -> int:
    return int(t.timestamp())


def major(minor: int) -> Decimal:
    return Decimal(minor) / 100


def base(app: str, action: str, number: int = 1) -> Any:
    """A copy of a fixture's response."""
    path = FIXTURES_DIR / app / action / f"{number}.json"
    return copy.deepcopy(json.loads(path.read_text())["response"])


GENERATORS: dict[str, Callable[[World], Payload]] = {}


def payload(action: str):
    def register(function):
        GENERATORS[action] = function
        return function

    return register


PEOPLE = [
    ("Noor", "Haddad", "Brightwell", "brightwell"),
    ("Priya", "Raman", "Tidewell", "tidewell"),
    ("Tomas", "Eriksen", "Fennick Logistics", "fennick"),
    ("Ines", "Carvalho", "Marlowe Foods", "marlowefoods"),
    ("Kwame", "Asante", "Lumen Studio", "lumenstudio"),
    ("Yuki", "Tanabe", "Northfield Labs", "northfield"),
    ("Elena", "Petrova", "Cobalt Travel", "cobalttravel"),
    ("Oscar", "Lindqvist", "Pinegrove", "pinegrove"),
    ("Amara", "Diallo", "Saltmarsh Press", "saltmarsh"),
    ("Rafael", "Ortega", "Copperline", "copperline"),
]


def email(person) -> str:
    return f"{person[0]}.{person[1]}@{person[3]}.example".lower()


def full_name(person) -> str:
    return f"{person[0]} {person[1]}"


def busy_ranges(w: World, start: datetime, end: datetime, overnight: bool) -> list[tuple]:
    """Busy times that don't touch, in order, between start and end."""
    found, day = [], start.astimezone(w.tz).date()
    while day <= end.astimezone(w.tz).date():
        cursor = w.at(day, 9)
        for _ in range(w.rng.randint(1, 3)):
            begin = cursor + QUARTER * w.rng.randint(1, 9)
            finish = begin + QUARTER * w.rng.randint(2, 8)
            if begin >= start and finish <= min(end, w.at(day, 18)):
                found.append((begin, finish))
            cursor = finish
        day += timedelta(days=1)
    if overnight:
        night = w.at(
            start.astimezone(w.tz).date() + timedelta(days=1), 21
        ) + QUARTER * w.rng.randint(0, 8)
        finish = night + QUARTER * w.rng.randint(40, 54)
        if finish < end:
            found = [r for r in found if r[1] < night or r[0] > finish] + [(night, finish)]
    return sorted(found)


def free_times(w: World, start: datetime, end: datetime, busy: list[tuple]) -> tuple[list, list]:
    """Quarter hours in the working day that are free for half an hour, and
    ones that are not: inside a busy time, or after the period checked."""
    good, bad = [], []
    t = start.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    while t < end + timedelta(days=1):
        if 8 <= t.astimezone(w.tz).hour < 18:
            if t >= end or any(a <= t < b for a, b in busy):
                bad.append(t)
            elif t + 2 * QUARTER <= end and all(t + 2 * QUARTER <= a or t >= b for a, b in busy):
                good.append(t)
        t += QUARTER
    return good, bad
