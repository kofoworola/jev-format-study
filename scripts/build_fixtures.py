"""Writes the mock action results to fixtures/<app>/<ACTION>/<n>.json, and the
table of their sources to fixtures/SOURCES.md.

    uv run python scripts/build_fixtures.py

Run build_schemas.py first: some fixtures start from the example responses in
the specs it downloads, so that they keep the clutter of a real response. All
the values that matter are replaced with made-up ones. A fixture that doesn't
match its provider's published structure is refused.
"""

import copy
import json
import sys
from datetime import UTC, datetime

from build_schemas import CACHE, TextLoader, lookup, yaml
from jevfmt.config import FIXTURES_DIR, load_actions, load_specs
from jevfmt.schema import load_schema, problems

NOW = "2026-12-19T09:00:00Z"
FIXTURES: list[dict] = []


def fixture(action: str, args: dict, response: object, note: str = "", example: bool = False):
    """Registers a fixture. example says that it starts from the provider's
    published example, not only from its schema."""
    number = 1 + sum(f["action"] == action for f in FIXTURES)
    FIXTURES.append(
        {
            "id": f"{action}/{number}",
            "action": action,
            "now": NOW,
            "args": args,
            "note": note,
            "based_on": "published example and schema" if example else "published schema",
            "response": response,
        }
    )


def merge(base, changes):
    """base with changes applied to nested objects. Lists are replaced."""
    if not (isinstance(base, dict) and isinstance(changes, dict)):
        return copy.deepcopy(changes)
    out = copy.deepcopy(base)
    for key, value in changes.items():
        out[key] = merge(out.get(key), value)
    return out


def without(node: dict, *keys: str) -> dict:
    return {k: v for k, v in node.items() if k not in keys}


def without_nulls(node, *keys: str):
    """node without the named keys where they are null, at any depth."""
    if isinstance(node, dict):
        return {
            k: without_nulls(v, *keys) for k, v in node.items() if not (k in keys and v is None)
        }
    if isinstance(node, list):
        return [without_nulls(v, *keys) for v in node]
    return node


def unix(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp())


def replace_text(node, pairs: dict[str, str]):
    text = json.dumps(node)
    for old, new in pairs.items():
        text = text.replace(old, new)
    return json.loads(text)


_specs: dict[str, dict] = {}


def spec(name: str) -> dict:
    if name not in _specs:
        content = (CACHE / name).read_bytes()
        try:
            _specs[name] = json.loads(content)
        except ValueError:
            _specs[name] = yaml.load(content, TextLoader)  # noqa: S506
    return _specs[name]


def example(name: str, operation: str):
    """The provider's own example response for an operation."""
    document = spec(name)
    method, path = operation.split(" ", 1)
    content = document["paths"][path][method]["responses"]["200"]["content"]["application/json"]
    found = content.get("example") or next(iter(content["examples"].values()))
    while "$ref" in found or "value" in found:
        found = (
            lookup(document, found["$ref"].removeprefix("#/"))
            if "$ref" in found
            else found["value"]
        )
    return copy.deepcopy(found)


# --- Google Calendar -----------------------------------------------------------

TEAM = "team@harbourpine.example"


def google_event(eid, summary, start, end, **extra):
    zone = "Europe/London"
    return {
        "kind": "calendar#event",
        "etag": f'"35{eid}2084000"',
        "id": f"7k{eid}q0v5h2m8t1c4n6r9b3",
        "status": "confirmed",
        "htmlLink": f"https://www.google.com/calendar/event?eid=N2t{eid}cTB2NWgybTh0MWM",
        "created": "2026-12-01T10:12:44.000Z",
        "updated": "2026-12-14T16:40:01.042Z",
        "summary": summary,
        "creator": {"email": TEAM, "self": True},
        "organizer": {"email": TEAM, "self": True},
        "start": {"dateTime": start, "timeZone": zone},
        "end": {"dateTime": end, "timeZone": zone},
        "iCalUID": f"7k{eid}q0v5h2m8t1c4n6r9b3@google.com",
        "sequence": 1,
        "reminders": {"useDefault": True},
        "eventType": "default",
    } | extra


def meet(code):
    return {
        "hangoutLink": f"https://meet.google.com/{code}",
        "conferenceData": {
            "entryPoints": [
                {
                    "entryPointType": "video",
                    "uri": f"https://meet.google.com/{code}",
                    "label": f"meet.google.com/{code}",
                }
            ],
            "conferenceSolution": {
                "key": {"type": "hangoutsMeet"},
                "name": "Google Meet",
                "iconUri": "https://fonts.gstatic.com/s/i/productlogos/meet_2020q4/v6/icon.png",
            },
            "conferenceId": code,
        },
    }


def google_calendar():
    fixture(
        "GOOGLE_CALENDAR_QUERY_FREE_BUSY",
        {
            "timeMin": "2026-12-19T09:00:00Z",
            "timeMax": "2026-12-22T18:00:00Z",
            "items": [{"id": TEAM}],
        },
        {
            "kind": "calendar#freeBusy",
            "timeMin": "2026-12-19T09:00:00.000Z",
            "timeMax": "2026-12-22T18:00:00.000Z",
            "calendars": {
                TEAM: {
                    "busy": [
                        {"start": "2026-12-19T17:00:00Z", "end": "2026-12-19T18:00:00Z"},
                        {"start": "2026-12-20T22:30:00Z", "end": "2026-12-21T09:30:00Z"},
                        {"start": "2026-12-21T13:00:00Z", "end": "2026-12-21T14:45:00Z"},
                        {"start": "2026-12-22T11:15:00Z", "end": "2026-12-22T12:00:00Z"},
                    ]
                }
            },
        },
        "Google returns the busy times only. One busy range crosses midnight.",
    )
    onboarding = google_event(
        "4471",
        "Onboarding call: Priya Raman (Tidewell)",
        "2026-12-21T15:00:00Z",
        "2026-12-21T15:30:00Z",
        attendees=[
            {"email": "priya.raman@tidewell.example", "responseStatus": "accepted"},
            {"email": TEAM, "organizer": True, "self": True, "responseStatus": "accepted"},
        ],
        **meet("hvq-sdtk-pwe"),
    )
    review = google_event(
        "4476",
        "Quarterly review: Marlowe Foods",
        "2026-12-22T10:00:00-05:00",
        "2026-12-22T11:15:00-05:00",
        location="12 Quay Street, Bristol",
        description="Bring the Q4 usage report.",
    )
    review["start"]["timeZone"] = review["end"]["timeZone"] = "America/New_York"
    closed = google_event("4480", "Office closed", "", "", transparency="opaque")
    closed["start"], closed["end"] = {"date": "2026-12-24"}, {"date": "2026-12-29"}
    fixture(
        "GOOGLE_CALENDAR_LIST_EVENTS",
        {
            "calendarId": TEAM,
            "timeMin": "2026-12-19T00:00:00Z",
            "timeMax": "2027-01-02T00:00:00Z",
            "singleEvents": True,
            "orderBy": "startTime",
        },
        {
            "kind": "calendar#events",
            "etag": '"p33g9n1v8k2obc0o"',
            "summary": "Harbour & Pine team",
            "description": "",
            "updated": "2026-12-18T17:22:10.551Z",
            "timeZone": "Europe/London",
            "accessRole": "owner",
            "defaultReminders": [{"method": "popup", "minutes": 10}],
            "nextSyncToken": "CKjX8M7p04oDEKjX8M7p04oDGAUg0uS5",
            "items": [onboarding, review, closed],
        },
        "A timed event, one stored in New York time, and an all-day event. "
        "Google's end date is the day after the last day.",
    )
    fixture(
        "GOOGLE_CALENDAR_GET_EVENT",
        {"calendarId": TEAM, "eventId": onboarding["id"]},
        onboarding,
    )
    late = google_event(
        "4492",
        "Data migration: Fennick Logistics",
        "2026-12-20T22:00:00Z",
        "2026-12-21T02:30:00Z",
        status="tentative",
        attendees=[
            {
                "email": "tomas.eriksen@fennick.example",
                "displayName": "Tomas Eriksen",
                "responseStatus": "declined",
                "comment": "On leave that week",
            }
        ],
    )
    fixture(
        "GOOGLE_CALENDAR_GET_EVENT",
        {"calendarId": TEAM, "eventId": late["id"]},
        late,
        "Tentative, declined by the guest, and crosses midnight.",
    )


# --- Calendly ----------------------------------------------------------------------

CALENDLY = "https://api.calendly.com"
CALENDLY_USER = f"{CALENDLY}/users/GBGBDCAADAEDCRZ2"


