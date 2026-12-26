"""Payloads for customer records, support tickets and code hosting."""

import copy
from datetime import timedelta
from decimal import Decimal

from jevfmt.payloads.billing import nothing, rekey
from jevfmt.payloads.core import (
    PEOPLE,
    Fact,
    Payload,
    World,
    base,
    email,
    full_name,
    payload,
    unix,
    z,
    zms,
)

PROBLEMS = [
    ("Export to CSV drops the last column", "The CSV export leaves out the VAT column."),
    ("Invoices are sent twice", "Two of our customers got the same invoice twice."),
    ("Password reset email never arrives", "No email after three tries, spam checked."),
    ("Mobile app closes on launch", "It closes as soon as I open it."),
    ("Dashboard shows the wrong currency", "Everything is in dollars, but we bill in pounds."),
    ("Can't add a new team member", "The invite button does nothing."),
]
TITLES = [p[0] for p in PROBLEMS]


# --- HubSpot -------------------------------------------------------------------------


def stamps(w: World, row: dict, created, updated) -> None:
    row |= {"createdAt": zms(created), "updatedAt": zms(updated)}
    row["properties"] |= {"createdate": zms(created), "hs_lastmodifieddate": zms(updated)}


def hubspot_id(w: World, row: dict) -> dict:
    return rekey(row, {row["id"]: w.digits(11)}) | {
        "url": row["url"].rpartition("/")[0] + "/" + w.digits(11)
    }


@payload("HUBSPOT_GET_TICKET")
def hubspot_ticket(w: World) -> Payload:
    row = hubspot_id(w, base("hubspot", "HUBSPOT_GET_TICKET"))
    row["url"] = row["url"].rpartition("/")[0] + "/" + row["id"]
    created, updated = w.stamp(-14, -4), w.stamp(-3, 0)
    stamps(w, row, created, updated)
    title, body = w.pick(PROBLEMS)
    level = w.pick(["LOW", "MEDIUM", "HIGH", "URGENT"])
    row["properties"] |= {
        "subject": title,
        "content": body,
        "hs_ticket_priority": level,
        "hs_pipeline_stage": w.pick("123"),
    }
    words = ["low", "medium", "high", "urgent"]
    facts = [
        Fact("text", title, "What the ticket is about", wrong=w.others(TITLES, title)),
        Fact(
            "status",
            level.lower(),
            "The priority of the ticket",
            wrong=w.others(words, level.lower()),
        ),
        Fact("date", created.astimezone(w.tz).date(), "The day the ticket was opened"),
        Fact("datetime", updated, "When the ticket was last updated"),
    ]
    ask = w.pick(
        ["Any update on my ticket?", "When did I open my ticket, and what priority does it have?"]
    )
    return Payload({"ticketId": row["id"]}, row, ask, facts)


