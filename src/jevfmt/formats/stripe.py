# ruff: noqa: E501
from datetime import UTC, datetime
from decimal import Decimal

from jevfmt.formats.rules import Context, Implied, Money, MoneyField, Rules


def when(t: int) -> datetime:
    return datetime.fromtimestamp(t, UTC)


def listing(r, what: str) -> Implied:
    facts: Implied = [(f"number of {what} listed", len(r["data"]))]
    if r["has_more"]:
        facts.append(("list", f"cut off, there are more {what}"))
    return facts


def invoices(r, ctx: Context) -> Implied:
    facts = listing(r, "invoices")
    for i in r["data"]:
        left = Money(Decimal(i["amount_remaining"]) / 100, i["currency"].upper())
        if i["status"] == "paid":
            text = "paid, nothing left to pay"
        elif i.get("due_date") and when(i["due_date"]) < ctx.now:
            text = "not paid, overdue"
        else:
            text = "not paid yet, not overdue"
        facts += [(f"invoice {i['number']}", text), (f"invoice {i['number']}, left to pay", left)]
    return facts


def subscriptions(r, ctx: Context) -> Implied:
    facts = listing(r, "subscriptions")
    for s in r["data"]:
        end = when(s["items"]["data"][0]["current_period_end"])
        if s.get("cancel_at") or s.get("cancel_at_period_end"):
            facts.append(
                ("does not renew, ends on", when(s["cancel_at"]) if s.get("cancel_at") else end)
            )
        elif s["status"] == "trialing":
            facts.append(("free trial, first payment on", end))
        elif s["status"] in ("active", "past_due"):
            facts.append(("renews on", end))
        if s["status"] == "past_due":
            facts.append(("last payment", "failed or overdue"))
    return facts


def refunds(r, ctx: Context) -> Implied:
    said = {
        "pending": "still being processed",
        "succeeded": "complete",
        "failed": "failed, the money was not returned",
        "canceled": "cancelled",
        "requires_action": "waiting for the customer",
    }
    facts = listing(r, "refunds")
    return facts + [
        (f"refund {n}", said.get(x["status"], x["status"])) for n, x in enumerate(r["data"], 1)
    ]


def charge(r, ctx: Context) -> Implied:
    if r["status"] == "succeeded":
        back = (
            "fully refunded"
            if r["refunded"]
            else "partly refunded"
            if r["amount_refunded"]
            else "not refunded"
        )
        return [("payment", f"went through, {back}")]
    return [("payment", "did not go through, no money was taken")]


def disputes(r, ctx: Context) -> Implied:
    said = {
        "needs_response": "open, waiting for our response",
        "under_review": "open, under review by the bank",
        "won": "closed, decided in our favour",
        "lost": "closed, decided in the customer's favour",
    }
    facts = listing(r, "disputes")
    return facts + [
        (f"dispute {n}", said.get(x["status"], x["status"])) for n, x in enumerate(r["data"], 1)
    ]


MINOR = MoneyField(True, "@currency")
RULES = Rules(
    noise=frozenset(
        "id object url livemode metadata account_country account_name application "
        "automatic_tax collection_method customer customer_account default_payment_method "
        "default_source default_tax_rates discounts invoice_settings hosted_invoice_url invoice_pdf "
        "issuer last_finalization_error latest_invoice on_behalf_of parent payment_settings "
        "payment_intent payment_method pre_payment_credit_notes_amount "
        "post_payment_credit_notes_amount rendering shipping_cost starting_balance "
        "statement_descriptor webhooks_delivered_at test_clock transfer_data "
        "pending_invoice_item_interval pending_setup_intent pending_update schedule "
        "trial_settings billing_mode billing_cycle_anchor balance_transaction "
        "destination_details receipt_number source_transfer_reversal transfer_reversal "
        "billing_thresholds tax_rates lookup_key product tax_behavior tiers_mode "
        "transform_quantity unit_amount_decimal usage_type meter billing_scheme "
        "custom_unit_amount fraud_details network_advice_code network_decline_code "
        "calculated_statement_descriptor fingerprint network_token network_transaction_id "
        "authorization_code extended_authorization incremental_authorization multicapture "
        "overcapture source_transfer transfer_group receipt_url charge enhanced_evidence evidence "
        "enhanced_eligibility enhanced_eligibility_types is_charge_refundable "
        "balance_transactions risk_level risk_score advice_code pricing subscription "
        "subscription_item subscription_details plan regulated_status three_d_secure".split()
    ),
    unix_times=frozenset(
        "created effective_at due_date period_start period_end webhooks_delivered_at finalized_at "
        "paid_at marked_uncollectible_at voided_at period.start period.end start_date "
        "billing_cycle_anchor cancel_at canceled_at ended_at current_period_start "
        "current_period_end trial_start trial_end due_by automatically_finalizes_at "
        "next_payment_attempt capture_before".split()
    ),
    money={
        key: MINOR
        for key in "amount amount_due amount_overpaid amount_paid amount_remaining amount_shipping "
        "subtotal subtotal_excluding_tax total total_excluding_tax unit_amount amount_captured "
        "amount_refunded starting_balance ending_balance".split()
    },
    is_error=lambda r: "error" in r,
    implied={
        "STRIPE_LIST_INVOICES": invoices,
        "STRIPE_LIST_SUBSCRIPTIONS": subscriptions,
        "STRIPE_LIST_REFUNDS": refunds,
        "STRIPE_GET_CHARGE": charge,
        "STRIPE_LIST_DISPUTES": disputes,
    },
)
