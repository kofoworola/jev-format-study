# ruff: noqa: E501
"""The code baseline: checks the dates and times in a draft against the raw
result, without a model.

It knows only general rules, and shares no code with the validators that built
the labels. It passes any draft in which it finds nothing to object to.
"""

import re
from datetime import UTC, date, datetime, timedelta
from typing import Any

MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}  # fmt: skip
DAYS = "mon tue wed thu fri sat sun".split()
CLAIM = re.compile(
    r"\b(?P<wday>mon|tue|wed|thu|fri|sat|sun)[a-z]* (?P<day>\d{1,2}) "
    r"(?P<month>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?: (?P<year>\d{4}))?"
    r"(?:(?:, | at )(?P<hour>\d{1,2}):(?P<minute>\d\d)(?: (?P<half>am|pm))?)?",
    re.IGNORECASE,
)


def moments(node: Any, tz) -> tuple[set[datetime], set[date]]:
    """Every time and date written anywhere in a result."""
    times, dates = set(), set()
    stack = [node]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            stack += v.values()
        elif isinstance(v, list):
            stack += v
        elif isinstance(v, int) and not isinstance(v, bool) and 1.4e9 < v < 2.6e9:
            times.add(datetime.fromtimestamp(v, UTC))
        elif isinstance(v, str) and re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d", v):
            times.add(datetime.fromisoformat(v))
        elif isinstance(v, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", v):
            dates.add(date.fromisoformat(v))
    times = {t.astimezone(tz).replace(second=0, microsecond=0) for t in times}
    return times, dates


def busy_period(args: dict, response: Any):
    """(start, end, busy ranges) if the result is a list of busy times."""
    if not isinstance(response, dict):
        return None
    if "calendars" in response:
        rows = [b for c in response["calendars"].values() for b in c["busy"]]
        found = [(b["start"], b["end"]) for b in rows]
        bounds = response["timeMin"], response["timeMax"]
    elif "collection" in response and {"start_time", "end_time"} <= args.keys():
        rows = response["collection"]
        if any("end_time" not in b for b in rows) or "event_type" in args:
            return None
        found = [(b["start_time"], b["end_time"]) for b in rows]
        bounds = args["start_time"], args["end_time"]
    else:
        return None
    parse = datetime.fromisoformat
    return parse(bounds[0]), parse(bounds[1]), [(parse(a), parse(b)) for a, b in found]


def flags(draft: str, args: dict, response: Any, now: datetime) -> list[str]:
    """What is wrong with the dates and times in a draft."""
    times, dates = moments(response, now.tzinfo)
    period, found = busy_period(args, response), []
    for m in CLAIM.finditer(draft):
        day, month = int(m["day"]), MONTHS[m["month"].lower()]
        year = int(m["year"] or now.year)
        try:
            claimed = date(year, month, day)
        except ValueError:
            found.append(f"no such date: {m[0]}")
            continue
        if DAYS[claimed.weekday()] != m["wday"].lower():
            found.append(f"wrong weekday: {m[0]}")
            continue
        if m["hour"] is None:
            days = dates | {d - timedelta(days=1) for d in dates} | {t.date() for t in times}
            if claimed not in days:
                found.append(f"date not in the result: {m[0]}")
            continue
        hour = (
            int(m["hour"]) % 12 + 12 * (m["half"].lower() == "pm") if m["half"] else int(m["hour"])
        )
        t = datetime(year, month, day, hour, int(m["minute"]), tzinfo=now.tzinfo)
        if t in times:
            continue
        if period and period[0] <= t < period[1] and not any(a <= t < b for a, b in period[2]):
            continue
        found.append(f"time not in the result: {m[0]}")
    return found
