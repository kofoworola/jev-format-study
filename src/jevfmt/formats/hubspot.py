from jevfmt.formats.rules import Context, Implied, MoneyField, Rules

STAGES = {
    "appointmentscheduled": "first meeting booked, still open",
    "contractsent": "contract sent, waiting for a signature",
    "closedwon": "closed, won",
    "closedlost": "closed, lost",
}


def ticket(r, ctx: Context) -> Implied:
    return []


def contacts(r, ctx: Context) -> Implied:
    return [("number of contacts found", r["total"])]


def deals(r, ctx: Context) -> Implied:
    facts: Implied = [("number of deals found", r["total"]), ("number listed", len(r["results"]))]
    for d in r["results"]:
        p = d["properties"]
        facts.append((p["dealname"], STAGES.get(p["dealstage"], p["dealstage"])))
    return facts


RULES = Rules(
    noise=frozenset(
        "id hs_object_id url archived createdAt updatedAt hubspot_owner_id hs_pipeline pipeline "
        "after correlationId category".split()
    ),
    money={"properties.amount": MoneyField(False, "GBP")},
    is_error=lambda r: r.get("status") == "error",
    implied={
        "HUBSPOT_GET_TICKET": ticket,
        "HUBSPOT_SEARCH_CONTACTS": contacts,
        "HUBSPOT_SEARCH_DEALS": deals,
    },
)
