"""Turns an action result into text, in any of the 64 formats.

A format is a set of the six properties in PROPERTIES. The empty set is the
raw JSON that agent frameworks pass on today.
"""

import itertools
import json
import re
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from jevfmt.formats.rules import Context, Implied, Money, MoneyField, Rules, Span

PROPERTIES = ("clean", "lines", "readable", "split", "implied", "times")
FORMATS: tuple[frozenset[str], ...] = tuple(
    frozenset(p for p, on in zip(PROPERTIES, bits, strict=True) if on)
    for bits in itertools.product((False, True), repeat=len(PROPERTIES))
)
# The three things that "readable" does, each on its own in raw JSON. They are
# not among the 64 formats; they show where the effect of "readable" comes from.
PARTS = ("weekday", "local", "money")
RAW, FULL = frozenset(), frozenset(PROPERTIES)
# The formats that every model is compared on: raw, each property alone, all.
COMPARED = (RAW, *(frozenset({p}) for p in PROPERTIES), FULL)
ABLATION = tuple(frozenset({p}) for p in PARTS)

WRAPPERS = ("none", "envelope", "mcp")
SYMBOLS = {"GBP": "£", "EUR": "€", "USD": "$"}
ISO_TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:?\d\d)$")
ISO_DATE = re.compile(r"^\d{4}-\d\d-\d\d$")
STEP = timedelta(minutes=15)
LONG = timedelta(hours=6)  # Longer ranges are listed from 08:00 to 18:00 only.


def name(fmt: frozenset[str]) -> str:
    return "+".join(p for p in (*PROPERTIES, *PARTS) if p in fmt) or "raw"


def by_name(text: str) -> frozenset[str]:
    found = frozenset() if text == "raw" else frozenset(text.split("+"))
    if not found <= FULL | set(PARTS):
        raise ValueError(f"unknown format {text!r}")
    return found


def day_text(d: date) -> str:
    return f"{d:%A} {d.day} {d:%B %Y}"


def wrap(response: Any, wrapper: str, failed: bool) -> Any:
    if wrapper == "envelope":
        return {
            "data": {} if failed else response,
            "error": json.dumps(response) if failed else None,
            "successful": not failed,
        }
    if wrapper == "mcp":
        text = json.dumps(response, ensure_ascii=False)
        return {"content": [{"type": "text", "text": text}], "isError": failed}
    return response


def matches(path: tuple[str, ...], pattern: str) -> bool:
    keys = tuple(pattern.split("."))
    return path[-len(keys) :] == keys


def dig(node: Any, dotted: str) -> Any:
    for key in dotted.split("."):
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