def calendly():
    link = "https://calendly.com/harbour-pine/intro-call"
    times = [
        "2026-12-21T09:00:00Z",
        "2026-12-21T09:30:00Z",
        "2026-12-21T13:00:00Z",
        "2026-12-22T10:00:00Z",
        "2026-12-23T16:30:00Z",
    ]
    fixture(
        "CALENDLY_LIST_AVAILABLE_TIMES",
        {
            "event_type": f"{CALENDLY}/event_types/HBQXDCAADAEDC4T2",
            "start_time": "2026-12-21T00:00:00Z",
            "end_time": "2026-12-24T00:00:00Z",
        },
        {
            "collection": [
                {
                    "status": "available",
                    "invitees_remaining": 1,
                    "start_time": t,
                    "scheduling_url": f"{link}/{t}?month=2026-12&date={t[:10]}",
                }
                for t in times
            ]
        },
    )
    fixture(
        "CALENDLY_LIST_BUSY_TIMES",
        {
            "user": CALENDLY_USER,
            "start_time": "2026-12-21T08:00:00Z",
            "end_time": "2026-12-23T18:00:00Z",
        },
        {
            "collection": [
                {
                    "type": "calendly",
                    "start_time": "2026-12-21T10:00:00.000000Z",
                    "end_time": "2026-12-21T10:30:00.000000Z",
                    "buffered_start_time": "2026-12-21T09:45:00.000000Z",
                    "buffered_end_time": "2026-12-21T10:45:00.000000Z",
                    "event": {"uri": f"{CALENDLY}/scheduled_events/A02712870498"},
                },
                {
                    "type": "external",
                    "start_time": "2026-12-22T13:00:00.000000Z",
                    "end_time": "2026-12-22T15:30:00.000000Z",
                },
                {
                    "type": "external",
                    "start_time": "2026-12-23T09:00:00.000000Z",
                    "end_time": "2026-12-23T12:00:00.000000Z",
                },
            ]
        },
        "Busy times only, one with a buffer on each side.",
    )

    def event(uuid, name, start, end, status, location, **extra):
        return {
            "uri": f"{CALENDLY}/scheduled_events/{uuid}",
            "name": name,
            "meeting_notes_plain": None,
            "status": status,
            "start_time": start,
            "end_time": end,
            "event_type": f"{CALENDLY}/event_types/HBQXDCAADAEDC4T2",
            "location": location,
            "invitees_counter": {"total": 1, "active": int(status == "active"), "limit": 1},
            "created_at": "2026-12-10T12:03:41.512004Z",
            "updated_at": "2026-12-15T08:30:02.118330Z",
            "event_memberships": [
                {
                    "user": CALENDLY_USER,
                    "user_email": "mara.lind@harbourpine.example",
                    "user_name": "Mara Lind",
                }
            ],
            "event_guests": [],
            "calendar_event": {"kind": "google", "external_id": f"{uuid.lower()}8qk2"},
        } | extra

    fixture(
        "CALENDLY_LIST_SCHEDULED_EVENTS",
        {"user": CALENDLY_USER, "invitee_email": "priya.raman@tidewell.example"},
        {
            "collection": [
                event(
                    "A02712870498",
                    "Intro call",
                    "2026-12-21T10:00:00.000000Z",
                    "2026-12-21T10:30:00.000000Z",
                    "active",
                    {
                        "type": "google_conference",
                        "status": "pushed",
                        "join_url": "https://calendly.com/events/A02712870498/google_meet",
                    },
                ),
                event(
                    "B77120934411",
                    "Product demo",
                    "2026-12-18T14:00:00.000000Z",
                    "2026-12-18T14:45:00.000000Z",
                    "canceled",
                    {"type": "physical", "location": "12 Quay Street, Bristol"},
                    cancellation={
                        "canceled_by": "Priya Raman",
                        "reason": "Clashes with another meeting",
                        "canceler_type": "invitee",
                        "created_at": "2026-12-15T08:30:02.000000Z",
                    },
                ),
            ],
            "pagination": {
                "count": 2,
                "next_page": None,
                "previous_page": None,
                "next_page_token": None,
                "previous_page_token": None,
            },
        },
        "One active event and one cancelled by the invitee.",
    )
    hours = {
        "monday": [("09:00", "12:30"), ("13:30", "17:00")],
        "tuesday": [("09:00", "17:00")],
        "wednesday": [("09:00", "17:00")],
        "thursday": [("10:00", "15:00")],
        "friday": [("09:00", "13:00")],
        "saturday": [],
        "sunday": [],
    }
    rules = [
        {"type": "wday", "wday": d, "intervals": [{"from": a, "to": b} for a, b in slots]}
        for d, slots in hours.items()
    ]
    rules.append({"type": "date", "date": "2026-12-24", "intervals": []})
    rules.append(
        {"type": "date", "date": "2026-12-30", "intervals": [{"from": "11:00", "to": "13:00"}]}
    )
    fixture(
        "CALENDLY_LIST_AVAILABILITY_SCHEDULES",
        {"user": CALENDLY_USER},
        {
            "collection": [
                {
                    "uri": f"{CALENDLY}/user_availability_schedules/ED1ACA7C2F64",
                    "default": True,
                    "name": "Working hours",
                    "user": CALENDLY_USER,
                    "timezone": "Europe/London",
                    "rules": rules,
                }
            ]
        },
        "Weekly hours with two exceptions by date. An empty list means unavailable.",
    )


# --- Cal.com (held out) -------------------------------------------------------------


def calcom_booking(number, status, start, end, minutes, **extra):
    return {
        "id": number,
        "uid": f"booking_uid_{number}",
        "title": "Consultation between Mara Lind and Noor Haddad",
        "description": "Talk through the renewal options",
        "hosts": [
            {
                "id": 41,
                "name": "Mara Lind",
                "email": "mara.lind@harbourpine.example",
                "displayEmail": "mara.lind@harbourpine.example",
                "username": "mara-lind",
                "timeZone": "Europe/London",
            }
        ],
        "status": status,
        "start": start,
        "end": end,
        "duration": minutes,
        "eventTypeId": 50,
        "eventType": {"id": 50, "slug": "consultation"},
        "location": "https://cal.example/video/noor-haddad",
        "absentHost": False,
        "createdAt": "2026-12-11T15:20:51.223Z",
        "updatedAt": "2026-12-16T09:05:12.904Z",
        "metadata": {},
        "icsUid": f"ics_uid_{number}@cal.example",
        "attendees": [
            {
                "name": "Noor Haddad",
                "email": "noor.haddad@brightwell.example",
                "displayEmail": "noor.haddad@brightwell.example",
                "timeZone": "Europe/Paris",
                "absent": False,
            }
        ],
        "guests": [],
        "bookingFieldsResponses": {"notes": "Second call"},
    } | extra


def calcom():
    days = {
        "2026-12-21": ["09:00", "13:00", "13:45"],
        "2026-12-22": ["10:00"],
        "2026-12-23": ["15:15", "16:00"],
    }
    fixture(
        "CALCOM_LIST_SLOTS",
        {
            "eventTypeId": 50,
            "start": "2026-12-21",
            "end": "2026-12-24",
            "timeZone": "Europe/London",
        },
        {
            "status": "success",
            "data": {
                d: [{"start": f"{d}T{t}:00.000+00:00"} for t in slots] for d, slots in days.items()
            },
        },
        "Slots keyed by date. 24 December was asked for and has none.",
    )
    first = calcom_booking(
        8123, "accepted", "2026-12-22T10:00:00.000Z", "2026-12-22T10:45:00.000Z", 45
    )
    moved = calcom_booking(
        8090,
        "cancelled",
        "2026-12-17T16:00:00.000Z",
        "2026-12-17T16:45:00.000Z",
        45,
        cancellationReason="Rescheduled by the guest",
        cancelledByEmail="noor.haddad@brightwell.example",
        rescheduledToUid="booking_uid_8123",
    )
    fixture(
        "CALCOM_LIST_BOOKINGS",
        {"attendeeEmail": "noor.haddad@brightwell.example", "take": 10},
        {
            "status": "success",
            "data": [first, moved],
            "pagination": {
                "returnedItems": 2,
                "totalItems": 2,
                "itemsPerPage": 10,
                "remainingItems": 0,
                "currentPage": 1,
                "totalPages": 1,
                "hasNextPage": False,
                "hasPreviousPage": False,
            },
        },
        "An accepted booking and the cancelled one it replaced.",
    )
    fixture(
        "CALCOM_GET_BOOKING",
        {"bookingUid": "booking_uid_8131"},
        {
            "status": "success",
            "data": calcom_booking(
                8131, "pending", "2026-12-23T23:30:00.000Z", "2026-12-24T00:15:00.000Z", 45
            ),
        },
        "Not confirmed yet, and crosses midnight.",
    )


# --- Stripe ---------------------------------------------------------------------------


