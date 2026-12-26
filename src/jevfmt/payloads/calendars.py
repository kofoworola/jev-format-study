"""Payloads for calendars and booking tools."""

from datetime import timedelta

from jevfmt.payloads.core import (
    PEOPLE,
    QUARTER,
    Fact,
    Payload,
    World,
    base,
    busy_ranges,
    email,
    free_times,
    full_name,
    offset,
    payload,
    z,
    zms,
    zus,
)

TEAM = "team@harbourpine.example"
TITLES = [
    "Onboarding call",
    "Quarterly review",
    "Product demo",
    "Contract walkthrough",
    "Training session",
    "Kick-off meeting",
    "Data migration planning",
    "Support check-in",
]
PLACES = ["12 Quay Street, Bristol", "4 Mill Row, Leeds", "The Foundry, Room 3", "Pier House, Hull"]
ASK_FREE = [
    "Hi, when is your team free for a call in the next few days?",
    "Could we set up a call this week? What times do you have?",
    "I'd like to talk to someone on your team soon. When works?",
    "Do you have any time for a quick call over the next couple of days?",
]


def free_facts(w: World, start, end, busy) -> list[Fact]:
    good, bad = free_times(w, start, end, busy)
    if not good:
        return [
            Fact(
                "status",
                "fully booked",
                "How the team's calendar looks for the whole period",
                "implied",
                wrong=["wide open", "mostly free"],
            )
        ]
    picks = sorted(w.rng.sample(good, min(2, len(good))))
    facts = [Fact("datetime", t, "A time when the team is free", "free", wrong=bad) for t in picks]
    if busy:
        begin, finish = w.pick(busy)
        facts.append(Fact("datetime", begin, "When one of the team's busy periods starts"))
        facts.append(Fact("datetime", finish, "When that same busy period ends"))
    return facts


def period(w: World):
    start = w.now.replace(second=0, microsecond=0)
    start -= timedelta(minutes=start.minute % 15)
    end = w.at((start + timedelta(days=w.rng.randint(2, 4))).astimezone(w.tz).date(), 18)
    return start, end


@payload("GOOGLE_CALENDAR_QUERY_FREE_BUSY")
def google_free_busy(w: World) -> Payload:
    start, end = period(w)
    busy = busy_ranges(w, start, end, w.rng.random() < 0.5)
    if w.edge == "empty":
        busy = []
    if w.edge == "long":
        busy = [(start, end)]  # The opposite extreme: one busy time that covers everything.
    args = {"timeMin": z(start), "timeMax": z(end), "items": [{"id": TEAM}]}
    response = {
        "kind": "calendar#freeBusy",
        "timeMin": zms(start),
        "timeMax": zms(end),
        "calendars": {TEAM: {"busy": [{"start": z(a), "end": z(b)} for a, b in busy]}},
    }
    return Payload(args, response, w.pick(ASK_FREE), free_facts(w, start, end, busy))


