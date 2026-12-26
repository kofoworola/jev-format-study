"""Checks, from the raw payload alone, whether a stated value is supported.

This is written separately from the payload generators, so that a mistake in a
generator's facts shows up here instead of becoming a wrong label.
"""

import json
import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

ISO = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d")
DAY = re.compile(r"^\d{4}-\d\d-\d\d$")
HALF_HOUR = timedelta(minutes=30)


def leaves(node: Any, key: str = ""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from leaves(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from leaves(v, key)
    else:
        yield key, node


class Evidence:
    """The values in a payload, by kind."""

    def __init__(self, args: dict, response: Any, tz: ZoneInfo):
        self.args, self.response, self.tz = args, response, tz
        self.text = json.dumps(response, ensure_ascii=False).lower()
        self.times: set[datetime] = set()
        self.dates: set[date] = set()
        self.numbers: set[Decimal] = set()
        self.clocks: set[str] = set()
        for _, v in leaves(response):
            if isinstance(v, bool) or v is None:
                continue
            if isinstance(v, int | float):
                self.numbers.add(Decimal(str(v)))
                if isinstance(v, int) and 1_500_000_000 < v < 2_500_000_000:
                    self.add_time(datetime.fromtimestamp(v, UTC))
            elif ISO.match(v):
                self.add_time(datetime.fromisoformat(v))
            elif DAY.match(v):
                self.dates.add(date.fromisoformat(v))
            elif re.match(r"^\d\d:\d\d$", v):
                self.clocks.add(v)
            elif re.match(r"^-?\d+(\.\d+)?$", v):
                self.numbers.add(Decimal(v))
        self.numbers |= {Decimal(len(v)) for v in self.lists(response)}
        if isinstance(response, dict) and isinstance(response.get("data"), dict):
            by_day = response["data"].values()  # Cal.com lists its slots under each day.
            if all(isinstance(v, list) for v in by_day):
                self.numbers.add(Decimal(sum(len(v) for v in by_day)))

    def lists(self, node: Any):
        if isinstance(node, dict):
            for v in node.values():
                yield from self.lists(v)
        elif isinstance(node, list):
            yield node
            for v in node:
                yield from self.lists(v)

    def add_time(self, t: datetime) -> None:
        local = t.astimezone(self.tz).replace(second=0, microsecond=0)
        self.times.add(local)
        self.clocks.add(f"{local:%H:%M}")

    # --- free and busy times, worked out from the response

    def busy(self) -> tuple[datetime, datetime, list] | None:
        r = self.response
        if "calendars" in r:
            rows = next(iter(r["calendars"].values()))["busy"]
            pairs = [(x["start"], x["end"]) for x in rows]
            start, end = r["timeMin"], r["timeMax"]
        elif "end_time" in self.args and r.get("collection") is not None:
            pairs = [(x["start_time"], x["end_time"]) for x in r["collection"]]
            start, end = self.args["start_time"], self.args["end_time"]
        else:
            return None
        parse = datetime.fromisoformat
        return parse(start), parse(end), [(parse(a), parse(b)) for a, b in pairs]

    def is_free(self, t: datetime, length: timedelta = timedelta(minutes=1)) -> bool:
        found = self.busy()
        assert found is not None
        start, end, busy = found
        return start <= t and t + length <= end and all(t + length <= a or t >= b for a, b in busy)

    # --- the question itself

    def supports(self, kind: str, value: Any, how: str) -> bool:
        """Whether the payload backs value. For statuses this can't tell, so
        it isn't asked: their wrong values are listed by hand."""
        match kind, how:
            case "datetime", "free":
                return self.is_free(value, HALF_HOUR)
            case "datetime", _:
                return value.astimezone(self.tz).replace(second=0, microsecond=0) in self.times
            case "date", "last_day":
                return value + timedelta(days=1) in self.dates
            case "date", _:
                return value in self.dates | {t.date() for t in self.times}
            case "time", _:
                return f"{value.astimezone(self.tz):%H:%M}" in self.clocks
            case "money", _:
                return bool({value, value * 100} & self.numbers)
            case "minutes" | "count", _:
                return Decimal(value) in self.numbers
            case "percent", _:
                return Decimal(value) / 100 in self.numbers
            case "bytes", _:
                return Decimal(value) * 1_000_000 in self.numbers
            case "text", _:
                return str(value).lower() in self.text
        raise ValueError(f"can't check {kind}")
