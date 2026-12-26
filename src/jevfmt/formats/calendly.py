from jevfmt.formats.google_calendar import gaps
from jevfmt.formats.rules import Context, Implied, RangeField, Rules, Span, parse, parse_date


def available(r, ctx: Context) -> Implied:
    return [("number of bookable times", len(r["collection"])), ("other times", "not bookable")]


def busy_times(r, ctx: Context) -> Implied:
    start, end = parse(ctx.args["start_time"]), parse(ctx.args["end_time"])
    busy = [Span(parse(b["start_time"]), parse(b["end_time"])) for b in r["collection"]]
    free = gaps(start, end, busy) or "no free time in the period"
    return [("period checked starts", start), ("period checked ends", end), ("free", free)]


def scheduled(r, ctx: Context) -> Implied:
    facts: Implied = [("number of events listed", len(r["collection"]))]
    for e in r["collection"]:
        going = "going ahead" if e["status"] == "active" else "cancelled, not going ahead"
        length = parse(e["end_time"]) - parse(e["start_time"])
        facts.append((e["name"], f"{going}, lasts {int(length.total_seconds() // 60)} minutes"))
    if r["pagination"].get("next_page"):
        facts.append(("list", "cut off, there are more events"))
    return facts


def schedules(r, ctx: Context) -> Implied:
    facts: Implied = []
    for s in r["collection"]:
        off = [x["wday"] for x in s["rules"] if x["type"] == "wday" and not x["intervals"]]
        facts.append((f"{s['name']}, days off each week", off or "none"))
        facts += [
            (f"{s['name']}, not available on", parse_date(x["date"]))
            for x in s["rules"]
            if x["type"] == "date" and not x["intervals"]
        ]
    return facts


RULES = Rules(
    noise=frozenset(
        "uri event_type event_memberships event_guests calendar_event external_id created_at "
        "updated_at scheduling_url user invitees_remaining next_page_token "
        "previous_page_token next_page previous_page join_url canceler_type".split()
    )
    - {"created_at"}
    | {"collection.created_at"},
    ranges=(RangeField("collection", "start_time", "end_time"),),
    is_error=lambda r: "collection" not in r,
    implied={
        "CALENDLY_LIST_AVAILABLE_TIMES": available,
        "CALENDLY_LIST_BUSY_TIMES": busy_times,
        "CALENDLY_LIST_SCHEDULED_EVENTS": scheduled,
        "CALENDLY_LIST_AVAILABILITY_SCHEDULES": schedules,
    },
)