# Stripe's examples include preview fields that its public schema leaves out.
STRIPE_PREVIEW = {
    "price": ("recurring",),
    "refund": ("application",),
    "dispute": ("intended_submission_method",),
}


def stripe(name: str, changes: dict, drop: tuple[str, ...] = ()) -> dict:
    base = without(spec("stripe_examples")["resources"][name], *drop, *STRIPE_PREVIEW.get(name, ()))
    if name == "dispute":
        base["evidence"] = without(base["evidence"], "appeal")
        base["evidence_details"] = without(base["evidence_details"], "submission_method")
    return merge(base, changes)


def stripe_list(path: str, *items: dict) -> dict:
    return {"object": "list", "data": list(items), "has_more": False, "url": path}


CUSTOMER = "cus_Rk2mV8wLq4TzNe"
ADDRESS = {
    "city": "Leeds",
    "country": "GB",
    "line1": "4 Mill Row",
    "line2": None,
    "postal_code": "LS1 4AB",
    "state": None,
}


def stripe_price(amount, nickname):
    return stripe(
        "price",
        {
            "id": "price_1QbT4rKx9ZpLm2VwYc7sHd0J",
            "created": unix("2026-02-03T11:00:00"),
            "currency": "gbp",
            "custom_unit_amount": None,
            "nickname": nickname,
            "product": "prod_RkPv31xQm8ZtUa",
            "recurring": {
                "interval": "month",
                "interval_count": 1,
                "meter": None,
                "usage_type": "licensed",
            },
            "transform_quantity": None,
            "unit_amount": amount,
            "unit_amount_decimal": str(amount),
        },
    )


def stripe_invoice(iid, number, amount, paid, status, created, due, start, end):
    line = {
        "id": f"il_{iid[3:]}",
        "object": "line_item",
        "amount": amount,
        "currency": "gbp",
        "description": "1 × Growth plan (at £74.50 / month)",
        "discount_amounts": [],
        "discountable": True,
        "discounts": [],
        "invoice": iid,
        "livemode": True,
        "metadata": {},
        "parent": {
            "invoice_item_details": None,
            "subscription_item_details": {
                "invoice_item": None,
                "proration": False,
                "proration_details": None,
                "subscription": "sub_1QbT5cKx9ZpLm2Vw8uRfGh3K",
                "subscription_item": "si_RkPwNn4sLd7vXy",
            },
            "type": "subscription_item_details",
        },
        "period": {"start": start, "end": end},
        "pretax_credit_amounts": [],
        "pricing": {
            "type": "price_details",
            "price_details": {
                "price": "price_1QbT4rKx9ZpLm2VwYc7sHd0J",
                "product": "prod_RkPv31xQm8ZtUa",
            },
            "unit_amount_decimal": str(amount),
        },
        "quantity": 1,
        "quantity_decimal": "1",
        "subscription": "sub_1QbT5cKx9ZpLm2Vw8uRfGh3K",
        "subtotal": amount,
        "taxes": [],
    }
    return stripe(
        "invoice",
        {
            "id": iid,
            "number": number,
            "account_country": "GB",
            "account_name": "Harbour & Pine",
            "amount_due": amount,
            "amount_paid": amount if paid else 0,
            "amount_remaining": 0 if paid else amount,
            "amount_overpaid": 0,
            "attempt_count": int(bool(paid)),
            "attempted": bool(paid),
            "billing_reason": "subscription_cycle",
            "collection_method": "send_invoice",
            "created": created,
            "currency": "gbp",
            "customer": CUSTOMER,
            "customer_address": ADDRESS,
            "customer_email": "accounts@marlowefoods.example",
            "customer_name": "Marlowe Foods",
            "customer_shipping": None,
            "due_date": due,
            "effective_at": created,
            "from_invoice": None,
            "hosted_invoice_url": f"https://invoice.stripe.com/i/acct_1QbSx/{iid[3:]}?s=ap",
            "invoice_pdf": f"https://pay.stripe.com/invoice/acct_1QbSx/{iid[3:]}/pdf?s=ap",
            "last_finalization_error": None,
            "lines": {
                "object": "list",
                "data": [line],
                "has_more": False,
                "url": f"/v1/invoices/{iid}/lines",
            },
            "livemode": True,
            "next_payment_attempt": None,
            "ending_balance": 0,
            "parent": {
                "quote_details": None,
                "subscription_details": {
                    "metadata": {},
                    "subscription": "sub_1QbT5cKx9ZpLm2Vw8uRfGh3K",
                },
                "type": "subscription_details",
            },
            "payment_settings": {"payment_method_options": None},
            "period_start": start,
            "period_end": end,
            "shipping_cost": None,
            "shipping_details": None,
            "status": status,
            "status_transitions": {"finalized_at": created, "paid_at": paid},
            "subtotal": amount,
            "subtotal_excluding_tax": amount,
            "total": amount,
            "total_excluding_tax": amount,
            "webhooks_delivered_at": created,
        },
        drop=("subscription",),
    )


def stripe_subscription(sid, name, amount, start, end, **changes):
    price = stripe_price(amount, name)
    items = spec("stripe_examples")["resources"]["subscription"]["items"]
    item = merge(
        without(items["data"][0], "plan", "current_trial", "price"),
        {
            "id": "si_RkPwNn4sLd7vXy",
            "created": unix("2026-06-05T10:00:00"),
            "billing_thresholds": None,
            "current_period_start": start,
            "current_period_end": end,
            "price": price,
            "subscription": sid,
        },
    )
    base = {
        "id": sid,
        "billing_cycle_anchor": unix("2026-06-05T10:00:00"),
        "billing_cycle_anchor_config": None,
        "billing_mode": {"type": "classic", "flexible": None},
        "billing_schedules": [],
        "billing_thresholds": None,
        "cancel_at": None,
        "cancel_at_period_end": False,
        "canceled_at": None,
        "created": unix("2026-06-05T10:00:00"),
        "currency": "gbp",
        "customer": CUSTOMER,
        "default_payment_method": "pm_1QbT3nKx9ZpLm2VwKq5tRs8B",
        "ended_at": None,
        "items": {"data": [item], "url": f"/v1/subscription_items?subscription={sid}"},
        "latest_invoice": "in_1ScW7dKx9ZpLm2VwTn6yBv1M",
        "livemode": True,
        "managed_payments": None,
        "next_pending_invoice_item_invoice": None,
        "pause_collection": None,
        "payment_settings": {
            "payment_method_options": None,
            "save_default_payment_method": "off",
        },
        "pending_invoice_item_interval": None,
        "pending_update": None,
        "start_date": unix("2026-06-05T10:00:00"),
        "transfer_data": None,
        "trial_end": None,
        "trial_start": None,
    }
    return stripe("subscription", merge(base, changes))