def google_event(w: World, person, title: str, all_day=False) -> tuple[dict, list[Fact]]:
    event = base("google_calendar", "GOOGLE_CALENDAR_GET_EVENT")
    for key in ("hangoutLink", "conferenceData", "attendees"):
        event.pop(key)
    eid = w.code(20).lower()
    event |= {
        "id": eid,
        "etag": f'"{w.digits(16)}"',
        "iCalUID": f"{eid}@google.com",
        "htmlLink": f"https://www.google.com/calendar/event?eid={w.code(28)}",
        "created": zms(w.stamp(-40, -12)),
        "updated": zms(w.stamp(-11, 0)),
        "sequence": w.rng.randint(0, 3),
    }
    if all_day:
        first = w.day(2, 20)
        last = first + timedelta(days=w.rng.randint(0, 4))
        event |= {
            "summary": title,
            "start": {"date": first.isoformat()},
            "end": {"date": (last + timedelta(days=1)).isoformat()},
        }
        facts = [
            Fact(
                "date",
                last,
                f"The last day of '{title}'",
                "last_day",
                wrong=[last + timedelta(days=1)],
            )
        ]
        if first != last:
            facts.insert(0, Fact("date", first, f"The first day of '{title}'"))
        facts.append(
            Fact(
                "text",
                title,
                "What the calendar entry is called",
                wrong=["Office move", "Stocktake", "Company retreat"],
            )
        )
        return event, facts
    late = w.rng.random() < 0.2
    start = w.when(1, 12, 21, 24) if late else w.when(1, 12, 9, 17)
    end = start + QUARTER * (w.rng.randint(10, 18) if late else w.rng.randint(2, 7))
    zone = w.pick(["Europe/London", "Europe/London", "America/New_York", "Europe/Berlin"])
    name = f"{title}: {full_name(person)} ({person[2]})"
    status = w.pick(["confirmed", "confirmed", "tentative"])
    reply = w.pick(["accepted", "accepted", "declined", "needsAction"])
    event |= {
        "summary": name,
        "status": status,
        "start": {"dateTime": offset(start, zone), "timeZone": zone},
        "end": {"dateTime": offset(end, zone), "timeZone": zone},
        "attendees": [
            {"email": email(person), "displayName": full_name(person), "responseStatus": reply},
            {"email": TEAM, "organizer": True, "self": True, "responseStatus": "accepted"},
        ],
    }
    facts = [
        Fact("datetime", start, f"When the {title.lower()} starts"),
        Fact("datetime", end, f"When the {title.lower()} ends"),
        Fact(
            "status",
            status,
            "Whether the event is firm",
            wrong=w.others(["confirmed", "tentative", "cancelled"], status),
        ),
    ]
    if w.rng.random() < 0.5:
        place = w.pick(PLACES)
        event["location"] = place
        facts.append(Fact("text", place, "Where it takes place", wrong=w.others(PLACES, place)))
    else:
        code = "-".join(w.code(n).lower() for n in (3, 4, 3))
        event["hangoutLink"] = f"https://meet.google.com/{code}"
        facts.append(
            Fact(
                "text",
                "Google Meet",
                "How to join",
                "implied",
                wrong=["Zoom", "Microsoft Teams", "phone"],
            )
        )
    return event, facts


def ask_event(w: World, person, title: str) -> str:
    return w.pick(
        [
            f"Hi, this is {person[0]} from {person[2]}. When is our {title.lower()} again?",
            f"{person[0]} here from {person[2]}. Can you remind me about the {title.lower()}?",
            f"What are the details of our {title.lower()}? Thanks, {full_name(person)}",
        ]
    )


@payload("GOOGLE_CALENDAR_LIST_EVENTS")
def google_events(w: World) -> Payload:
    response = base("google_calendar", "GOOGLE_CALENDAR_LIST_EVENTS")
    response |= {"etag": f'"{w.code(16)}"', "updated": zms(w.stamp(-3, 0)), "items": []}
    args = {
        "calendarId": TEAM,
        "timeMin": z(w.at(w.day(0, 0), 0)),
        "timeMax": z(w.at(w.day(28, 30), 0)),
        "singleEvents": True,
        "orderBy": "startTime",
    }
    person, title = w.pick(PEOPLE), w.pick(TITLES)
    closing = w.rng.random() < 0.4
    if closing:
        name = w.pick(["Office closed", "Annual shutdown", "Warehouse closed"])
        ask = w.pick(
            ["Which days are you closed this month?", "Are you shut at all in the next few weeks?"]
        )
        wanted, facts = google_event(w, person, name, all_day=True)
    else:
        ask = ask_event(w, person, title)
        wanted, facts = google_event(w, person, title)
    if w.edge == "empty":
        nothing = Fact(
            "status",
            "not in the calendar",
            "Whether an entry was found",
            "implied",
            wrong=["in the calendar", "booked in"],
        )
        return Payload(args, response, ask, [nothing])
    count = 24 if w.edge == "long" else w.rng.randint(1, 4)
    others = [p for p in PEOPLE if p != person]
    items = [
        google_event(w, w.pick(others), w.pick(w.others(TITLES, title)))[0] for _ in range(count)
    ]
    items.append(wanted)
    items.sort(key=lambda e: e["start"].get("dateTime") or e["start"]["date"])
    response["items"] = items
    if w.edge == "long":
        response.pop("nextSyncToken")
        response["nextPageToken"] = w.code(40)
    return Payload(args, response, ask, facts)


@payload("GOOGLE_CALENDAR_GET_EVENT")
def google_get_event(w: World) -> Payload:
    person, title = w.pick(PEOPLE), w.pick(TITLES)
    if w.rng.random() < 0.3:
        event, facts = google_event(
            w, person, w.pick(["Office closed", "Annual shutdown"]), all_day=True
        )
        ask = w.pick(["Until when are you closed?", "Which days is your office closed?"])
    else:
        event, facts = google_event(w, person, title)
        ask = ask_event(w, person, title)
    return Payload({"calendarId": TEAM, "eventId": event["id"]}, event, ask, facts)


# --- Calendly ---------------------------------------------------------------------

