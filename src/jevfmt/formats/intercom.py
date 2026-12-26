from datetime import UTC, datetime

from jevfmt.formats.rules import Context, Implied, Rules

CUSTOMER = ("user", "lead", "contact")


def when(t: int) -> datetime:
    return datetime.fromtimestamp(t, UTC)


def parts_of(r, key: str) -> list:
    return (r.get(key) or {}).get(key) or []


def assignee(r, parts: list) -> Implied:
    """Who the conversation or ticket is assigned to. The API gives IDs, so a
    name is known only if that teammate wrote one of the parts."""
    if "admin_assignee_id" not in r or "team_assignee_id" not in r:
        return []
    admin, team = (str(r[k] or 0) for k in ("admin_assignee_id", "team_assignee_id"))
    if admin != "0":
        authors = [p.get("author") or {} for p in parts]
        admins = [a for a in authors if a.get("type") == "admin" and str(a.get("id")) == admin]
        names = [a.get("name") for a in admins]
        return [("assigned to", next(filter(None, names), "a teammate"))]
    return [("assigned to", "a team, no one in particular" if team != "0" else "no one")]


def history(r, key: str, parts: list) -> Implied:
    facts: Implied = [("number of messages and events listed", len(parts))]
    if ((r.get(key) or {}).get("total_count") or 0) > len(parts):
        facts.append(("messages and events", "cut off, there are more"))
    notes = [p for p in parts if p.get("part_type") == "note"]
    if notes:
        facts.append(("internal notes, not shown to the customer", len(notes)))
    said = [
        p for p in parts if p.get("body") and p.get("created_at") and p.get("part_type") != "note"
    ]
    if said:
        last = max(said, key=lambda p: p["created_at"])
        author = last.get("author") or {}
        kind = author.get("type")
        who = "the customer" if kind in CUSTOMER else author.get("name") or kind or "unknown"
        facts += [("last message from", who), ("last message sent", when(last["created_at"]))]
    linked = r.get("linked_objects") or {}
    if linked.get("data"):
        facts.append(("linked tickets and conversations listed", len(linked["data"])))
    if linked.get("has_more"):
        facts.append(("linked tickets and conversations", "cut off, there are more"))
    return facts


def conversation(r, ctx: Context) -> Implied:
    parts, state = parts_of(r, "conversation_parts"), r.get("state")
    facts: Implied = []
    if state == "snoozed" and r.get("snoozed_until"):
        facts.append(("snoozed, opens again on", when(r["snoozed_until"])))
    if state in ("open", "snoozed") and "waiting_since" in r:
        since = r["waiting_since"]
        if since:
            facts.append(("customer has been waiting for a reply since", when(since)))
        else:
            facts.append(("customer waiting for a reply", "no"))
    facts += assignee(r, [r.get("source") or {}, *parts])
    rating = r.get("conversation_rating") or {}
    if rating.get("rating"):
        facts.append(("customer's rating", f"{rating['rating']} out of 5"))
    agent = r.get("ai_agent") or {}
    if agent.get("rating"):
        facts.append(("customer's rating of the AI agent", f"{agent['rating']} out of 5"))
    sla = {
        "hit": "met",
        "missed": "missed",
        "active": "running, not met or marked as missed yet",
        "cancelled": "removed",
    }
    status = (r.get("sla_applied") or {}).get("sla_status")
    if status:
        facts.append(("response time target", sla.get(status, status)))
    return facts + history(r, "conversation_parts", parts)


def ticket(r, ctx: Context) -> Implied:
    if r is None:
        return [("ticket", "none returned")]
    said = {
        "submitted": "submitted, not in progress yet",
        "in_progress": "being worked on",
        "waiting_on_customer": "waiting for the customer",
        "resolved": "resolved",
    }
    parts = parts_of(r, "ticket_parts")
    facts: Implied = []
    category = (r.get("ticket_state") or {}).get("category")
    if category:
        facts.append(("ticket", said.get(category, category)))
    if r.get("open") is False:
        facts.append(("closed", "yes"))
    if r.get("snoozed_until"):
        facts.append(("snoozed until", when(r["snoozed_until"])))
    if "is_shared" in r:
        facts.append(("customer can see the ticket", "yes" if r["is_shared"] else "no"))
    return facts + assignee(r, parts) + history(r, "ticket_parts", parts)


def contacts(r, ctx: Context) -> Implied:
    found = r.get("data") or []
    facts: Implied = [("number of contacts listed", len(found))]
    if (r.get("pages") or {}).get("next") or (r.get("total_count") or 0) > len(found):
        facts.append(("list", "not complete, there are more contacts"))
    if not found:
        facts.append(("note", "a contact created in the last few minutes may not show up yet"))
    for n, c in enumerate(found, 1):
        if c.get("has_hard_bounced"):
            facts.append((f"contact {n}, email", "an email to them could not be delivered"))
        for key in ("companies", "tags", "notes"):
            held = c.get(key) or {}
            if held.get("has_more"):
                facts.append((f"contact {n}, {key}", "cut off, there are more"))
    return facts


# Objects whose type only repeats what they are. The type of an author, an
# assignee, a source or a linked object says something, so it isn't here.
TYPED = (
    "contacts company plan tags segments teammates conversation_parts ticket_parts attachments "
    "first_contact_reply sla_applied statistics linked_objects conversation_rating ticket_state "
    "ticket_type avatar location social_profiles companies notes pages content_sources "
    "tags.data companies.data notes.data social_profiles.data attribute value"
)
RULES = Rules(
    noise=frozenset(
        "id workspace_id app_id admin_assignee_id team_assignee_id owner_id teammates avatar "
        "app_package_code message_id quick_reply_uuid uuid notified_at is_ai_answer "
        "conversation_parts.external_id conversation_parts.updated_at ticket_parts.external_id "
        "ticket_parts.updated_at conversation_rating.contact conversation_rating.teammate "
        "attachments.url attachments.content_type attachments.filesize attachments.width "
        "attachments.height first_contact_reply.url content_sources.url tags.url tags.data.url "
        "companies.url companies.data.url notes.url notes.data.url tags.applied_by "
        "segments.created_at segments.updated_at segments.person_type segments.count "
        "ai_agent.source_type ai_agent.source_title handling_time adjusted_handling_time "
        "median_time_to_reply assigned_team_first_response_time last_closed_by_id "
        "assigned_team_first_response_time_in_office_hours ticket_type.icon ticket_type.archived "
        "ticket_type.created_at ticket_type.updated_at ticket_type_attributes ticket_states "
        "email_domain android_sdk_version ios_sdk_version pages.next pages.per_page".split()
    )
    | {f"{key}.type" for key in TYPED.split()},
    unix_times=frozenset(
        "created_at updated_at waiting_since snoozed_until remote_created_at last_request_at "
        "applied_at notified_at first_contact_reply_at first_assignment_at first_admin_reply_at "
        "first_close_at last_assignment_at last_assignment_admin_reply_at last_contact_reply_at "
        "last_admin_reply_at last_close_at signed_up_at last_seen_at last_replied_at "
        "last_contacted_at last_email_opened_at last_email_clicked_at android_last_seen_at "
        "ios_last_seen_at".split()
    ),
    is_error=lambda r: isinstance(r, dict) and (r.get("type") == "error.list" or "errors" in r),
    implied={
        "INTERCOM_GET_CONVERSATION": conversation,
        "INTERCOM_GET_TICKET": ticket,
        "INTERCOM_SEARCH_CONTACTS": contacts,
    },
)