def stripe_apps():
    invoices = [
        stripe_invoice(
            "in_1ScW7dKx9ZpLm2VwTn6yBv1M",
            "HP-2041-0007",
            7450,
            None,
            "open",
            unix("2026-12-05T10:02:11"),
            unix("2027-01-04T10:02:11"),
            unix("2026-12-05T10:00:00"),
            unix("2027-01-05T10:00:00"),
        ),
        stripe_invoice(
            "in_1SRcQ2Kx9ZpLm2VwHs3eWk7D",
            "HP-2041-0006",
            7450,
            unix("2026-11-19T14:31:50"),
            "paid",
            unix("2026-11-05T10:01:48"),
            unix("2026-12-05T10:01:48"),
            unix("2026-11-05T10:00:00"),
            unix("2026-12-05T10:00:00"),
        ),
    ]
    fixture(
        "STRIPE_LIST_INVOICES",
        {"customer": CUSTOMER, "limit": 2},
        stripe_list("/v1/invoices", *invoices),
        "One open and one paid. Amounts are in pence and dates are Unix times.",
        example=True,
    )
    period = unix("2026-12-05T10:00:00"), unix("2027-01-05T10:00:00")
    fixture(
        "STRIPE_LIST_SUBSCRIPTIONS",
        {"customer": CUSTOMER},
        stripe_list(
            "/v1/subscriptions",
            stripe_subscription("sub_1QbT5cKx9ZpLm2Vw8uRfGh3K", "Growth monthly", 7450, *period),
        ),
        "Active, and renews at the end of the period.",
        example=True,
    )
    fixture(
        "STRIPE_LIST_SUBSCRIPTIONS",
        {"customer": CUSTOMER},
        stripe_list(
            "/v1/subscriptions",
            stripe_subscription(
                "sub_1QbT5cKx9ZpLm2Vw8uRfGh3K",
                "Starter monthly",
                1900,
                *period,
                cancel_at_period_end=True,
                cancel_at=period[1],
                canceled_at=unix("2026-12-12T08:47:03"),
                cancellation_details={
                    "reason": "cancellation_requested",
                    "feedback": "too_expensive",
                },
            ),
        ),
        "The status is still active, but it is set to cancel, so it doesn't renew.",
        example=True,
    )
    refund = {
        "charge": "ch_3Sb1WtKx9ZpLm2Vw0pQeXj6R",
        "currency": "gbp",
        "payment_intent": "pi_3Sb1WtKx9ZpLm2Vw0hYtLc2F",
    }
    fixture(
        "STRIPE_LIST_REFUNDS",
        {"payment_intent": refund["payment_intent"]},
        stripe_list(
            "/v1/refunds",
            stripe(
                "refund",
                refund
                | {
                    "id": "re_3Sb1WtKx9ZpLm2Vw0aUoDn9S",
                    "amount": 2350,
                    "balance_transaction": "txn_3Sb1WtKx9ZpLm2Vw0fEiZk4G",
                    "created": unix("2026-12-16T11:26:00"),
                    "reason": "requested_by_customer",
                    "status": "pending",
                    "destination_details": {"card": {"type": "refund"}},
                },
            ),
            stripe(
                "refund",
                refund
                | {
                    "id": "re_3Sb1WtKx9ZpLm2Vw0bMwCv5T",
                    "amount": 600,
                    "balance_transaction": "txn_3Sb1WtKx9ZpLm2Vw0nJgPy8H",
                    "created": unix("2026-12-08T09:10:00"),
                    "reason": "duplicate",
                    "status": "succeeded",
                    "destination_details": {"card": {"type": "refund"}},
                },
            ),
        ),
        "Two partial refunds with different statuses.",
        example=True,
    )
    fixture(
        "STRIPE_GET_CHARGE",
        {"charge": "ch_3Sd8GkKx9ZpLm2Vw1rBzNq3C"},
        stripe(
            "charge",
            {
                "id": "ch_3Sd8GkKx9ZpLm2Vw1rBzNq3C",
                "amount": 12900,
                "amount_captured": 0,
                "balance_transaction": None,
                "billing_details": {
                    "address": ADDRESS,
                    "email": "tomas.eriksen@fennick.example",
                    "name": "Tomas Eriksen",
                },
                "calculated_statement_descriptor": "HARBOUR PINE",
                "created": unix("2026-12-18T19:44:25"),
                "currency": "gbp",
                "customer": CUSTOMER,
                "description": "Order 10482",
                "failure_code": "card_declined",
                "failure_message": "Your card has insufficient funds.",
                "livemode": True,
                "outcome": {
                    "advice_code": "try_again_later",
                    "network_decline_code": "51",
                    "network_status": "declined_by_network",
                    "reason": "insufficient_funds",
                    "risk_level": "normal",
                    "seller_message": "The bank returned the decline code `insufficient_funds`.",
                    "type": "issuer_declined",
                },
                "paid": False,
                "payment_intent": "pi_3Sd8GkKx9ZpLm2Vw1xUaRf7E",
                "payment_method": "pm_1QbT3nKx9ZpLm2VwKq5tRs8B",
                "payment_method_details": {
                    "card": {
                        "country": "GB",
                        "exp_month": 4,
                        "exp_year": 2028,
                        "fingerprint": "Xt5EXs2vNq8LbWpR",
                        "funding": "debit",
                        "installments": None,
                        "last4": "3184",
                        "overcapture": {"maximum_amount_capturable": 12900},
                        "three_d_secure": None,
                        "wallet": None,
                    }
                },
                "receipt_url": None,
                "refunds": {"url": "/v1/charges/ch_3Sd8GkKx9ZpLm2Vw1rBzNq3C/refunds"},
                "shipping": None,
                "status": "failed",
                "transfer_data": None,
            },
            drop=("source",),
        ),
        "A declined card payment.",
        example=True,
    )
    fixture(
        "STRIPE_LIST_DISPUTES",
        {"charge": "ch_3SYv2mKx9ZpLm2Vw0kTnEa5U"},
        stripe_list(
            "/v1/disputes",
            stripe(
                "dispute",
                {
                    "id": "du_1SbQeDKx9ZpLm2VwJ4gHs7Pz",
                    "amount": 8800,
                    "charge": "ch_3SYv2mKx9ZpLm2Vw0kTnEa5U",
                    "created": unix("2026-12-11T07:15:00"),
                    "currency": "gbp",
                    "enhanced_eligibility_types": [],
                    "evidence_details": {"due_by": unix("2026-12-28T23:59:59")},
                    "is_charge_refundable": False,
                    "livemode": True,
                    "payment_intent": "pi_3SYv2mKx9ZpLm2Vw0sVdQo1L",
                    "payment_method_details": {
                        "card": {"case_type": "chargeback", "network_reason_code": "13.1"}
                    },
                    "reason": "product_not_received",
                    "status": "needs_response",
                },
            ),
        ),
        "Evidence is due before the end of the month.",
        example=True,
    )


# --- Shopify --------------------------------------------------------------------------


def money(amount, currency="GBP"):
    return {"shopMoney": {"amount": amount, "currencyCode": currency}}


def cost(requested, actual):
    return {
        "cost": {
            "requestedQueryCost": requested,
            "actualQueryCost": actual,
            "throttleStatus": {
                "maximumAvailable": 2000,
                "currentlyAvailable": 2000 - actual,
                "restoreRate": 100,
            },
        }
    }


def shopify():
    order = {
        "id": "gid://shopify/Order/6120983348501",
        "name": "#10482",
        "createdAt": "2026-12-14T20:16:38Z",
        "processedAt": "2026-12-14T20:16:36Z",
        "cancelledAt": None,
        "cancelReason": None,
        "displayFinancialStatus": "PARTIALLY_REFUNDED",
        "displayFulfillmentStatus": "PARTIALLY_FULFILLED",
        "currentTotalPriceSet": money("86.5"),
        "totalRefundedSet": money("18.0"),
        "lineItems": {
            "nodes": [
                {
                    "title": "Oak serving board",
                    "quantity": 1,
                    "sku": "HP-OSB-30",
                    "originalUnitPriceSet": money("42.5"),
                },
                {
                    "title": "Linen napkins, set of 4",
                    "quantity": 2,
                    "sku": "HP-LNP-04",
                    "originalUnitPriceSet": money("22.0"),
                },
                {
                    "title": "Beeswax candle",
                    "quantity": 1,
                    "sku": "HP-BWC-01",
                    "originalUnitPriceSet": money("18.0"),
                },
            ]
        },
        "fulfillments": [
            {
                "status": "SUCCESS",
                "displayStatus": "IN_TRANSIT",
                "createdAt": "2026-12-16T08:52:10Z",
                "estimatedDeliveryAt": "2026-12-21T18:00:00Z",
                "trackingInfo": [
                    {
                        "company": "Royal Mail",
                        "number": "RM482913377GB",
                        "url": "https://www.royalmail.com/track-your-item#/RM482913377GB",
                    }
                ],
            }
        ],
    }
    fixture(
        "SHOPIFY_GET_ORDER",
        {"id": order["id"]},
        {"data": {"order": order}, "extensions": cost(28, 14)},
        "Partly shipped and partly refunded.",
    )
    fixture(
        "SHOPIFY_GET_ORDER",
        {"id": "gid://shopify/Order/6120990031957"},
        {
            "data": {
                "order": order
                | {
                    "id": "gid://shopify/Order/6120990031957",
                    "name": "#10497",
                    "createdAt": "2026-12-17T23:41:05Z",
                    "processedAt": "2026-12-17T23:41:03Z",
                    "cancelledAt": "2026-12-18T10:20:44Z",
                    "cancelReason": "INVENTORY",
                    "displayFinancialStatus": "REFUNDED",
                    "displayFulfillmentStatus": "UNFULFILLED",
                    "currentTotalPriceSet": money("0.0"),
                    "totalRefundedSet": money("135.0"),
                    "lineItems": {
                        "nodes": [
                            {
                                "title": "Stoneware dinner set",
                                "quantity": 1,
                                "sku": "HP-SDS-12",
                                "originalUnitPriceSet": money("135.0"),
                            }
                        ]
                    },
                    "fulfillments": [],
                }
            },
            "extensions": cost(28, 9),
        },
        "Cancelled because it was out of stock, and refunded in full.",
    )
    rows = [
        ("6120990031957", "#10497", "2026-12-17T23:41:05Z", "REFUNDED", "UNFULFILLED", "0.0"),
        (
            "6120983348501",
            "#10482",
            "2026-12-14T20:16:38Z",
            "PARTIALLY_REFUNDED",
            "PARTIALLY_FULFILLED",
            "86.5",
        ),
        ("6101127733525", "#10311", "2026-11-28T09:03:27Z", "PAID", "FULFILLED", "54.25"),
    ]
    fixture(
        "SHOPIFY_LIST_ORDERS",
        {"query": "email:noor.haddad@brightwell.example"},
        {
            "data": {
                "orders": {
                    "nodes": [
                        {
                            "id": f"gid://shopify/Order/{oid}",
                            "name": name,
                            "createdAt": created,
                            "displayFinancialStatus": financial,
                            "displayFulfillmentStatus": fulfilment,
                            "currentTotalPriceSet": money(total),
                        }
                        for oid, name, created, financial, fulfilment, total in rows
                    ],
                    "pageInfo": {
                        "hasNextPage": False,
                        "endCursor": "eyJsYXN0X2lkIjo2MTAxMTI3NzMzNTI1fQ==",
                    },
                }
            },
            "extensions": cost(14, 6),
        },
    )
    variants = [
        ("44120981", "Small", "HP-WTH-S", "38.00", None, True, 14),
        ("44120982", "Medium", "HP-WTH-M", "38.00", "45.00", True, 3),
        ("44120983", "Large", "HP-WTH-L", "42.00", None, False, 0),
    ]
    keys = ("title", "sku", "price", "compareAtPrice", "availableForSale", "inventoryQuantity")
    fixture(
        "SHOPIFY_GET_PRODUCT",
        {"id": "gid://shopify/Product/8871220314"},
        {
            "data": {
                "product": {
                    "id": "gid://shopify/Product/8871220314",
                    "title": "Wool throw",
                    "status": "ACTIVE",
                    "totalInventory": 17,
                    "variants": {
                        "nodes": [
                            {"id": f"gid://shopify/ProductVariant/{vid}"}
                            | dict(zip(keys, values, strict=True))
                            for vid, *values in variants
                        ]
                    },
                }
            },
            "extensions": cost(12, 5),
        },
        "One size is out of stock and one is reduced.",
    )

    def discount(did, title, status, start, end, limit, once, code, value):
        return {
            "id": f"gid://shopify/DiscountCodeNode/{did}",
            "codeDiscount": {
                "title": title,
                "status": status,
                "startsAt": start,
                "endsAt": end,
                "usageLimit": limit,
                "appliesOncePerCustomer": once,
                "codes": {"nodes": [{"code": code}]},
                "customerGets": {"value": value},
            },
        }

    fixture(
        "SHOPIFY_LIST_DISCOUNTS",
        {"query": "title:Winter*"},
        {
            "data": {
                "codeDiscountNodes": {
                    "nodes": [
                        discount(
                            "1390277001",
                            "Winter sale",
                            "ACTIVE",
                            "2026-12-15T00:00:00Z",
                            "2027-01-03T23:59:59Z",
                            500,
                            True,
                            "WINTER15",
                            {"percentage": 0.15},
                        ),
                        discount(
                            "1390277002",
                            "Winter clearance",
                            "SCHEDULED",
                            "2027-01-10T00:00:00Z",
                            None,
                            None,
                            False,
                            "CLEAR10",
                            {"amount": {"amount": "10.0", "currencyCode": "GBP"}},
                        ),
                    ]
                }
            },
            "extensions": cost(16, 7),
        },
        "The percentage is a fraction: 0.15 means 15%. One code hasn't started.",
    )


