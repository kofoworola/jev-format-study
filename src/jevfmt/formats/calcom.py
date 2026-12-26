from datetime import UTC, datetime, time, timedelta

from jevfmt.formats.rules import Context, Implied, RangeField, Rules, parse


def when(value) -> datetime | None:
    """The moment that a string gives, or None if it doesn't give one."""
    try:
        t = parse(value)
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else None


def limit(value, clock: time) -> datetime | None:
    """A bound of the period searched. It is in UTC, and a date alone means
    its first second as the start and its last second as the end."""
    try:
        t = parse(value)
    except (TypeError, ValueError):
        return None
    if len(value) == 10:
        t = datetime.combine(t.date(), clock)
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def slots(r, ctx: Context) -> Implied:
    found = [s for day in r["data"].values() for s in day]
    # A slot is its start time or, with format=range, an object.
    starts = [when(s.get("start") if isinstance(s, dict) else s) for s in found]
    facts: Implied = [("number of bookable slots listed", len(found))]
    start = limit(ctx.args.get("start"), time(0))
    end = limit(ctx.args.get("end"), time(23, 59, 59))
    if start and end:
        facts += [("period checked starts", start), ("period checked ends", end)]
        if all(starts):
            # Only days whose noon was in the period: less than that says little.
            taken = {s.astimezone(ctx.now.tzinfo).date() for s in starts}
            day, empty = start.astimezone(ctx.now.tzinfo).date(), []
            while (noon := datetime.combine(day, time(12), ctx.now.tzinfo)) <= end:
                if noon >= start and day not in taken:
                    empty.append(day)
                day += timedelta(days=1)
            if found and len(empty) <= 14:
                facts += [("day with no bookable slots", d) for d in empty]
    if found:
        facts.append(("any other start time in the period checked", "not bookable"))
    else:
        facts.append(("bookable times", "none in the period checked"))
    return facts


def booking_facts(b, listed: list, ctx: Context) -> Implied:
    said = {
        "accepted": "confirmed",
        "pending": "not confirmed yet, waiting for approval",
        "cancelled": "cancelled, not going ahead",
        "rejected": "declined, not going ahead",
    }
    start, end = when(b["start"]), when(b["end"])
    text = said.get(b["status"], b["status"])
    if b["status"] in ("accepted", "pending") and start and end:
        if end <= ctx.now:
            text += ", its time has passed"
        elif start <= ctx.now:
            text += ", its time is now"
        else:
            text += ", still to come"
    facts: Implied = [("booking", text)]
    if start and end:
        facts.append(("lasts", f"{int((end - start).total_seconds() // 60)} minutes"))
    if b.get("rescheduledToUid"):
        new = next((o for o in listed if o["uid"] == b["rescheduledToUid"]), None)
        facts.append(("rescheduled", "yes, replaced by a new booking"))
        if new and when(new["start"]):
            facts.append(("new booking starts", when(new["start"])))
    if b.get("rescheduledFromUid"):
        facts.append(("made by", "rescheduling an earlier booking"))
    if b.get("recurringBookingUid"):
        facts.append(("repeats", "yes, one of a recurring series"))
    if b.get("absentHost"):
        facts.append(("no-show", "the host was marked absent"))
    for a in b["attendees"]:
        if a.get("absent"):
            facts.append(("no-show", f"{a['name']} was marked absent"))
    return facts


def several(bookings: list, ctx: Context) -> Implied:
    facts: Implied = [("number of bookings listed", len(bookings))]
    coming = [when(b["start"]) for b in bookings if b["status"] == "accepted"]
    coming = [t for t in coming if t and t > ctx.now]
    if coming:
        facts.append(("next confirmed booking listed starts", min(coming)))
    for n, b in enumerate(bookings, 1):
        facts += [(f"booking {n}, {k}", v) for k, v in booking_facts(b, bookings, ctx)]
    return facts


def list_bookings(r, ctx: Context) -> Implied:
    facts = several(r["data"], ctx)
    if r["pagination"]["hasNextPage"]:
        facts.append(("list", "cut off, there are more bookings"))
    if r["pagination"]["hasPreviousPage"]:
        facts.append(("list", "the pages before this one are left out"))
    return facts


def get_booking(r, ctx: Context) -> Implied:
    # The uid of a recurring booking returns every booking in the series.
    if isinstance(r["data"], list):
        return several(r["data"], ctx)
    return booking_facts(r["data"], [], ctx)


RULES = Rules(
    # displayEmail is a tidied copy of email.
    noise=frozenset(
        "id uid eventTypeId icsUid seatUid recurringBookingUid rescheduledFromUid "
        "rescheduledToUid displayEmail hosts.username attendees.language pagination.returnedItems "
        "pagination.itemsPerPage pagination.currentPage pagination.totalPages".split()
    ),
    # Bookings only. A slot can be booked at its start and at no time inside it,
    # so slots with an end aren't ranges to list times from.
    ranges=(RangeField("data", "start", "end"),),
    is_error=lambda r: isinstance(r, dict) and (r.get("status") == "error" or bool(r.get("error"))),
    implied={
        "CALCOM_LIST_SLOTS": slots,
        "CALCOM_LIST_BOOKINGS": list_bookings,
        "CALCOM_GET_BOOKING": get_booking,
    },
)