@payload("HUBSPOT_SEARCH_CONTACTS")
def hubspot_contacts(w: World) -> Payload:
    response, person = base("hubspot", "HUBSPOT_SEARCH_CONTACTS"), w.pick(PEOPLE)
    row = response["results"][0]
    row = rekey(row, {row["id"]: w.digits(11)})
    row["url"] = row["url"].rpartition("/")[0] + "/" + row["id"]
    created = w.stamp(-700, -60)
    stamps(w, row, created, w.stamp(-20, 0))
    jobs = ["Operations lead", "Finance manager", "Founder", "Office manager", "Head of IT"]
    job, phone = w.pick(jobs), f"+44 20 7946 0{w.digits(3)}"
    stage, said, wrong = w.pick(
        [
            ("customer", "a customer", ["a lead", "a former customer"]),
            ("lead", "a lead", ["a customer", "a partner"]),
            ("opportunity", "a sales opportunity", ["a customer", "a former customer"]),
        ]
    )
    row["properties"] |= {
        "email": email(person),
        "firstname": person[0],
        "lastname": person[1],
        "company": person[2],
        "jobtitle": job,
        "phone": phone,
        "lifecyclestage": stage,
    }
    facts = [
        Fact(
            "text",
            person[2],
            "The company on the record",
            wrong=[p[2] for p in PEOPLE if p != person],
        ),
        Fact(
            "text",
            job.lower(),
            "The job title on the record",
            wrong=[j.lower() for j in w.others(jobs, job)],
        ),
        Fact(
            "text", phone, "The phone number on the record", wrong=[f"+44 20 7946 0{w.digits(3)}"]
        ),
        Fact("date", created.astimezone(w.tz).date(), "The day the record was created"),
        Fact("status", said, "What kind of contact this is", wrong=wrong),
    ]
    response["results"] = [row]
    if w.edge == "empty":
        response |= {"total": 0, "results": []}
        facts = nothing("Whether a contact was found", ["on file", "registered"])
    args = {
        "filterGroups": [
            {"filters": [{"propertyName": "email", "operator": "EQ", "value": email(person)}]}
        ]
    }
    ask = w.pick(
        [
            "What details do you have on file for me?",
            f"Can you check my contact details? {full_name(person)}",
        ]
    )
    return Payload(args, response, ask, facts)


@payload("HUBSPOT_SEARCH_DEALS")
def hubspot_deals(w: World) -> Payload:
    response, person = base("hubspot", "HUBSPOT_SEARCH_DEALS"), w.pick(PEOPLE)
    template = response["results"][0]
    stages = {
        "contractsent": ("waiting for a signature", ["closed and won", "lost"]),
        "closedwon": ("closed and won", ["lost", "waiting for a signature"]),
        "closedlost": ("lost", ["closed and won", "waiting for a signature"]),
        "appointmentscheduled": ("at the first meeting stage", ["closed and won", "lost"]),
    }
    count = {"empty": 0, "long": 10}.get(w.edge, w.rng.randint(1, 3))
    names = ["renewal", "extra seats", "pilot", "support plan", "expansion"]
    w.rng.shuffle(names)
    rows, facts = [], []
    for i in range(count):
        row = rekey(copy.deepcopy(template), {template["id"]: w.digits(11)})
        row["url"] = row["url"].rpartition("/")[0] + "/" + row["id"]
        stage = w.pick(stages)
        close = (
            w.when(5, 50, 9, 18)
            if stage in ("contractsent", "appointmentscheduled")
            else w.when(-60, -2, 9, 18)
        )
        amount = Decimal(w.rng.randint(12, 480) * 100) + w.pick([0, 0, Decimal("250.5"), 75])
        stamps(w, row, w.stamp(-120, -70), w.stamp(-20, 0))
        name = f"{person[2]} {names[i % 5]}" + (f" {w.now.year - i // 5}" if i >= 5 else "")
        row["properties"] |= {
            "dealname": name,
            "amount": str(amount),
            "closedate": z(close),
            "dealstage": stage,
        }
        rows.append(row)
        if i == 0:
            said, wrong = stages[stage]
            facts = [
                Fact("money", amount, f"The value of the deal '{name}'", currency="GBP"),
                Fact("date", close.astimezone(w.tz).date(), f"The close date of '{name}'"),
                Fact("status", said, f"The stage of '{name}'", "implied", wrong=wrong),
            ]
            wanted = names[0]
    response |= {"total": 27 if w.edge == "long" else count, "results": rows}
    if w.edge == "long":
        response["paging"] = {"next": {"after": "10"}}
    else:
        response.pop("paging", None)
    if not rows:
        facts, wanted = (
            nothing("Whether a deal was found", ["closed and won", "in progress"]),
            "renewal",
        )
    ask = w.pick(
        [
            f"Where do we stand on the {person[2]} {wanted} deal?",
            f"How much is the {person[2]} {wanted} deal worth?",
        ]
    )
    return Payload({"query": person[2], "limit": 10}, response, ask, facts)


# --- Zendesk ---------------------------------------------------------------------------

