from datetime import timedelta

from jevfmt.formats.rules import Context, Implied, RangeField, Rules, Span, parse, parse_date


def gaps(start, end, busy: list[Span]) -> list[Span]:
    """The parts of a period that no busy time covers."""
    free, cursor = [], start
    for b in sorted(busy, key=lambda b: b.start):
        if b.start > cursor:
            free.append(Span(cursor, b.start))
        cursor = max(cursor, b.end)
    if cursor < end:
        free.append(Span(cursor, end))
    return free


def free_busy(r, ctx: Context) -> Implied:
    start, end = parse(r["timeMin"]), parse(r["timeMax"])
    facts: Implied = [("period checked starts", start), ("period checked ends", end)]
    for calendar in r["calendars"].values():
        busy = [Span(parse(b["start"]), parse(b["end"])) for b in calendar["busy"]]
        facts.append(("free", gaps(start, end, busy) or "no free time in the period"))
    return facts


def event_facts(e) -> Implied:
    facts: Implied = []
    if "date" in e["start"]:
        last = parse_date(e["end"]["date"]) - timedelta(days=1)
        facts.append(("last day", last))
    elif "dateTime" in e["start"]:
        length = parse(e["end"]["dateTime"]) - parse(e["start"]["dateTime"])
        facts.append(("lasts", f"{int(length.total_seconds() // 60)} minutes"))
    if e.get("hangoutLink"):
        facts.append(("held on", "Google Meet"))
    return facts


def get_event(r, ctx: Context) -> Implied:
    return event_facts(r)


def list_events(r, ctx: Context) -> Implied:
    facts: Implied = [("number of events listed", len(r["items"]))]
    for e in r["items"]:
        facts += [(f"{e.get('summary', 'event')}, {k}", v) for k, v in event_facts(e)]
    if r.get("nextPageToken"):
        facts.append(("list", "cut off, there are more events"))
    return facts


RULES = Rules(
    noise=frozenset(
        "kind etag id iCalUID htmlLink created updated sequence creator organizer reminders "
        "eventType nextSyncToken nextPageToken accessRole defaultReminders conferenceData self "
        "calendarId".split()
    ),
    ranges=(
        RangeField("busy", "start", "end"),
        RangeField("", "start.dateTime", "end.dateTime"),
        RangeField("", "start.date", "end.date"),
    ),
    is_error=lambda r: "error" in r,
    implied={
        "GOOGLE_CALENDAR_QUERY_FREE_BUSY": free_busy,
        "GOOGLE_CALENDAR_LIST_EVENTS": list_events,
        "GOOGLE_CALENDAR_GET_EVENT": get_event,
    },
)