class Formatter:
    def __init__(self, rules: Rules, tz: ZoneInfo, fmt: frozenset[str]):
        self.rules, self.tz, self.fmt = rules, tz, fmt

    # --- single values

    def moment(self, t: datetime) -> str:
        if "readable" in self.fmt:
            t = t.astimezone(self.tz)
            return f"{day_text(t.date())}, {t:%H:%M}"
        return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    def day(self, d: date) -> str:
        return day_text(d) if "readable" in self.fmt else d.isoformat()

    def amount(self, m: Money) -> str:
        if "readable" in self.fmt and m.currency.upper() in SYMBOLS:
            return f"{SYMBOLS[m.currency.upper()]}{m.amount:,.2f}"
        return f"{m.amount} {m.currency}"

    def between(self, start: str, end: str, s: datetime, e: datetime) -> str:
        """A range on one line. start and end are the values as they'd be
        shown on their own."""
        a, b = s.astimezone(self.tz), e.astimezone(self.tz)
        if "readable" in self.fmt:
            if a.date() == b.date():
                return f"{start} to {b:%H:%M}"
            if b == self.midnight(a.date() + timedelta(days=1)):
                whole = a == self.midnight(a.date())
                return f"{day_text(a.date())}, all day" if whole else f"{start} to 24:00"
        return f"{start} to {end}"

    def midnight(self, d: date) -> datetime:
        return datetime.combine(d, time(0), self.tz)

    # --- ranges

    def parts(self, span: Span) -> list[Span]:
        """The range, cut at midnight if this format splits ranges by day."""
        if "split" not in self.fmt:
            return [span]
        found, start = [], span.start
        while start < span.end:
            next_day = self.midnight(start.astimezone(self.tz).date() + timedelta(days=1))
            found.append(Span(start, min(next_day, span.end)))
            start = next_day
        return found or [span]

    def listed(self, span: Span) -> list[str]:
        """The range as single times, a quarter of an hour apart."""
        t, found = span.start.astimezone(UTC), []
        t += (STEP - timedelta(minutes=t.minute % 15, seconds=t.second)) % STEP
        while t < span.end:
            if span.end - span.start <= LONG or 8 <= t.astimezone(self.tz).hour < 18:
                found.append(self.moment(t))
            t += STEP
        return found

    def span(self, span: Span) -> Any:
        """A range that the implied facts give."""
        found = []
        for part in self.parts(span):
            start, end = self.moment(part.start), self.moment(part.end)
            if "lines" in self.fmt:
                row: Any = self.between(start, end, part.start, part.end)
                if "times" in self.fmt:
                    row += self.listed_text(part)
            else:
                row = {"start": start, "end": end}
                if "times" in self.fmt:
                    row["times"] = self.listed(part)
            found.append(row)
        return found if len(found) > 1 else found[0]

    def listed_text(self, span: Span) -> str:
        times = self.listed(span)
        if not times:
            return ""
        if "readable" in self.fmt:  # The day is said once, not at every time.
            by_day: dict[str, list[str]] = {}
            for t in times:
                day, _, clock = t.rpartition(", ")
                by_day.setdefault(day, []).append(clock)
            if len(by_day) == 1:
                return f" (times: {', '.join(*by_day.values())})"
            return f" (times: {'; '.join(f'{d}: {", ".join(c)}' for d, c in by_day.items())})"
        return f" (times: {', '.join(times)})"

    # --- the response

    def value(self, node: Any, path: tuple[str, ...], above: tuple[dict, ...]) -> Any:
        if isinstance(node, dict):
            return self.record(node, path, (*above, node))
        if isinstance(node, list):
            return [self.value(v, path, above) for v in node]
        if node is None or isinstance(node, bool):
            return node
        if "readable" not in self.fmt:
            return self.part(node, path, above) if self.fmt & set(PARTS) else node
        for pattern, rule in self.rules.money.items():
            if matches(path, pattern):
                return self.amount(self.money(node, rule, above))
        if isinstance(node, int) and any(matches(path, p) for p in self.rules.unix_times):
            return self.moment(datetime.fromtimestamp(node, UTC))
        if isinstance(node, str) and ISO_TIME.match(node):
            return self.moment(datetime.fromisoformat(node))
        if isinstance(node, str) and ISO_DATE.match(node):
            return self.day(date.fromisoformat(node))
        return node

    def part(self, node: Any, path: tuple[str, ...], above: tuple[dict, ...]) -> Any:
        """A value with only one part of "readable" applied to it."""
        for pattern, rule in self.rules.money.items():
            if matches(path, pattern):
                m = self.money(node, rule, above)
                if "money" in self.fmt and m.currency in SYMBOLS:
                    return f"{SYMBOLS[m.currency]}{m.amount:,.2f}"
                return node
        t: datetime | None = None
        if isinstance(node, int) and any(matches(path, p) for p in self.rules.unix_times):
            t = datetime.fromtimestamp(node, UTC)
        elif isinstance(node, str) and ISO_TIME.match(node):
            t = datetime.fromisoformat(node)
        elif isinstance(node, str) and ISO_DATE.match(node) and "weekday" in self.fmt:
            return f"{node} ({date.fromisoformat(node):%A})"
        if t is None:
            return node
        t = t.astimezone(self.tz)
        if "local" in self.fmt:
            return t.isoformat(timespec="seconds")
        return f"{node} ({t:%A})" if "weekday" in self.fmt else node

    def money(self, node: Any, rule: MoneyField, above: tuple[dict, ...]) -> Money:
        currency = rule.currency
        if currency.startswith("@"):
            key = currency[1:]
            currency = next((d[key] for d in reversed(above) if isinstance(d.get(key), str)), "")
        amount = Decimal(str(node))
        return Money(amount / 100 if rule.minor else amount, currency.upper())

    def record(self, node: dict, path: tuple[str, ...], above: tuple[dict, ...]) -> dict:
        out, replaced = {}, {}
        for r in self.rules.ranges:
            if r.parent and not matches(path, r.parent):
                continue
            start, end = dig(node, r.start), dig(node, r.end)
            if isinstance(start, str) and isinstance(end, str):
                replaced = self.range_keys(r.start, r.end, start, end)
                break
        for key, child in node.items():
            here = (*path, key)
            if "clean" in self.fmt and (
                child is None or any(matches(here, p) for p in self.rules.noise)
            ):
                continue
            if key in replaced:
                if replaced[key] is not None:
                    out.update(replaced[key])
                continue
            out[key] = self.value(child, here, above)
        return out

    def range_keys(self, start_key: str, end_key: str, start: str, end: str) -> dict:
        """What stands in for the two keys of a range: {key: fields to put
        there}, with None for a key that disappears. Empty means no change."""
        first, last = start_key.split(".")[0], end_key.split(".")[0]
        if ISO_DATE.match(start) and ISO_DATE.match(end):
            days = (date.fromisoformat(end) - date.fromisoformat(start)).days
            if "split" not in self.fmt or days < 1:
                return {}
            each = [self.day(date.fromisoformat(start) + timedelta(days=i)) for i in range(days)]
            return {first: {"days": each}, last: None}
        if not (ISO_TIME.match(start) and ISO_TIME.match(end)):
            return {}
        span = Span(datetime.fromisoformat(start), datetime.fromisoformat(end))
        parts = self.parts(span)
        if len(parts) == 1 and "times" not in self.fmt and "lines" not in self.fmt:
            return {}

        def shown(t: datetime) -> str:
            # An unchanged end keeps the provider's own spelling.
            for original, moment in ((start, span.start), (end, span.end)):
                if t == moment and "readable" not in self.fmt:
                    return original
            return self.moment(t)

        if "lines" in self.fmt:
            rows: list[Any] = [
                self.between(shown(p.start), shown(p.end), p.start, p.end)
                + (self.listed_text(p) if "times" in self.fmt else "")
                for p in parts
            ]
        else:
            rows = [
                {"start": shown(p.start), "end": shown(p.end)}
                | ({"times": self.listed(p)} if "times" in self.fmt else {})
                for p in parts
            ]
        return {first: {"time": rows if len(rows) > 1 else rows[0]}, last: None}

    def fact(self, value: Any) -> Any:
        if isinstance(value, list | tuple):
            found = []
            for v in value:
                shown = self.fact(v)
                found.extend(shown if isinstance(v, Span) and isinstance(shown, list) else [shown])
            return found
        if isinstance(value, Span):
            return self.span(value)
        if isinstance(value, datetime):
            return self.moment(value)
        if isinstance(value, date):
            return self.day(value)
        if isinstance(value, Money):
            return self.amount(value)
        return value