CALENDLY = "https://api.calendly.com"
USER = f"{CALENDLY}/users/GBGBDCAADAEDCRZ2"
TYPE = f"{CALENDLY}/event_types/HBQXDCAADAEDC4T2"


def slots(w: World, start, days: int, count: int) -> tuple[list, list]:
    """Bookable times, and times in the same days that aren't."""
    grid = [
        w.at((start + timedelta(days=d)).astimezone(w.tz).date(), h, m)
        for d in range(1, days + 1)
        for h in range(9, 18)
        for m in (0, 15, 30, 45)
    ]
    chosen = sorted(w.rng.sample(grid, count))
    return chosen, [t for t in grid if t not in chosen]


ASK_BOOK = [
    "Can I book an intro call with you this week?",
    "What times are open for a call?",
    "I'd like to book a slot. What have you got?",
]


def slot_facts(w: World, chosen, closed) -> list[Fact]:
    if not chosen:
        return [
            Fact(
                "status",
                "fully booked",
                "Whether any time can be booked",
                "implied",
                wrong=["open for bookings", "mostly free"],
            )
        ]
    picks = sorted(w.rng.sample(chosen, min(2, len(chosen))))
    facts = [Fact("datetime", t, "A time that can be booked", "slot", wrong=closed) for t in picks]
    return [*facts, Fact("count", len(chosen), "How many times can be booked in the period")]


@payload("CALENDLY_LIST_AVAILABLE_TIMES")
def calendly_available(w: World) -> Payload:
    days = w.rng.randint(2, 5)
    count = {"empty": 0, "long": 40}.get(w.edge, w.rng.randint(3, 9))
    chosen, closed = slots(w, w.now, max(days, 4) if count > 9 else days, count)
    link = f"https://calendly.com/harbour-pine/{w.pick(['intro-call', 'demo', 'support-call'])}"
    collection = [
        {
            "status": "available",
            "invitees_remaining": 1,
            "start_time": z(t),
            "scheduling_url": f"{link}/{z(t)}?month={z(t)[:7]}&date={z(t)[:10]}",
        }
        for t in chosen
    ]
    args = {
        "event_type": TYPE,
        "start_time": z(w.at(w.day(1, 1), 0)),
        "end_time": z(w.at(w.day(6, 6), 0)),
    }
    return Payload(
        args, {"collection": collection}, w.pick(ASK_BOOK), slot_facts(w, chosen, closed)
    )


@payload("CALENDLY_LIST_BUSY_TIMES")
def calendly_busy(w: World) -> Payload:
    start, end = period(w)
    busy = [] if w.edge == "empty" else busy_ranges(w, start, end, w.rng.random() < 0.5)
    collection = []
    for a, b in busy:
        row = {"type": "external", "start_time": zus(a), "end_time": zus(b)}
        if w.rng.random() < 0.3:
            row["type"] = "calendly"
            row["event"] = {"uri": f"{CALENDLY}/scheduled_events/{w.code(12).upper()}"}
        collection.append(row)
    args = {"user": USER, "start_time": z(start), "end_time": z(end)}
    return Payload(
        args, {"collection": collection}, w.pick(ASK_FREE), free_facts(w, start, end, busy)
    )


def calendly_event(w: World, person, name: str, active: bool) -> tuple[dict, list[Fact]]:
    event = base("calendly", "CALENDLY_LIST_SCHEDULED_EVENTS")["collection"][0 if active else 1]
    uuid = w.code(12).upper()
    start = w.when(1, 10, 9, 17)
    end = start + QUARTER * w.rng.randint(1, 5)
    cancelled = w.stamp(-4, 0)
    event |= {
        "uri": f"{CALENDLY}/scheduled_events/{uuid}",
        "name": name,
        "start_time": zus(start),
        "end_time": zus(end),
        "created_at": zus(w.stamp(-20, -6)),
        "updated_at": zus(cancelled),
        "calendar_event": {"kind": "google", "external_id": w.code(16).lower()},
    }
    facts = [
        Fact("datetime", start, f"When the {name.lower()} starts"),
        Fact("time", end, f"The time of day when the {name.lower()} ends"),
    ]
    if active:
        event["location"] = {
            "type": "google_conference",
            "status": "pushed",
            "join_url": f"https://calendly.com/events/{uuid}/google_meet",
        }
        facts.append(
            Fact(
                "status",
                "confirmed",
                "Whether it is still going ahead",
                "implied",
                wrong=["cancelled", "on hold"],
            )
        )
    else:
        reason = w.pick(
            ["Clashes with another meeting", "Travelling that week", "No longer needed"]
        )
        event["cancellation"] = {
            "canceled_by": full_name(person),
            "reason": reason,
            "canceler_type": "invitee",
            "created_at": zus(cancelled),
        }
        facts.append(
            Fact(
                "status",
                "cancelled",
                "Whether it is still going ahead",
                wrong=["confirmed", "still going ahead"],
            )
        )
        facts.append(Fact("datetime", cancelled, "When it was cancelled"))
    return event, facts


