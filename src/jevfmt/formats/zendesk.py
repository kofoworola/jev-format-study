from jevfmt.formats.rules import Context, Implied, Rules

STATUS = {
    "new": "not picked up yet",
    "open": "being worked on",
    "pending": "waiting for the customer to reply",
    "hold": "on hold, waiting for someone outside the support team",
    "solved": "solved",
    "closed": "closed",
}


def ticket(r, ctx: Context) -> Implied:
    return [("the ticket is", STATUS[r["ticket"]["status"]])]


def comments(r, ctx: Context) -> Implied:
    public = [c for c in r["comments"] if c["public"]]
    facts: Implied = [("number of comments", r["count"])]
    if public:
        facts.append(("latest public comment", public[-1]["plain_body"]))
    return facts


def metrics(r, ctx: Context) -> Implied:
    m = r["ticket_metric"]
    facts: Implied = []
    for key, label in (
        ("reply_time_in_minutes", "first reply took"),
        ("full_resolution_time_in_minutes", "solving it took"),
    ):
        minutes = m[key]["calendar"]
        if minutes is not None:
            facts.append((label, f"{minutes // 60} hours {minutes % 60} minutes"))
    facts.append(("the ticket is", "solved" if m["solved_at"] else "not solved"))
    return facts


RULES = Rules(
    noise=frozenset(
        "url id external_id via requester_id submitter_id assignee_id organization_id group_id "
        "collaborator_ids follower_ids email_cc_ids forum_topic_id problem_id custom_fields "
        "satisfaction_rating sharing_agreement_ids custom_status_id fields followup_ids "
        "ticket_form_id brand_id allow_channelback allow_attachments from_messaging_channel "
        "generated_timestamp raw_subject html_body plain_body audit_id metadata attachments "
        "next_page previous_page is_public support_type encoded_id recipient has_incidents "
        "custom_status_updated_at".split()
    ),
    unix_times=frozenset({"generated_timestamp"}),
    is_error=lambda r: "error" in r,
    implied={
        "ZENDESK_GET_TICKET": ticket,
        "ZENDESK_LIST_TICKET_COMMENTS": comments,
        "ZENDESK_GET_TICKET_METRICS": metrics,
    },
)
