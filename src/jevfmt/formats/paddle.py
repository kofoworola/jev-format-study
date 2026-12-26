from datetime import timedelta
from decimal import Decimal

from jevfmt.formats.rules import Context, Implied, Money, MoneyField, Rules, parse

# Currencies whose lowest denomination is the main unit.
WHOLE = {"CLP", "JPY", "KRW", "VND"}


def money(amount: str, currency: str) -> Money:
    return Money(Decimal(amount) / (1 if currency in WHOLE else 100), currency)


def every(cycle) -> str:
    n, unit = cycle["frequency"], cycle["interval"]
    return f"every {unit}" if n == 1 else f"every {n} {unit}s"


def listing(r, what: str) -> Implied:
    facts: Implied = [(f"number of {what} listed", len(r["data"]))]
    page = r["meta"]["pagination"]
    if page["has_more"]:
        facts.append(("list", f"cut off, there are more {what}"))
        # -1 means not counted, and 100001 means more than 100,000.
        if 0 <= page.get("estimated_total", -1) <= 100_000:
            facts.append((f"number of {what} on all pages", page["estimated_total"]))
    return facts


def subscription(r, ctx: Context) -> Implied:
    s = r["data"]
    said = {
        "active": "active, no overdue payment",
        "canceled": "cancelled, does not renew",
        "past_due": "a payment failed or is overdue",
        "paused": "paused, not being billed",
        "trialing": "in its trial period",
    }
    facts: Implied = [("subscription", said.get(s["status"], s["status"]))]
    if s["status"] == "canceled":
        return facts
    change = s["scheduled_change"]
    waiting = any(c["status"] == "pending" for c in s["consent_requirements"])
    if change and change["action"] == "cancel":
        facts.append(("does not renew, ends on", parse(change["effective_at"])))
    elif change and change["action"] == "pause":
        facts.append(("pauses on", parse(change["effective_at"])))
        back = change["resume_at"]
        facts.append(("resumes on", parse(back) if back else "no date set"))
    elif change:
        facts.append(("resumes on", parse(change["effective_at"])))
    elif s["next_billed_at"] and s["status"] != "paused":
        label = "trial ends, next payment on" if s["status"] == "trialing" else "renews on"
        if waiting:
            label = "cancelled unless the customer gives consent before"
        facts.append((label, parse(s["next_billed_at"])))
    facts.append(("billing cycle", every(s["billing_cycle"])))
    if s["collection_mode"] == "manual":
        facts.append(("paid by", "invoice, not charged automatically"))
    else:
        facts.append(("paid by", "automatic charge to the payment method on file"))
    for key, label in (
        ("next_transaction", "next payment, total"),
        ("recurring_transaction_details", "usual payment, total"),
    ):
        preview = s.get(key)
        if preview:
            totals = preview.get("details", preview)["totals"]
            facts.append((label, money(totals["grand_total"], totals["currency_code"])))
    discount = s["discount"]
    if discount and discount["type"] == "one-off":
        facts.append(("discount", "for one billing period only"))
    elif discount and discount["starts_at"] and not discount["ends_at"]:
        facts.append(("discount", "applies to every renewal, with no end date"))
    return facts


def transaction_facts(t) -> Implied:
    said = {
        "draft": "not paid, details are still missing",
        "ready": "ready to be paid, not paid yet",
        "billed": "invoice issued, not fully paid yet",
        "paid": "fully paid, still being processed",
        "completed": "fully paid",
        "canceled": "cancelled, nothing is due",
        "past_due": "overdue, not fully paid",
    }
    reasons = {
        "subscription_charge": "a one-time charge on a subscription",
        "subscription_payment_method_change": "a change of payment method",
        "subscription_recurring": "a subscription renewal",
        "subscription_update": "a change to a subscription",
        "web": "a checkout",
    }
    facts: Implied = [("payment", said.get(t["status"], t["status"]))]
    totals, after = t["details"]["totals"], t["details"]["adjusted_totals"]
    if t["status"] in ("draft", "ready", "billed", "past_due"):
        facts.append(("left to pay", money(totals["balance"], totals["currency_code"])))
    terms = t["billing_details"] and t["billing_details"]["payment_terms"]
    if t["status"] in ("billed", "past_due") and t["billed_at"] and terms:
        days = {"day": 1, "week": 7}.get(terms["interval"])  # Months vary in length.
        if days:
            due = parse(t["billed_at"]) + timedelta(days=days * terms["frequency"])
            facts.append(("payment due by", due))
    if t["origin"] in reasons:
        facts.append(("made for", reasons[t["origin"]]))
    if after["total"] != totals["total"]:
        left = money(after["total"], after["currency_code"])
        facts.append(("total after refunds, credits and chargebacks", left))
    attempts = {
        "authorized": "authorised, money not taken yet",
        "authorized_flagged": "held as possible fraud, money not taken",
        "canceled": "cancelled, money not taken",
        "captured": "went through",
        "error": "failed",
        "action_required": "waiting for the customer to complete a step, such as 3DS",
        "pending_no_action_required": "waiting for the bank or payment provider",
        "created": "started, not finished",
        "unknown": "result not known",
        "dropped": "dropped by Paddle",
    }
    if t["payments"]:  # The most recent attempt comes first.
        last = t["payments"][0]["status"]
        facts.append(("latest payment attempt", attempts.get(last, last)))
    else:
        facts.append(("latest payment attempt", "none listed"))
    discount = t.get("discount")
    if discount and discount["type"] == "percentage":
        facts.append(("discount", f"{discount['amount']}% off"))
    elif discount and discount["currency_code"]:
        unit = " for each unit" if discount["type"] == "flat_per_seat" else ""
        facts.append((f"discount{unit}", money(discount["amount"], discount["currency_code"])))
    return facts