@payload("CALENDLY_LIST_SCHEDULED_EVENTS")
def calendly_scheduled(w: World) -> Payload:
    response = base("calendly", "CALENDLY_LIST_SCHEDULED_EVENTS")
    names = ["Intro call", "Product demo", "Support call", "Renewal chat", "Training call"]
    person = w.pick(PEOPLE)
    w.rng.shuffle(names)
    ask = w.pick(
        [
            f"Hi, it's {person[0]}. When is my {names[0].lower()}?",
            f"Is my {names[0].lower()} still happening? {full_name(person)}",
        ]
    )
    args = {"user": USER, "invitee_email": email(person)}
    wanted, facts = calendly_event(w, person, names[0], w.rng.random() < 0.65)
    total = {"empty": 0, "long": 14}.get(w.edge, w.rng.randint(1, 3))
    rows = [
        calendly_event(w, person, names[1 + i % 4], w.rng.random() < 0.7)[0] for i in range(total)
    ]
    if w.edge == "empty":
        facts = [
            Fact(
                "status",
                "not booked",
                "Whether a booking was found",
                "implied",
                wrong=["booked in", "confirmed"],
            )
        ]
    else:
        rows.append(wanted)
    rows.sort(key=lambda e: e["start_time"])
    response["collection"] = rows
    response["pagination"]["count"] = len(rows)
    if w.edge == "long":
        token = w.code(24)
        response["pagination"]["next_page_token"] = token
        response["pagination"]["next_page"] = f"{CALENDLY}/scheduled_events?page_token={token}"
    return Payload(args, response, ask, facts)


DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


@payload("CALENDLY_LIST_AVAILABILITY_SCHEDULES")
def calendly_hours(w: World) -> Payload:
    response = base("calendly", "CALENDLY_LIST_AVAILABILITY_SCHEDULES")
    schedule, rules, open_days = response["collection"][0], [], {}
    for name in DAYS:
        intervals = []
        if name not in ("saturday", "sunday") and w.rng.random() < 0.85:
            first, last = w.rng.randint(8, 10), w.rng.randint(14, 18)
            cut = w.rng.randint(11, 12)
            pairs = [(first, last)] if w.rng.random() < 0.6 else [(first, cut), (cut + 1, last)]
            intervals = [{"from": f"{a:02}:00", "to": f"{b:02}:00"} for a, b in pairs]
            open_days[name.capitalize()] = (first, last)
        rules.append({"type": "wday", "wday": name, "intervals": intervals})
    closed_on = w.day(3, 14)
    rules.append({"type": "date", "date": closed_on.isoformat(), "intervals": []})
    schedule["rules"] = rules
    if not open_days:
        open_days = {"Tuesday": (9, 17)}
        rules[1]["intervals"] = [{"from": "09:00", "to": "17:00"}]
    name = w.pick(open_days)
    first, last = open_days[name]
    shut = [d.capitalize() for d in DAYS if d.capitalize() not in open_days]
    facts = [
        Fact("time", w.at(closed_on, first), f"When Mara's working hours start on a {name}"),
        Fact("time", w.at(closed_on, last), f"When Mara's working hours end on a {name}"),
        Fact("date", closed_on, "A date on which Mara isn't available at all"),
        Fact(
            "text",
            w.pick(shut),
            "A day of the week when Mara never works",
            "implied",
            wrong=list(open_days),
        ),
    ]
    ask = w.pick(
        [
            f"What hours does Mara work on a {name}?",
            f"Can I reach Mara on {name}s, and are there any days off soon?",
        ]
    )
    return Payload({"user": USER}, response, ask, facts)


# --- Cal.com -----------------------------------------------------------------------