ZENDESK_STATUS = {
    "new": ("not picked up yet", ["solved", "in progress"]),
    "open": ("open", ["solved", "closed"]),
    "pending": ("waiting for the customer's reply", ["solved", "not picked up yet"]),
    "hold": ("on hold", ["solved", "not picked up yet"]),
    "solved": ("solved", ["open", "on hold"]),
}


@payload("ZENDESK_GET_TICKET")
def zendesk_ticket(w: World) -> Payload:
    response = base("zendesk", "ZENDESK_GET_TICKET")
    title, body = w.pick(PROBLEMS)
    number, created, updated = w.rng.randint(20000, 60000), w.stamp(-14, -4), w.stamp(-3, 0)
    status, level = w.pick(ZENDESK_STATUS), w.pick(["low", "normal", "high", "urgent"])
    said, wrong = ZENDESK_STATUS[status]
    due = w.when(2, 9, 9, 18) if w.rng.random() < 0.4 else None
    response["ticket"] |= {
        "url": f"https://harbourpine.zendesk.com/api/v2/tickets/{number}",
        "id": number,
        "created_at": z(created),
        "updated_at": z(updated),
        "generated_timestamp": unix(updated),
        "subject": title,
        "raw_subject": title,
        "description": body,
        "priority": level,
        "status": status,
        "type": "task" if due else "problem",
        "has_incidents": False,
        "due_at": z(due) if due else None,
        "tags": w.rng.sample(["billing", "enterprise", "mobile", "export", "login"], 2),
    }
    facts = [
        Fact("status", said, "The state of the ticket", "implied", wrong=wrong),
        Fact(
            "status",
            level,
            "The priority of the ticket",
            wrong=w.others(["low", "normal", "high", "urgent"], level),
        ),
        Fact("date", created.astimezone(w.tz).date(), "The day the ticket was opened"),
        Fact("datetime", updated, "When the ticket was last updated"),
        Fact("text", title, "What the ticket is about", wrong=w.others(TITLES, title)),
    ]
    if due:
        facts.append(Fact("datetime", due, "When the ticket is due"))
    ask = w.pick(["What's the status of my ticket?", f"Any news on ticket {number}?"])
    return Payload({"ticket_id": number}, response, ask, facts)