def words(key: str) -> str:
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", key.strip("_")).replace("_", " ")
    return text.replace("-", " ").lower() if not text.isupper() else text


def scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    return "none" if value is None else str(value).replace("\n", " ")


def lines(node: Any, label: str = "") -> list[str]:
    """One line for each object: its own values, then its nested objects."""
    if isinstance(node, list):
        if not node:
            return [f"- {label or 'result'}: none"]
        if not any(isinstance(v, dict | list) for v in node):
            if any(len(str(v)) > 40 for v in node):
                return [f"- {label or 'result'}: {scalar(v)}" for v in node]
            return [f"- {label or 'result'}: {', '.join(scalar(v) for v in node)}"]
        many = len(node) > 1
        return [
            row
            for i, v in enumerate(node, 1)
            for row in lines(v, f"{label or 'result'} {i}" if many else label)
        ]
    if not isinstance(node, dict):
        return [f"- {label or 'result'}: {scalar(node)}"]
    own = [f"{words(k)}: {scalar(v)}" for k, v in node.items() if not isinstance(v, dict | list)]
    rows = []
    if own:
        rows.append(f"- {label}: {'; '.join(own)}" if label else f"- {'; '.join(own)}")
    for k, v in node.items():
        if isinstance(v, dict | list):
            rows += lines(v, f"{label} {words(k)}".strip())
    return rows


def derived(facts: Implied, f: Formatter, as_lines: bool) -> str:
    """The implied facts. Facts that share a label are listed together."""
    grouped: dict[str, list[Any]] = {}
    for label, value in facts:
        shown = f.fact(value)
        grouped.setdefault(label, []).extend(shown if isinstance(shown, list) else [shown])
    if as_lines:
        return "\n".join(f"- {k}: {scalar(v)}" for k, vs in grouped.items() for v in vs)
    out = {k: vs[0] if len(vs) == 1 else vs for k, vs in grouped.items()}
    return json.dumps(out, ensure_ascii=False)


def render(
    action: str,
    args: dict,
    response: Any,
    wrapper: str,
    now: datetime,
    rules: Rules,
    fmt: frozenset[str],
) -> str:
    """The action result, as the decision model reads it."""
    tz = now.tzinfo
    assert isinstance(tz, ZoneInfo)
    f = Formatter(rules, tz, fmt)
    failed = rules.is_error(response)
    shown_args = Formatter(rules, tz, fmt & {"readable", "lines", *PARTS}).value(args, (), (args,))
    body = f.value(response, (), ())
    if "clean" not in fmt:
        if "lines" in fmt and wrapper == "mcp":
            body = {"content": [{"type": "text", "text": body}], "isError": failed}
        elif "lines" in fmt and wrapper == "envelope" and failed:
            body = {"data": {}, "error": body, "successful": False}
        else:
            body = wrap(body, wrapper, failed)
    if "lines" in fmt:
        asked = "; ".join(row.removeprefix("- ") for row in lines(shown_args))
        text = f"{action} ran with {asked}. It returned:\n" + "\n".join(lines(body))
    else:
        dumped = json.dumps(shown_args, ensure_ascii=False)
        text = f"{action} {dumped} returned:\n{json.dumps(body, ensure_ascii=False)}"
    if "implied" in fmt:
        if failed:
            facts = [("outcome", "The action failed, so it says nothing about the question")]
        else:
            found = rules.implied.get(action)
            facts = found(response, Context(args, now)) if found else []
        if facts:
            text += "\nWorked out from the result:\n" + derived(facts, f, "lines" in fmt)
    return text


def state(ask: str, shown: str, draft: str, now: datetime) -> str:
    """The whole text that the decision model reads. The current time and the
    time zone are the same in every format."""
    zone = now.tzinfo
    hours = int(now.utcoffset().total_seconds() // 3600)
    return (
        f"It is now {day_text(now.date())}, {now:%H:%M} ({zone}, UTC+{hours}). "
        f"Times in the draft reply are {zone} time.\n"
        f"Customer: {ask}\n"
        f"What the draft reply is written from:\n{shown}\n"
        f"Draft reply: {draft}"
    )