def transactions(r, ctx: Context) -> Implied:
    facts = listing(r, "transactions")
    for n, t in enumerate(r["data"], 1):
        facts += [(f"transaction {n}, {k}", v) for k, v in transaction_facts(t)]
    return facts


def adjustments(r, ctx: Context) -> Implied:
    actions = {
        "credit": "credit",
        "refund": "refund",
        "chargeback": "chargeback, the customer disputed the charge",
        "chargeback_reverse": "chargeback overturned after Paddle contested it",
        "chargeback_warning": "warning that a chargeback is coming",
        "chargeback_warning_reverse": "chargeback warning withdrawn",
        "credit_reverse": "an earlier credit taken back",
    }
    statuses = {
        "pending_approval": "waiting for Paddle to approve it",
        "approved": "approved",
        "rejected": "rejected by Paddle",
        "reversed": "reversed, no longer applies",
    }
    refunds = {
        "pending_approval": "waiting for Paddle to approve it, not refunded yet",
        "rejected": "rejected by Paddle, not refunded",
    }
    facts = listing(r, "adjustments")
    for n, a in enumerate(r["data"], 1):
        status = statuses.get(a["status"], a["status"])
        if a["action"] == "refund":
            status = refunds.get(a["status"], status)
        amount = money(a["totals"]["total"], a["totals"]["currency_code"])
        facts += [
            (f"adjustment {n}", f"{actions.get(a['action'], a['action'])}: {status}"),
            (f"adjustment {n}, amount including tax", amount),
        ]
        credited = a["action"] == "credit" and a["status"] == "approved"
        if credited and a.get("credit_applied_to_balance"):
            facts.append((f"adjustment {n}, credited to", "the customer's credit balance"))
    return facts


MINOR = MoneyField(True, "@currency_code")
TOTALS = (
    "totals unit_totals adjusted_totals adjustments_totals payout_totals adjusted_payout_totals"
)
RULES = Rules(
    # Payouts, fees and earnings are between the seller and Paddle.
    noise=frozenset(
        "id customer_id address_id business_id subscription_id discount_id discount_group_id "
        "invoice_id price_id product_id item_id payment_attempt_id payment_method_id "
        "stored_payment_method_id request_id import_meta image_url tax_category tax_mode "
        "price.type price.status price.created_at price.updated_at product.type product.status "
        "product.created_at product.updated_at items.updated_at address.status address.created_at "
        "address.updated_at business.status business.created_at business.updated_at "
        "customer.status customer.updated_at customer.locale discount.mode discount.status "
        "discount.created_at discount.updated_at discount.times_used discount.restrict_to "
        "discount.enabled_for_checkout payout_totals adjusted_payout_totals tax_rates_used "
        "underlying_details paypal.reference pagination.next pagination.per_page".split()
    )
    | {f"{t}.{k}" for t in TOTALS.split() for k in ("fee", "retained_fee", "earnings")},
    # discount.amount is left out, since it can be a percentage.
    money={
        key: MINOR
        for key in [
            "unit_price.amount",
            "items.amount",
            "payments.amount",
            "chargeback_fee.amount",
            "original.amount",
            "breakdown.chargeback",
            "breakdown.credit",
            "breakdown.refund",
            *(
                f"{t}.{k}"
                for t in TOTALS.split()
                for k in "subtotal discount tax total credit credit_to_balance balance grand_total "
                "grand_total_tax fee retained_fee earnings".split()
            ),
        ]
    },
    is_error=lambda r: "error" in r,
    implied={
        "PADDLE_GET_SUBSCRIPTION": subscription,
        "PADDLE_LIST_TRANSACTIONS": transactions,
        "PADDLE_LIST_ADJUSTMENTS": adjustments,
    },
)