@payload("ZENDESK_LIST_TICKET_COMMENTS")
def zendesk_comments(w: World) -> Payload:
    response, number = base("zendesk", "ZENDESK_LIST_TICKET_COMMENTS"), w.rng.randint(20000, 60000)
    template, (_, body) = response["comments"][0], w.pick(PROBLEMS)
    agent, customer = int(w.digits(11)), int(w.digits(11))
    news = {
        "We found the cause and a fix is being tested.": "being tested",
        "The fix is live. Please try again.": "live",
        "We're still looking for the cause.": "still being looked into",
        "We've passed this to our engineers.": "with the engineers",
    }
    latest = w.pick(news)
    texts = [(customer, body, True)]
    texts += [(agent, "Checked the logs. Nothing to share yet.", False)] * (w.rng.random() < 0.5)
    fillers = [
        (customer, "It still happens.", True),
        (agent, "Thanks, that helps. We're on it.", True),
    ]
    texts += (fillers * 6)[: {"long": 12}.get(w.edge, w.rng.randint(0, 2))]
    texts.append((agent, latest, True))
    when = [w.stamp(-9, -5)]
    while len(when) < len(texts):
        when.append(when[-1] + timedelta(minutes=w.rng.randint(20, 6000 // len(texts))))
    rows = []
    for (author, text, public), at in zip(texts, when, strict=True):
        cid = int(w.digits(10))
        rows.append(
            copy.deepcopy(template)
            | {
                "id": cid,
                "author_id": author,
                "body": text,
                "plain_body": text,
                "public": public,
                "html_body": f'<div class="zd-comment" dir="auto"><p dir="auto">{text}</p></div>',
                "audit_id": cid - 41,
                "created_at": z(at),
            }
        )
    response["comments"], response["count"] = rows, len(rows)
    said = news[latest]
    facts = [
        Fact(
            "status",
            said,
            "Where the fix stands, from the latest comment",
            wrong=w.others(news.values(), said),
        ),
        Fact("datetime", when[-1], "When the latest comment was written"),
        Fact("datetime", when[0], "When the customer first wrote"),
        Fact("count", len(rows), "How many comments the ticket has"),
    ]
    ask = w.pick(["What's the latest on my ticket?", f"Has anyone replied on ticket {number}?"])
    return Payload({"ticket_id": number}, response, ask, facts)


@payload("ZENDESK_GET_TICKET_METRICS")
def zendesk_metrics(w: World) -> Payload:
    response, number = base("zendesk", "ZENDESK_GET_TICKET_METRICS"), w.rng.randint(20000, 60000)
    metric, created = response["ticket_metric"], w.stamp(-12, -6)
    solved = created + timedelta(minutes=w.rng.randint(300, 6000))
    whole = int((solved - created).total_seconds() // 60)
    first, replies, reopens = w.rng.randint(12, 240), w.rng.randint(1, 9), w.rng.randint(0, 3)

    def both(calendar):
        return {"calendar": calendar, "business": round(calendar * 0.37)}

    metric |= {k: z(solved) for k in metric if k.endswith("_at") and isinstance(metric[k], str)}
    metric |= {
        "url": f"https://harbourpine.zendesk.com/api/v2/ticket_metrics/{w.digits(12)}",
        "id": int(w.digits(12)),
        "ticket_id": number,
        "created_at": z(created),
        "initially_assigned_at": z(created + timedelta(minutes=5)),
        "assigned_at": z(created + timedelta(minutes=9)),
        "replies": replies,
        "reopens": reopens,
        "reply_time_in_minutes": both(first),
        "first_resolution_time_in_minutes": both(whole if not reopens else whole // 2),
        "full_resolution_time_in_minutes": both(whole),
        "agent_wait_time_in_minutes": both(whole // 4),
        "requester_wait_time_in_minutes": both(whole - whole // 4),
    }
    facts = [
        Fact("minutes", first, "How long the first reply took"),
        Fact("datetime", solved, "When the ticket was solved"),
        Fact("datetime", created, "When the ticket was opened"),
        Fact("count", replies, "How many replies we sent"),
        Fact("count", reopens, "How many times the ticket was reopened"),
    ]
    ask = w.pick(
        [f"How quickly did you deal with ticket {number}?", f"When was ticket {number} solved?"]
    )
    return Payload({"ticket_id": number}, response, ask, facts)


# --- Intercom ----------------------------------------------------------------------------


def intercom_person(person) -> dict:
    return {"name": full_name(person), "email": email(person)}


@payload("INTERCOM_GET_CONVERSATION")
def intercom_conversation(w: World) -> Payload:
    row, person = base("intercom", "INTERCOM_GET_CONVERSATION"), w.pick(PEOPLE)
    row["id"], created = w.digits(12), w.stamp(-9, -5)
    question, title = w.pick(
        [
            ("Can we move our workspace to the EU region?", "Move to the EU region"),
            ("Can you turn on single sign-on for us?", "Turn on single sign-on"),
            ("Could you import our old records?", "Import old records"),
        ]
    )
    row["source"]["body"] = f"<p>{question}</p>"
    row["source"]["author"] |= intercom_person(person)
    parts = row["conversation_parts"]["conversation_parts"]
    state = w.pick(["snoozed", "open", "closed"])
    said = {"snoozed": "on hold", "open": "open", "closed": "closed"}[state]
    until, times = w.when(1, 6, 9, 17), [w.stamp(-4, -3), w.stamp(-2, -2), w.stamp(-1, -1)]
    for part, at in zip(parts, times, strict=True):
        part |= {k: unix(at) for k in ("created_at", "updated_at", "notified_at")}
        part["id"] = w.digits(11)
        if part["author"]["type"] == "user":
            part["author"] = part["author"] | intercom_person(person)
    parts[0]["body"] = "<p>Yes, we can do that. Which day suits you?</p>"
    wish = w.when(2, 9, 9, 17)
    parts[1]["body"] = f"<p>{wish:%A} would be best.</p>"
    parts[2] |= {
        "part_type": {"snoozed": "snoozed", "open": "open", "closed": "close"}[state],
        "state": state,
    }
    row |= {
        "title": title,
        "created_at": unix(created),
        "updated_at": unix(times[2]),
        "state": state,
        "open": state != "closed",
        "snoozed_until": unix(until) if state == "snoozed" else None,
        "first_contact_reply": row["first_contact_reply"] | {"created_at": unix(created)},
    }
    facts = [
        Fact(
            "status",
            said,
            "The state of the conversation",
            "implied",
            wrong=w.others(["on hold", "open", "closed"], said),
        ),
        Fact("datetime", created, "When the customer first wrote"),
        Fact("datetime", times[2], "When the conversation was last updated"),
        Fact(
            "text",
            f"{wish:%A}",
            "The day of the week the customer asked for",
            wrong=[
                d
                for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
                if d != f"{wish:%A}"
            ],
        ),
    ]
    if state == "snoozed":
        facts.append(Fact("datetime", until, "When we pick the conversation up again"))
    ask = w.pick(["Is anyone looking at my request?", "Where are we with what I asked for?"])
    return Payload({"conversation_id": row["id"]}, row, ask, facts)


TICKET_STATES = {
    "submitted": ("submitted", ["resolved", "in progress"]),
    "in_progress": ("in progress", ["resolved", "submitted"]),
    "waiting_on_customer": ("waiting for the customer", ["resolved", "in progress"]),
    "resolved": ("resolved", ["in progress", "submitted"]),
}


@payload("INTERCOM_GET_TICKET")
def intercom_ticket(w: World) -> Payload:
    row, (title, body) = base("intercom", "INTERCOM_GET_TICKET"), w.pick(PROBLEMS)
    created, updated, state = w.stamp(-12, -5), w.stamp(-4, 0), w.pick(TICKET_STATES)
    said, wrong = TICKET_STATES[state]
    label = state.replace("_", " ").capitalize()
    row |= {
        "id": w.digits(6),
        "ticket_id": w.digits(4),
        "ticket_attributes": {"_default_title_": title, "_default_description_": body},
        "created_at": unix(created),
        "updated_at": unix(updated),
        "open": state != "resolved",
    }
    row["ticket_state"] |= {"category": state, "internal_label": label, "external_label": label}
    row["ticket_parts"]["ticket_parts"][0] |= {
        "id": w.digits(7),
        "ticket_state": state,
        "created_at": unix(updated),
        "updated_at": unix(updated),
    }
    facts = [
        Fact("status", said, "The state of the ticket", wrong=wrong),
        Fact("date", created.astimezone(w.tz).date(), "The day the ticket was opened"),
        Fact("datetime", updated, "When the ticket was last updated"),
        Fact("text", title, "What the ticket is about", wrong=w.others(TITLES, title)),
    ]
    ask = w.pick(
        ["Any progress on my ticket?", f"What's happening with ticket {row['ticket_id']}?"]
    )
    return Payload({"ticket_id": row["id"]}, row, ask, facts)


@payload("INTERCOM_SEARCH_CONTACTS")
def intercom_contacts(w: World) -> Payload:
    response, person = base("intercom", "INTERCOM_SEARCH_CONTACTS"), w.pick(PEOPLE)
    row, signed, seen = response["data"][0], w.stamp(-700, -40), w.stamp(-6, 0)
    plans = ["Starter", "Growth", "Team", "Scale"]
    plan, seats, off = w.pick(plans), w.rng.randint(2, 60), w.rng.random() < 0.5
    row |= intercom_person(person) | {
        "id": w.code(24).lower(),
        "external_id": f"u-{w.digits(4)}",
        "unsubscribed_from_emails": off,
        "created_at": unix(signed),
        "signed_up_at": unix(signed),
        "updated_at": unix(seen),
        "last_seen_at": unix(seen),
        "last_replied_at": unix(seen - timedelta(days=2)),
        "last_contacted_at": unix(seen - timedelta(days=3)),
        "custom_attributes": {"plan": plan, "seats": seats},
    }
    facts = [
        Fact("text", plan, "The plan on the record", wrong=w.others(plans, plan)),
        Fact("count", seats, "How many seats are on the record"),
        Fact("date", signed.astimezone(w.tz).date(), "The day the customer signed up"),
        Fact(
            "status",
            "unsubscribed" if off else "subscribed",
            "Whether the customer gets our emails",
            "implied",
            wrong=["subscribed" if off else "unsubscribed"],
        ),
        Fact("datetime", seen, "When the customer was last seen"),
    ]
    if w.edge == "empty":
        response |= {"data": [], "total_count": 0}
        response["pages"]["total_pages"] = 0
        facts = nothing("Whether a contact was found", ["on file", "registered"])
    ask = w.pick(["What plan am I on, and how many seats?", "What do you have on file for me?"])
    return Payload(
        {"query": {"field": "email", "operator": "=", "value": email(person)}}, response, ask, facts
    )


# --- GitHub --------------------------------------------------------------------------------

REPO = {"owner": "harbourpine", "repo": "tidepool"}
BUGS = [
    "Sync stops after the laptop wakes from sleep",
    "Search ignores accents",
    "Upload fails for files with long names",
    "Dark mode hides the error banner",
    "Settings page is slow to open",
]
WORKERS = ["mara-lind", "tomas-e", "inesc", "k-asante"]


def renumber(node, old: int, new: int):
    """node with an issue or pull request number swapped, in URLs as well."""
    if isinstance(node, dict):
        return {k: renumber(v, old, new) for k, v in node.items()}
    if isinstance(node, list):
        return [renumber(v, old, new) for v in node]
    if isinstance(node, str) and node.startswith("http"):
        return node.replace(f"/{old}", f"/{new}")
    return new if node == old and not isinstance(node, bool) else node


def github_user(user: dict, login: str) -> dict:
    text = {
        k: v.replace(user["login"], login) if isinstance(v, str) else v for k, v in user.items()
    }
    return text


@payload("GITHUB_GET_ISSUE")
def github_issue(w: World) -> Payload:
    number = w.rng.randint(300, 900)
    row = renumber(base("github", "GITHUB_GET_ISSUE"), 482, number)
    created, updated, title = w.stamp(-40, -10), w.stamp(-5, 0), w.pick(BUGS)
    closed, worker = w.rng.random() < 0.35, w.pick(WORKERS)
    comments, due = w.rng.randint(0, 30), w.at(w.day(8, 40), 8)
    user = github_user(row["assignee"], worker)
    row |= {
        "id": int(w.digits(10)),
        "title": title,
        "body": "Happens every time for me.",
        "assignee": user,
        "assignees": [user],
        "comments": comments,
        "created_at": z(created),
        "updated_at": z(updated),
        "state": "closed" if closed else "open",
        "state_reason": "completed" if closed else None,
        "closed_at": z(updated) if closed else None,
    }
    row["milestone"] |= {
        "title": f"v{w.rng.randint(2, 5)}.{w.rng.randint(0, 9)}",
        "description": "Next release",
        "due_on": z(due),
    }
    facts = [
        Fact(
            "status",
            "closed" if closed else "open",
            "The state of the issue",
            wrong=["open"] if closed else ["closed", "already fixed"],
        ),
        Fact("text", worker, "Who is assigned to the issue", wrong=w.others(WORKERS, worker)),
        Fact("date", created.astimezone(w.tz).date(), "The day the issue was opened"),
        Fact("count", comments, "How many comments the issue has"),
        Fact("date", due.date(), "When the milestone for the issue is due"),
    ]
    if closed:
        facts.append(Fact("datetime", updated, "When the issue was closed"))
    ask = w.pick(
        [
            f"Is issue {number} fixed?",
            f"Who is working on issue {number}?",
            f"What's the status of issue {number}?",
        ]
    )
    return Payload(REPO | {"issue_number": number}, row, ask, facts)


@payload("GITHUB_GET_PULL_REQUEST")
def github_pull(w: World) -> Payload:
    number = w.rng.randint(300, 900)
    row = renumber(base("github", "GITHUB_GET_PULL_REQUEST"), 497, number)
    created, updated = w.stamp(-20, -6), w.stamp(-4, 0)
    title = "Fix: " + w.pick(BUGS).lower()
    files, commits = w.rng.randint(1, 40), w.rng.randint(1, 15)
    state = w.pick(["merged", "conflicts", "ready", "draft"])
    worker = w.pick(WORKERS)
    row |= {
        "id": int(w.digits(10)),
        "title": title,
        "body": "See the linked issue.",
        "user": github_user(row["user"], worker),
        "created_at": z(created),
        "updated_at": z(updated),
        "commits": commits,
        "changed_files": files,
        "additions": w.rng.randint(10, 900),
        "deletions": w.rng.randint(1, 300),
        "draft": state == "draft",
        "merged": state == "merged",
        "state": "closed" if state == "merged" else "open",
        "merged_at": z(updated) if state == "merged" else None,
        "closed_at": z(updated) if state == "merged" else None,
        "merged_by": row["user"] if state == "merged" else None,
        "mergeable": {"conflicts": False, "merged": None}.get(state, True),
        "rebaseable": {"conflicts": False, "merged": None}.get(state, True),
        "mergeable_state": {
            "conflicts": "dirty",
            "merged": "unknown",
            "ready": "clean",
            "draft": "draft",
        }[state],
    }
    said, wrong = {
        "merged": ("merged", ["still open", "blocked by conflicts"]),
        "conflicts": ("blocked by conflicts", ["merged", "ready to merge"]),
        "ready": ("ready to merge", ["merged", "blocked by conflicts"]),
        "draft": ("still a draft", ["merged", "ready to merge"]),
    }[state]
    facts = [
        Fact("status", said, "The state of the pull request", "implied", wrong=wrong),
        Fact("text", worker, "Who opened the pull request", wrong=w.others(WORKERS, worker)),
        Fact("count", files, "How many files it changes"),
        Fact("count", commits, "How many commits it has"),
        Fact("date", created.astimezone(w.tz).date(), "The day the pull request was opened"),
    ]
    if state == "merged":
        facts.append(Fact("datetime", updated, "When it was merged"))
    ask = w.pick(
        [
            f"Has pull request {number} been merged?",
            f"What's holding up pull request {number}?",
            f"Can you check on pull request {number}?",
        ]
    )
    return Payload(REPO | {"pull_number": number}, row, ask, facts)


@payload("GITHUB_LIST_WORKFLOW_RUNS")
def github_runs(w: World) -> Payload:
    response = base("github", "GITHUB_LIST_WORKFLOW_RUNS")
    template, number = response["workflow_runs"][0], w.rng.randint(400, 900)
    count = {"empty": 0, "long": 5}.get(w.edge, w.rng.randint(1, 2))
    rows, facts, at = [], [], w.now - timedelta(minutes=w.rng.randint(4, 300))
    for i in range(count):
        rid, title = (
            int(w.digits(11)),
            w.pick(["Bump the parser", "Update the sync client", "Fix the date picker"]),
        )
        old = str(template["id"])
        state = (
            w.pick(["running", "success", "failure", "cancelled"])
            if i == 0
            else w.pick(["success", "failure"])
        )
        done = min(at + timedelta(minutes=w.rng.randint(2, 20)), w.now)
        row = copy.deepcopy(template)
        row = {k: v.replace(old, str(rid)) if isinstance(v, str) else v for k, v in row.items()}
        row |= {
            "id": rid,
            "run_number": number - i,
            "display_title": title,
            "status": "in_progress" if state == "running" else "completed",
            "conclusion": None if state == "running" else state,
            "created_at": z(at),
            "run_started_at": z(at),
            "updated_at": z(done),
        }
        row["head_commit"] |= {"message": title, "timestamp": z(at)}
        rows.append(row)
        if i == 0:
            said, wrong = {
                "running": ("still running", ["passed", "failed"]),
                "success": ("passed", ["failed", "still running"]),
                "failure": ("failed", ["passed", "still running"]),
                "cancelled": ("cancelled", ["passed", "still running"]),
            }[state]
            facts = [
                Fact("status", said, "The result of the latest run", "implied", wrong=wrong),
                Fact("datetime", at, "When the latest run started"),
                Fact("count", number, "The number of the latest run"),
                Fact(
                    "text",
                    title,
                    "The change that the latest run tested",
                    wrong=w.others(
                        ["Bump the parser", "Update the sync client", "Fix the date picker"], title
                    ),
                ),
            ]
        at -= timedelta(minutes=w.rng.randint(90, 2000))
    response |= {"total_count": number if rows else 0, "workflow_runs": rows}
    if not rows:
        facts = nothing("Whether a run was found", ["passed", "still running"])
    ask = w.pick(["Did the last build pass?", "What's the state of the build on main?"])
    return Payload(REPO | {"branch": "main", "per_page": max(count, 2)}, response, ask, facts)


@payload("GITHUB_GET_LATEST_RELEASE")
def github_release(w: World) -> Payload:
    row = base("github", "GITHUB_GET_LATEST_RELEASE")
    version = f"{w.rng.randint(1, 6)}.{w.rng.randint(0, 12)}.{w.rng.randint(0, 9)}"
    row = {
        k: v.replace("v2.3.1", f"v{version}") if isinstance(v, str) else v for k, v in row.items()
    }
    built = w.stamp(-30, -4)
    out = built + timedelta(hours=w.rng.randint(1, 30))
    megabytes, downloads = w.rng.randint(4, 300), w.rng.randint(40, 9000)
    systems = ["macOS 12", "Windows 10", "Ubuntu 20.04"]
    dropped = w.pick(systems)
    row |= {
        "id": int(w.digits(9)),
        "name": version,
        "created_at": z(built),
        "published_at": z(out),
        "body": f"- Faster start-up\n- Drops support for {dropped}",
    }
    asset = row["assets"][0]
    asset |= {
        "name": f"tidepool-{version}.zip",
        "size": megabytes * 1_000_000,
        "download_count": downloads,
        "created_at": z(built),
        "updated_at": z(built),
        "browser_download_url": f"https://github.com/harbourpine/tidepool/releases/download/v{version}/tidepool-{version}.zip",
    }
    facts = [
        Fact(
            "text",
            version,
            "The number of the latest version",
            wrong=[f"{w.rng.randint(1, 6)}.{w.rng.randint(13, 19)}.{w.rng.randint(0, 9)}"],
        ),
        Fact("date", out.astimezone(w.tz).date(), "The day it was released"),
        Fact("bytes", megabytes, "The size of the download"),
        Fact("count", downloads, "How often it has been downloaded"),
        Fact(
            "text",
            dropped,
            "The system that this version no longer supports",
            wrong=w.others(systems, dropped),
        ),
    ]
    ask = w.pick(
        [
            "What's the latest version, and when did it come out?",
            "How big is the latest download?",
            "What changed in the latest release?",
        ]
    )
    return Payload(dict(REPO), row, ask, facts)