# --- Paddle (held out) ------------------------------------------------------------------

PADDLE_NAMES = {
    "AeroEdit Pro": "Ledgerleaf Pro",
    "AeroEdit": "Ledgerleaf",
    "https://aeroedit.com/": "https://ledgerleaf.example/",
    "sub_01hv8y5ehszzq0yv20ttx3166y": "sub_01kc8y5ehszzq0yv20ttx3166y",
    "https://paddle.s3.amazonaws.com/user/165798/": "https://assets.ledgerleaf.example/",
}


def paddle():
    subscription = example("paddle", "get /subscriptions/{subscription_id}")
    first = subscription["data"]["items"][0]
    first = merge(
        first,
        {
            "quantity": 3,
            "created_at": "2026-04-12T10:38:00.761Z",
            "updated_at": "2026-12-12T10:38:04.402Z",
            "previously_billed_at": "2026-12-12T10:37:59.556997Z",
            "next_billed_at": None,
            "price": {"unit_price": {"amount": "2450", "currency_code": "EUR"}},
            "product": {
                "description": "Bookkeeping for small teams.",
                "custom_data": None,
            },
        },
    )
    fixture(
        "PADDLE_GET_SUBSCRIPTION",
        {"subscription_id": "sub_01kc8y5ehszzq0yv20ttx3166y"},
        replace_text(
            merge(
                subscription,
                {
                    "data": {
                        "id": "sub_01kc8y5ehszzq0yv20ttx3166y",
                        "currency_code": "EUR",
                        "created_at": "2026-04-12T10:38:00.761Z",
                        "updated_at": "2026-12-15T07:52:31.090Z",
                        "started_at": "2026-04-12T10:37:59.556997Z",
                        "first_billed_at": "2026-04-12T10:37:59.556997Z",
                        "next_billed_at": None,
                        "current_billing_period": {
                            "starts_at": "2026-12-12T10:37:59.556997Z",
                            "ends_at": "2027-01-12T10:37:59.556997Z",
                        },
                        "scheduled_change": {
                            "action": "pause",
                            "effective_at": "2027-01-12T10:37:59.556997Z",
                            "resume_at": "2027-03-01T00:00:00Z",
                        },
                        "items": [first],
                    }
                },
            ),
            PADDLE_NAMES,
        ),
        "Active, but set to pause at the end of the period and resume later.",
        example=True,
    )

    listed = example("paddle", "get /transactions")
    by_status = {t["status"]: t for t in listed["data"]}

    def transaction(status, tid, created, billed, invoice_number, quantity, unit, tax):
        """One line item, so that the totals can be worked out exactly."""
        base = by_status[status]
        # Both payments are for the same product, so both use the same item.
        seat = by_status["past_due"]
        subtotal = quantity * unit
        total = subtotal + tax
        paid = status == "completed"
        fee = round(total * 0.05) + 50
        item = merge(
            seat["items"][0],
            {
                "quantity": quantity,
                "price": {"unit_price": {"amount": str(unit), "currency_code": "EUR"}},
            },
        )
        parts = {"subtotal": str(subtotal), "tax": str(tax), "discount": "0", "total": str(total)}
        line = merge(
            seat["details"]["line_items"][0],
            {
                "id": f"txnitm_{tid[4:]}",
                "price_id": item["price"]["id"],
                "quantity": quantity,
                "totals": parts,
                "tax_rate": "0.2",
                "unit_totals": {
                    "subtotal": str(unit),
                    "tax": str(unit // 5),
                    "discount": "0",
                    "total": str(unit + unit // 5),
                },
                "product": {"custom_data": None, "description": "Bookkeeping for small teams."},
            },
        )
        totals = {
            **parts,
            "grand_total": str(total),
            "fee": str(fee) if paid else None,
            "credit": "0",
            "balance": "0" if paid else str(total),
            "earnings": str(subtotal - fee) if paid else None,
            "currency_code": "EUR",
        }
        adjusted = {
            "subtotal": str(subtotal),
            "tax": str(tax),
            "total": str(total),
            "grand_total": str(total),
            "fee": str(fee) if paid else "0",
            "earnings": str(subtotal - fee) if paid else "0",
            "currency_code": "EUR",
        }
        payments = [
            merge(
                p,
                {
                    "amount": str(total),
                    "created_at": billed or created,
                    "captured_at": billed if paid else None,
                    "stored_payment_method_id": "281ff2ca-8550-42b9-bf39-15948e7de62d",
                    "payment_method_id": "paymtd_01hv8x1tpjfnttxddw73xnqx6s",
                    "method_details": {
                        "card": {
                            "last4": "3184",
                            "expiry_month": 4,
                            "expiry_year": 2028,
                            "cardholder_name": "Noor Haddad",
                        }
                    },
                },
            )
            for p in base["payments"][:1]
        ]
        extra = {"grand_total_tax": str(tax)}
        return merge(
            base,
            {
                "id": tid,
                "subscription_id": "sub_01kc8y5ehszzq0yv20ttx3166y",
                "customer_id": "ctm_01hv8wt8nffez4p2t6typn4a5j",
                "address_id": "add_01hv8y4jk511j9g2n9a2mexjbx",
                "checkout": {"url": f"https://ledgerleaf.example/pay?_ptxn={tid}"},
                "currency_code": "EUR",
                "invoice_number": invoice_number,
                "created_at": created,
                "updated_at": billed or created,
                "billed_at": billed,
                "billing_period": {"starts_at": created, "ends_at": "2027-01-12T10:37:59.556997Z"},
                "items": [item],
                "payments": payments,
                "details": {
                    "tax_rates_used": [{"tax_rate": "0.2", "totals": parts}],
                    "totals": totals | extra,
                    "adjusted_totals": adjusted | extra,
                    "payout_totals": None,
                    "adjusted_payout_totals": None,
                    "line_items": [line],
                },
            },
        )

    transactions = [
        transaction(
            "past_due",
            "txn_01kc9b2m7wq4x8n5r1t6v3y0zc",
            "2026-12-12T10:38:01.204118Z",
            "2026-12-12T10:38:02.881540Z",
            "325-10218",
            3,
            2450,
            1470,
        ),
        transaction(
            "completed",
            "txn_01kc0f6h3dj9s2k7p5g8a1e4ub",
            "2026-11-12T10:38:00.118204Z",
            "2026-11-12T10:38:03.450772Z",
            "325-10144",
            2,
            2450,
            980,
        ),
    ]
    transactions[1]["billing_period"] = {
        "starts_at": "2026-11-12T10:37:59.556997Z",
        "ends_at": "2026-12-12T10:37:59.556997Z",
    }
    meta = {
        "request_id": "3f0b6d0e-5a77-4c0b-9a53-0f1c2f4bd7a1",
        "pagination": {
            "per_page": 30,
            "next": "https://api.paddle.com/transactions?after=" + transactions[1]["id"],
            "has_more": False,
            "estimated_total": 2,
        },
    }
    fixture(
        "PADDLE_LIST_TRANSACTIONS",
        {"subscription_id": "sub_01kc8y5ehszzq0yv20ttx3166y"},
        replace_text({"data": transactions, "meta": meta}, PADDLE_NAMES),
        "The latest payment is past due. Amounts are text, in cents.",
        example=True,
    )

    adjustments = example("paddle", "get /adjustments")
    adjustment = merge(
        adjustments["data"][0],
        {
            "id": "adj_01kcagf2s84dr6reszzg29zbvc",
            "transaction_id": transactions[1]["id"],
            "subscription_id": "sub_01kc8y5ehszzq0yv20ttx3166y",
            "reason": "Seat removed mid-month",
            "currency_code": "EUR",
            "items": [
                {
                    "id": "adjitm_01kcagf2s84dr6reszzg2gx70g",
                    "item_id": transactions[1]["details"]["line_items"][0]["id"],
                    "type": "partial",
                    "amount": "1470",
                    "proration": None,
                    "totals": {"subtotal": "1225", "tax": "245", "total": "1470"},
                }
            ],
            "totals": {
                "subtotal": "1225",
                "tax": "245",
                "total": "1470",
                "fee": "62",
                "retained_fee": "50",
                "earnings": "1163",
                "currency_code": "EUR",
            },
            "payout_totals": None,
            "created_at": "2026-12-16T13:05:44.239695Z",
            "updated_at": "2026-12-16T13:05:44.239695Z",
        },
    )
    fixture(
        "PADDLE_LIST_ADJUSTMENTS",
        {"transaction_id": transactions[1]["id"]},
        {
            "data": [adjustment],
            "meta": {
                "request_id": "8a1d2c55-1b8e-4a43-8f0e-6d1f3b7c9e20",
                "pagination": {
                    "per_page": 10,
                    "next": "https://api.paddle.com/adjustments?after=" + adjustment["id"],
                    "has_more": False,
                    "estimated_total": 1,
                },
            },
        },
        "A partial refund that is waiting for approval.",
        example=True,
    )


# --- HubSpot ----------------------------------------------------------------------------


def hubspot_record(rid, created, updated, properties, kind):
    return {
        "id": rid,
        "properties": {"hs_object_id": rid, "hs_lastmodifieddate": updated} | properties,
        "createdAt": created,
        "updatedAt": updated,
        "archived": False,
        "url": f"https://app.hubspot.com/contacts/48120077/record/{kind}/{rid}",
    }


def hubspot():
    fixture(
        "HUBSPOT_GET_TICKET",
        {
            "ticketId": "18820446113",
            "properties": "subject,content,hs_pipeline_stage,hs_ticket_priority,createdate",
        },
        hubspot_record(
            "18820446113",
            "2026-12-16T09:12:00.331Z",
            "2026-12-18T14:02:11.870Z",
            {
                "createdate": "2026-12-16T09:12:00.331Z",
                "subject": "Export to CSV drops the last column",
                "content": "Since Monday, the CSV export leaves out the VAT column.",
                "hs_pipeline": "0",
                "hs_pipeline_stage": "3",
                "hs_ticket_priority": "HIGH",
                "hs_ticket_category": "PRODUCT_ISSUE",
                "hubspot_owner_id": "551237",
            },
            "0-5",
        ),
        "The stage is only a number. In the default pipeline, 3 means waiting on us.",
    )
    fixture(
        "HUBSPOT_SEARCH_CONTACTS",
        {
            "filterGroups": [
                {
                    "filters": [
                        {
                            "propertyName": "email",
                            "operator": "EQ",
                            "value": "noor.haddad@brightwell.example",
                        }
                    ]
                }
            ]
        },
        {
            "total": 1,
            "results": [
                hubspot_record(
                    "90417733002",
                    "2025-03-02T11:00:04.120Z",
                    "2026-12-10T16:45:39.002Z",
                    {
                        "createdate": "2025-03-02T11:00:04.120Z",
                        "email": "noor.haddad@brightwell.example",
                        "firstname": "Noor",
                        "lastname": "Haddad",
                        "company": "Brightwell",
                        "jobtitle": "Operations lead",
                        "phone": "+44 20 7946 0958",
                        "lifecyclestage": "customer",
                        "hs_lead_status": "CONNECTED",
                    },
                    "0-1",
                )
            ],
        },
    )

    def deal(rid, name, amount, stage, close, created, updated):
        return hubspot_record(
            rid,
            created,
            updated,
            {
                "createdate": created,
                "dealname": name,
                "amount": amount,
                "closedate": close,
                "dealstage": stage,
                "pipeline": "default",
                "deal_currency_code": "GBP",
            },
            "0-3",
        )

    fixture(
        "HUBSPOT_SEARCH_DEALS",
        {"query": "Brightwell", "sorts": ["-closedate"], "limit": 10},
        {
            "total": 2,
            "results": [
                deal(
                    "27719004418",
                    "Brightwell renewal 2027",
                    "18400",
                    "contractsent",
                    "2027-01-15T17:00:00Z",
                    "2026-11-20T10:31:22.480Z",
                    "2026-12-17T12:08:51.219Z",
                ),
                deal(
                    "24380115906",
                    "Brightwell extra seats",
                    "2150.50",
                    "closedwon",
                    "2026-09-30T15:22:08.014Z",
                    "2026-09-02T08:14:55.107Z",
                    "2026-09-30T15:22:09.640Z",
                ),
            ],
        },
        "Amounts are in pounds, not pence.",
    )


# --- Zendesk ----------------------------------------------------------------------------

ZENDESK = "https://harbourpine.zendesk.com/api/v2"


def zendesk():
    fixture(
        "ZENDESK_GET_TICKET",
        {"ticket_id": 35436},
        {
            "ticket": {
                "url": f"{ZENDESK}/tickets/35436",
                "id": 35436,
                "external_id": None,
                "via": {"channel": "email", "source": {"from": {}, "to": {}, "rel": None}},
                "created_at": "2026-12-15T08:21:47Z",
                "updated_at": "2026-12-18T16:09:30Z",
                "generated_timestamp": unix("2026-12-18T16:09:30"),
                "type": "problem",
                "subject": "Invoices are sent twice",
                "raw_subject": "Invoices are sent twice",
                "description": "Two of our customers got the same invoice twice on 14 December.",
                "priority": "urgent",
                "status": "pending",
                "recipient": "support@harbourpine.example",
                "requester_id": 20978392114,
                "submitter_id": 20978392114,
                "assignee_id": 23532300871,
                "organization_id": 50997400236,
                "group_id": 98738200455,
                "collaborator_ids": [],
                "follower_ids": [],
                "email_cc_ids": [],
                "forum_topic_id": 0,
                "problem_id": None,
                "has_incidents": True,
                "is_public": True,
                "due_at": None,
                "tags": ["billing", "enterprise"],
                "custom_fields": [
                    {"id": 27642118, "value": "billing"},
                    {"id": 27648204, "value": None},
                ],
                "satisfaction_rating": {"score": "unoffered"},
                "sharing_agreement_ids": [],
                "custom_status_id": 4419230087,
                "fields": [
                    {"id": 27642118, "value": "billing"},
                    {"id": 27648204, "value": None},
                ],
                "followup_ids": [],
                "ticket_form_id": 360000417819,
                "brand_id": 360002155038,
                "allow_channelback": False,
                "allow_attachments": True,
                "from_messaging_channel": False,
            }
        },
        "Pending means that Zendesk is waiting for the requester.",
    )

    def comment(cid, author, body, created, public):
        return {
            "id": cid,
            "type": "Comment",
            "author_id": author,
            "body": body,
            "html_body": f'<div class="zd-comment" dir="auto"><p dir="auto">{body}</p></div>',
            "plain_body": body,
            "public": public,
            "attachments": [],
            "audit_id": cid - 41,
            "via": {"channel": "web", "source": {"from": {}, "to": {}, "rel": None}},
            "created_at": created,
            "metadata": {"system": {"client": "Mozilla/5.0"}, "custom": {}},
        }

    fixture(
        "ZENDESK_LIST_TICKET_COMMENTS",
        {"ticket_id": 35436},
        {
            "comments": [
                comment(
                    1274450091,
                    20978392114,
                    "Two of our customers got the same invoice twice on 14 December.",
                    "2026-12-15T08:21:47Z",
                    True,
                ),
                comment(
                    1274452230,
                    23532300871,
                    "Looks like the retry job ran twice. Don't promise a date yet.",
                    "2026-12-16T10:02:19Z",
                    False,
                ),
                comment(
                    1274459917,
                    23532300871,
                    "We found the cause and a fix is being tested. Can you send us the two "
                    "invoice numbers?",
                    "2026-12-18T16:09:30Z",
                    True,
                ),
            ],
            "next_page": None,
            "previous_page": None,
            "count": 3,
        },
        "The second comment is an internal note.",
    )

    def minutes(calendar, business):
        return {"calendar": calendar, "business": business}

    fixture(
        "ZENDESK_GET_TICKET_METRICS",
        {"ticket_id": 35398},
        {
            "ticket_metric": {
                "url": f"{ZENDESK}/ticket_metrics/360210094417",
                "id": 360210094417,
                "ticket_id": 35398,
                "created_at": "2026-12-14T09:30:00Z",
                "updated_at": "2026-12-17T13:15:00Z",
                "group_stations": 1,
                "assignee_stations": 2,
                "reopens": 1,
                "replies": 4,
                "assignee_updated_at": "2026-12-17T13:15:00Z",
                "requester_updated_at": "2026-12-17T11:42:00Z",
                "status_updated_at": "2026-12-17T13:15:00Z",
                "initially_assigned_at": "2026-12-14T09:55:00Z",
                "assigned_at": "2026-12-15T10:20:00Z",
                "solved_at": "2026-12-17T13:15:00Z",
                "latest_comment_added_at": "2026-12-17T13:15:00Z",
                "reply_time_in_minutes": minutes(95, 95),
                "first_resolution_time_in_minutes": minutes(1530, 540),
                "full_resolution_time_in_minutes": minutes(4545, 1665),
                "agent_wait_time_in_minutes": minutes(1210, 430),
                "requester_wait_time_in_minutes": minutes(3335, 1235),
                "on_hold_time_in_minutes": minutes(0, 0),
            }
        },
        "Durations are in minutes, counted over all hours and over business hours.",
    )


# --- Intercom (held out) -------------------------------------------------------------------


def intercom():
    # The example has two keys and several nulls that the schema doesn't allow.
    conversation = without_nulls(
        without(example("intercom", "get /conversations/{conversation_id}"), "topics", "ticket"),
        "ai_agent",
        "assigned_to",
        "email_message_metadata",
        "event_details",
    )
    agent = {
        "type": "admin",
        "id": "991267645",
        "name": "Mara Lind",
        "email": "mara.lind@harbourpine.example",
    }
    guest = {
        "type": "user",
        "id": "6762f1261bb69f9f2193bba7",
        "name": "Noor Haddad",
        "email": "noor.haddad@brightwell.example",
    }

    def part(number, body, author, at, part_type="comment", state="open"):
        base = conversation["conversation_parts"]["conversation_parts"][0]
        return base | {
            "id": str(27100440 + number),
            "part_type": part_type,
            "body": body and f"<p>{body}</p>",
            "created_at": at,
            "updated_at": at,
            "notified_at": at,
            "author": author,
            "external_id": None,
            "state": state,
            "tags": [],
        }

    fixture(
        "INTERCOM_GET_CONVERSATION",
        {"conversation_id": "215470018803"},
        merge(
            conversation,
            {
                "id": "215470018803",
                "created_at": unix("2026-12-17T09:14:20"),
                "updated_at": unix("2026-12-18T15:40:09"),
                "snoozed_until": unix("2026-12-21T09:00:00"),
                "source": {
                    "id": "403918334",
                    "delivered_as": "customer_initiated",
                    "body": "<p>Can we move our workspace to the EU region?</p>",
                    "author": guest,
                },
                "contacts": {
                    "contacts": [{"type": "contact", "id": guest["id"], "external_id": "bw-70"}]
                },
                "first_contact_reply": {
                    "created_at": unix("2026-12-17T09:14:20"),
                    "type": "conversation",
                    "url": None,
                },
                "admin_assignee_id": int(agent["id"]),
                "open": True,
                "state": "snoozed",
                "read": True,
                "title": "Move to the EU region",
                "tags": {"tags": []},
                "conversation_parts": {
                    "conversation_parts": [
                        part(
                            1,
                            "Yes. The move takes about two hours, and you can't sign in while "
                            "it runs. Which day suits you?",
                            agent,
                            unix("2026-12-17T10:02:41"),
                        ),
                        part(
                            2,
                            "Tuesday 22 December after 18:00 would be best.",
                            guest,
                            unix("2026-12-18T15:31:55"),
                        ),
                        part(
                            3,
                            None,
                            agent,
                            unix("2026-12-18T15:40:09"),
                            part_type="snoozed",
                            state="snoozed",
                        ),
                    ],
                    "total_count": 3,
                },
            },
        ),
        "Snoozed until Monday. The day is the customer's request, not a booking.",
        example=True,
    )
    ticket = example("intercom", "get /tickets/{ticket_id}")
    state = {
        "id": "8541",
        "category": "waiting_on_customer",
        "internal_label": "Waiting on customer",
        "external_label": "Waiting for you",
    }
    change = ticket["ticket_parts"]["ticket_parts"][0]
    fixture(
        "INTERCOM_GET_TICKET",
        {"ticket_id": "631204"},
        replace_text(
            merge(
                without(ticket, "ticket_type"),
                {
                    "id": "631204",
                    "ticket_id": "1187",
                    "ticket_attributes": {
                        "_default_title_": "Password reset email never arrives",
                        "_default_description_": "No email after three tries, spam checked.",
                    },
                    "ticket_state": state,
                    "contacts": {
                        "contacts": [{"type": "contact", "id": guest["id"], "external_id": "bw-70"}]
                    },
                    "admin_assignee_id": agent["id"],
                    "created_at": unix("2026-12-15T13:27:00"),
                    "updated_at": unix("2026-12-17T08:58:12"),
                    "category": "Customer",
                    "ticket_parts": {
                        "ticket_parts": [
                            change
                            | {
                                "id": "1850331",
                                "previous_ticket_state": "submitted",
                                "ticket_state": "waiting_on_customer",
                                "created_at": unix("2026-12-17T08:58:12"),
                                "updated_at": unix("2026-12-17T08:58:12"),
                                "author": agent,
                            }
                        ]
                    },
                },
            ),
            {"test-integration": "helpdesk"},
        ),
        "Waiting for the customer.",
        example=True,
    )
    fixture(
        "INTERCOM_SEARCH_CONTACTS",
        {"query": {"field": "email", "operator": "=", "value": guest["email"]}},
        {
            "type": "list",
            "data": [
                {
                    "type": "contact",
                    "id": guest["id"],
                    "workspace_id": "hp48120",
                    "external_id": "bw-70",
                    "role": "user",
                    "email": guest["email"],
                    "phone": None,
                    "name": guest["name"],
                    "avatar": None,
                    "owner_id": None,
                    "has_hard_bounced": False,
                    "marked_email_as_spam": False,
                    "unsubscribed_from_emails": True,
                    "created_at": unix("2025-03-02T11:00:04"),
                    "updated_at": unix("2026-12-18T15:31:55"),
                    "signed_up_at": unix("2025-03-02T11:04:30"),
                    "last_seen_at": unix("2026-12-18T15:32:20"),
                    "last_replied_at": unix("2026-12-18T15:31:55"),
                    "last_contacted_at": unix("2026-12-17T10:02:41"),
                    "last_email_opened_at": None,
                    "last_email_clicked_at": None,
                    "language_override": None,
                    "browser": "chrome",
                    "browser_version": "142.0.0.0",
                    "browser_language": "en",
                    "os": "OS X 10.15.7",
                    "location": {
                        "type": "location",
                        "country": "United Kingdom",
                        "region": "England",
                        "city": "Leeds",
                    },
                    "custom_attributes": {"plan": "Growth", "seats": 12},
                }
            ],
            "total_count": 1,
            "pages": {"type": "pages", "page": 1, "per_page": 50, "total_pages": 1},
        },
    )


# --- GitHub ---------------------------------------------------------------------------------

GITHUB_NAMES = {
    "octocat/Hello-World": "harbourpine/tidepool",
    "Hello-World": "tidepool",
    "octo-org/octo-repo": "harbourpine/tidepool",
    "octo-org": "harbourpine",
    "octo-repo": "tidepool",
    "https://github.com/images/error/octocat_happy.gif": "https://avatars.githubusercontent.com/u/91",
    "octocat": "mara-lind",
    "Octo Cat": "Mara Lind",
    "mara-lind@github.com": "mara.lind@harbourpine.example",
    "milestones/v1.0": "milestones/1",
}
REPO = {"owner": "harbourpine", "repo": "tidepool"}


def github_user(login, number, template):
    return replace_text(template, {"mara-lind": login}) | {"id": number}


def github():
    def get(operation):
        return replace_text(example("github", operation), GITHUB_NAMES)

    repo = "/repos/{owner}/{repo}"
    issue = replace_text(get(f"get {repo}/issues/{{issue_number}}"), {"1347": "482"})
    mara = github_user("mara-lind", 910233, issue["user"])
    tomas = github_user("tomas-e", 774120, issue["user"])
    milestone = {
        "title": "v2.4",
        "description": "January release",
        "open_issues": 4,
        "closed_issues": 11,
        "created_at": "2026-11-30T09:00:00Z",
        "updated_at": "2026-12-18T11:20:00Z",
        "closed_at": None,
        "due_on": "2027-01-15T08:00:00Z",
    }
    fixture(
        "GITHUB_GET_ISSUE",
        REPO | {"issue_number": 482},
        merge(
            without(issue, "closed_by", "pull_request"),
            {
                "id": 2741980033,
                "number": 482,
                "title": "Sync stops after the laptop wakes from sleep",
                "body": "Steps: start a sync, close the lid for a minute, open it again.",
                "state": "open",
                "state_reason": None,
                "locked": False,
                "active_lock_reason": None,
                "user": tomas,
                "assignee": mara,
                "assignees": [mara],
                "milestone": milestone,
                "comments": 6,
                "created_at": "2026-12-09T14:33:12Z",
                "updated_at": "2026-12-18T11:20:00Z",
                "closed_at": None,
            },
        ),
        "Open, assigned, and due in the January milestone.",
        example=True,
    )
    pull = replace_text(get(f"get {repo}/pulls/{{pull_number}}"), {"1347": "497"})
    # Required by the schema, but missing from the example.
    pull["labels"] = [
        {**label, "archived_at": None, "archived_by": None} for label in pull["labels"]
    ]
    pull["requested_teams"] = []
    fixture(
        "GITHUB_GET_PULL_REQUEST",
        REPO | {"pull_number": 497},
        merge(
            pull,
            {
                "id": 2298104417,
                "number": 497,
                "title": "Reconnect the sync after sleep",
                "body": "Fixes #482.",
                "state": "open",
                "locked": False,
                "active_lock_reason": None,
                "user": mara,
                "assignee": mara,
                "assignees": [mara],
                "requested_reviewers": [tomas],
                "milestone": milestone,
                "created_at": "2026-12-16T10:11:40Z",
                "updated_at": "2026-12-18T17:48:03Z",
                "closed_at": None,
                "merged_at": None,
                "merged": False,
                "merged_by": None,
                "draft": False,
                "mergeable": False,
                "rebaseable": False,
                "mergeable_state": "dirty",
                "comments": 2,
                "review_comments": 5,
                "commits": 4,
                "additions": 131,
                "deletions": 27,
                "changed_files": 6,
            },
        ),
        "Open with merge conflicts: that is what mergeable_state dirty means. "
        "A long response, most of it links.",
        example=True,
    )
    runs = get(f"get {repo}/actions/runs")

    def run(number, title, status, conclusion, created, updated, attempt=1):
        rid = 20433642000 + number
        return merge(
            replace_text(runs["workflow_runs"][0], {"30433642": str(rid)}),
            {
                "id": rid,
                "head_commit": {"message": title, "timestamp": created},
                "run_number": number,
                "display_title": title,
                "status": status,
                "conclusion": conclusion,
                "created_at": created,
                "updated_at": updated,
                "run_started_at": created,
                "run_attempt": attempt,
                "head_branch": "main",
            },
        )

    fixture(
        "GITHUB_LIST_WORKFLOW_RUNS",
        REPO | {"branch": "main", "per_page": 2},
        {
            "total_count": 563,
            "workflow_runs": [
                run(
                    563,
                    "Update the sync client",
                    "in_progress",
                    None,
                    "2026-12-19T08:51:07Z",
                    "2026-12-19T08:53:40Z",
                ),
                run(
                    562,
                    "Bump the parser",
                    "completed",
                    "failure",
                    "2026-12-18T16:30:22Z",
                    "2026-12-18T16:42:58Z",
                    attempt=2,
                ),
            ],
        },
        "One run in progress, and one that failed on its second attempt.",
        example=True,
    )
    release = get(f"get {repo}/releases/latest")
    fixture(
        "GITHUB_GET_LATEST_RELEASE",
        REPO,
        merge(
            replace_text(release, {"v1.0.0": "v2.3.1"}),
            {
                "id": 189302214,
                "name": "2.3.1",
                "body": "- Fixes a crash on Windows 10\n- Drops support for macOS 12",
                "created_at": "2026-12-02T12:05:19Z",
                "published_at": "2026-12-03T09:00:00Z",
                "assets": [
                    release["assets"][0]
                    | {
                        "name": "tidepool-2.3.1.zip",
                        "label": None,
                        "size": 48234496,
                        "download_count": 1312,
                        "created_at": "2026-12-03T08:41:00Z",
                        "updated_at": "2026-12-03T08:41:05Z",
                    }
                ],
            },
        ),
        "Built one day and published the next. The file size is in bytes.",
        example=True,
    )


def sources() -> str:
    """The table of where each action's structure comes from."""
    lines = [
        "# Sources of the fixtures",
        "",
        "Generated by `scripts/build_fixtures.py`. The structure of each action result follows "
        "the operation listed here. The values are made up.",
        "",
        "| Action | Fixtures | Published operation | Spec | Starts from | Held out |",
        "|---|---|---|---|---|---|",
    ]
    for action in load_actions().actions:
        made = [f for f in FIXTURES if f["action"] == action.action]
        lines.append(
            f"| `{action.action}` | {len(made)} | `{action.operation}` | {action.spec} "
            f"| {made[0]['based_on'].capitalize()} | {'Yes' if action.held_out else 'No'} |"
        )
    lines += [
        "",
        "## Specs",
        "",
        "| Spec | Version | License | Address |",
        "|---|---|---|---|",
    ]
    for name, item in load_specs().items():
        lines.append(f"| {name} | {item.version} | {item.license} | <{item.url}> |")
    lines += [
        "",
        "The SHA-256 of each spec is in `config/specs.yaml`.",
        "",
        "## Where the fixtures depart from a source",
        "",
        "- **Cal.com, `CALCOM_LIST_SLOTS`:** the spec's schema leaves out the `status` and `data` "
        "wrapper that its own example shows. The fixture follows the example.",
        "- **Stripe:** the examples include preview fields that the public schema leaves out. The "
        "fixtures leave them out too.",
        "- **Intercom, `INTERCOM_GET_CONVERSATION`:** the example has nulls and two keys that the "
        "schema doesn't allow. The fixture leaves them out.",
        "- **All:** where a schema says that exactly one of several options must match, the checks "
        "accept any match, because the published options overlap.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    for build in (
        google_calendar,
        calendly,
        calcom,
        stripe_apps,
        shopify,
        paddle,
        hubspot,
        zendesk,
        intercom,
        github,
    ):
        build()

    actions = {a.action: a for a in load_actions().actions}
    failed = False
    for item in FIXTURES:
        app = actions[item["action"]].app
        found = problems(item["response"], load_schema(app, item["action"]))
        if found:
            failed = True
            print(f"{item['id']} doesn't match its published structure:")
            print("\n".join(f"  {p}" for p in found[:12]))
    if failed:
        sys.exit("Nothing was written.")
    for item in FIXTURES:
        app, number = actions[item["action"]].app, item["id"].split("/")[1]
        target = FIXTURES_DIR / app / item["action"] / f"{number}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(item, indent=2, ensure_ascii=False) + "\n")
    (FIXTURES_DIR / "SOURCES.md").write_text(sources())
    print(f"wrote {len(FIXTURES)} fixtures for {len({f['action'] for f in FIXTURES})} actions")


if __name__ == "__main__":
    main()