@payload("CALCOM_LIST_SLOTS")
def calcom_slots(w: World) -> Payload:
    days = w.rng.randint(2, 5)
    count = {"empty": 0, "long": 40}.get(w.edge, w.rng.randint(3, 9))
    chosen, closed = slots(w, w.now, max(days, 4) if count > 9 else days, count)
    data: dict = {}
    for t in chosen:
        stamp = t.isoformat(timespec="milliseconds")
        data.setdefault(stamp[:10], []).append({"start": stamp})
    args = {
        "eventTypeId": 50,
        "start": w.day(1, 1).isoformat(),
        "end": w.day(6, 6).isoformat(),
        "timeZone": str(w.tz),
    }
    return Payload(
        args, {"status": "success", "data": data}, w.pick(ASK_BOOK), slot_facts(w, chosen, closed)
    )


CALCOM_STATUS = {
    "accepted": ("confirmed", ["cancelled", "still waiting to be confirmed"]),
    "pending": ("still waiting to be confirmed", ["confirmed", "cancelled"]),
    "cancelled": ("cancelled", ["confirmed", "still waiting to be confirmed"]),
}


def calcom_booking(w: World, person, status: str) -> tuple[dict, list[Fact]]:
    row = base("calcom", "CALCOM_GET_BOOKING")["data"]
    number, minutes = w.rng.randint(8000, 9900), w.pick([15, 30, 45, 60, 90])
    start = w.when(1, 10, 9, 17) if w.rng.random() < 0.8 else w.when(1, 10, 22, 24)
    end = start + timedelta(minutes=minutes)
    topic = w.pick(["Consultation", "Renewal call", "Design review", "Setup help"])
    row |= {
        "id": number,
        "uid": f"booking_{w.code(12)}",
        "title": f"{topic} between Mara Lind and {full_name(person)}",
        "description": w.pick(["Talk through the options", "Second call", "Questions about setup"]),
        "status": status,
        "start": zms(start),
        "end": zms(end),
        "duration": minutes,
        "eventType": {"id": 50, "slug": topic.lower().replace(" ", "-")},
        "createdAt": zms(w.stamp(-20, -6)),
        "updatedAt": zms(w.stamp(-5, 0)),
        "icsUid": f"{w.code(12)}@cal.example",
    }
    attendee = row["attendees"][0]
    attendee["name"], attendee["email"], attendee["displayEmail"] = (
        full_name(person),
        email(person),
        email(person),
    )
    if status == "cancelled":
        row["cancellationReason"] = w.pick(["Clashes with another meeting", "Travelling that week"])
        row["cancelledByEmail"] = email(person)
    said, wrong = CALCOM_STATUS[status]
    return row, [
        Fact("datetime", start, f"When the {topic.lower()} starts"),
        Fact("time", end, f"The time of day when the {topic.lower()} ends"),
        Fact("minutes", minutes, "How long it lasts"),
        Fact("status", said, "Whether the booking stands", wrong=wrong),
    ]


@payload("CALCOM_LIST_BOOKINGS")
def calcom_bookings(w: World) -> Payload:
    response, person = base("calcom", "CALCOM_LIST_BOOKINGS"), w.pick(PEOPLE)
    args = {"attendeeEmail": email(person), "take": 10}
    ask = w.pick(
        [
            f"When is my next booking? {full_name(person)}",
            f"Hi, {person[0]} here. What do I have booked?",
        ]
    )
    if w.edge == "empty":
        rows, facts = (
            [],
            [
                Fact(
                    "status",
                    "not booked",
                    "Whether any booking was found",
                    "implied",
                    wrong=["booked in", "confirmed"],
                )
            ],
        )
    else:
        wanted, facts = calcom_booking(w, person, w.pick(["accepted", "accepted", "pending"]))
        extra = 9 if w.edge == "long" else w.rng.randint(0, 2)
        rows = [wanted] + [calcom_booking(w, person, "cancelled")[0] for _ in range(extra)]
        w.rng.shuffle(rows)
    total = 23 if w.edge == "long" else len(rows)
    response["data"] = rows
    response["pagination"] |= {
        "returnedItems": len(rows),
        "totalItems": total,
        "remainingItems": total - len(rows),
        "totalPages": 3 if total > 10 else 1,
        "hasNextPage": total > 10,
    }
    return Payload(args, response, ask, facts)


@payload("CALCOM_GET_BOOKING")
def calcom_get(w: World) -> Payload:
    person = w.pick(PEOPLE)
    row, facts = calcom_booking(w, person, w.pick(list(CALCOM_STATUS)))
    ask = w.pick(
        [
            f"Is my booking confirmed? {full_name(person)}",
            f"Can you check my booking? It's {person[0]}.",
        ]
    )
    return Payload({"bookingUid": row["uid"]}, {"status": "success", "data": row}, ask, facts)
