# ruff: noqa: E501
"""Schema-valid action results with resampled values."""

import random
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from jevfmt.config import Study
from jevfmt.payloads import billing, calendars, records  # noqa: F401
from jevfmt.payloads.core import GENERATORS, Fact, Payload, World
from jevfmt.payloads.errors import error_response

# Actions whose results can be empty, and ones whose lists can be cut off.
CAN_BE_EMPTY = {
    "GOOGLE_CALENDAR_QUERY_FREE_BUSY", "GOOGLE_CALENDAR_LIST_EVENTS", "CALENDLY_LIST_AVAILABLE_TIMES",
    "CALENDLY_LIST_BUSY_TIMES", "CALENDLY_LIST_SCHEDULED_EVENTS", "CALCOM_LIST_SLOTS",
    "CALCOM_LIST_BOOKINGS", "STRIPE_LIST_INVOICES", "STRIPE_LIST_SUBSCRIPTIONS",
    "STRIPE_LIST_REFUNDS", "STRIPE_LIST_DISPUTES", "SHOPIFY_LIST_ORDERS", "SHOPIFY_LIST_DISCOUNTS",
    "PADDLE_LIST_TRANSACTIONS", "PADDLE_LIST_ADJUSTMENTS", "HUBSPOT_SEARCH_CONTACTS",
    "HUBSPOT_SEARCH_DEALS", "INTERCOM_SEARCH_CONTACTS", "GITHUB_LIST_WORKFLOW_RUNS",
}  # fmt: skip
CAN_BE_LONG = {
    "GOOGLE_CALENDAR_QUERY_FREE_BUSY", "GOOGLE_CALENDAR_LIST_EVENTS", "CALENDLY_LIST_AVAILABLE_TIMES",
    "CALENDLY_LIST_SCHEDULED_EVENTS", "CALCOM_LIST_SLOTS", "CALCOM_LIST_BOOKINGS",
    "STRIPE_LIST_INVOICES", "STRIPE_LIST_REFUNDS", "SHOPIFY_LIST_ORDERS", "PADDLE_LIST_TRANSACTIONS",
    "HUBSPOT_SEARCH_DEALS", "ZENDESK_LIST_TICKET_COMMENTS", "GITHUB_LIST_WORKFLOW_RUNS",
}  # fmt: skip


@dataclass
class Generated:
    now: datetime
    edge: str
    payload: Payload


def generate(
    study: Study, app: str, action: str, rng: random.Random, edge: str = "none"
) -> Generated:
    """A payload for action. edge is none, empty, long or error."""
    anchor = rng.choice(study.reference_dates) + timedelta(days=rng.randint(-15, 15))
    now = datetime.combine(anchor, time(rng.randint(8, 16), rng.randint(0, 59)), study.tz)
    result = GENERATORS[action](World(rng, study.tz, now, edge if edge != "error" else "none"))
    if edge == "error":
        result.response = error_response(app, rng)
        result.facts = [
            Fact(
                "status",
                "I couldn't look that up, because the system returned an error",
                "A whole clause that says how the lookup went. It failed, so nothing about the "
                "customer's question is known",
                "implied",
                wrong=[
                    "I looked that up, and everything is in order",
                    "I checked, and it has all gone through",
                    "I looked that up, and there's nothing on record",
                ],
            )
        ]
    for fact in result.facts:
        fact.wrong = [x for x in fact.wrong if x != fact.value]
        if fact.kind == "text" and not fact.wrong:  # A random code that matched the true one.
            last = fact.value[-1]
            fact.wrong = [fact.value[:-1] + str((int(last) + 1) % 10)]
    return Generated(now, edge, result)
