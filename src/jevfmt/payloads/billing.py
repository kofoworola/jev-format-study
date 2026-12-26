"""Payloads for billing and shop tools."""

import copy
from datetime import timedelta
from decimal import Decimal

from jevfmt.payloads.core import (
    PEOPLE,
    Fact,
    Payload,
    World,
    base,
    email,
    full_name,
    major,
    payload,
    unix,
    z,
    zus,
)

PLANS = ["Starter", "Growth", "Team", "Scale", "Studio"]


def rekey(node, pairs: dict):
    """node with exact values swapped, to give a template record new IDs."""
    if isinstance(node, dict):
        return {k: rekey(v, pairs) for k, v in node.items()}
    if isinstance(node, list):
        return [rekey(v, pairs) for v in node]
    return (
        pairs.get(node, node)
        if isinstance(node, str | int) and not isinstance(node, bool)
        else node
    )


def price(w: World) -> int:
    return w.rng.randint(8, 240) * 100 + w.pick([0, 0, 50, 90, 99, 25])


def nothing(label: str, wrong: list[str]) -> list[Fact]:
    return [Fact("status", "not on record", label, "implied", wrong=wrong)]


# --- Stripe ------------------------------------------------------------------------


def stripe_list(path: str, rows: list, more: bool) -> dict:
    return {"object": "list", "data": rows, "has_more": more, "url": path}


def stripe_invoice(w: World, status: str, age: int) -> tuple[dict, list[Fact]]:
    row = base("stripe", "STRIPE_LIST_INVOICES")["data"][0 if status == "open" else 1]
    amount, cur = price(w), w.pick(["gbp", "gbp", "eur", "usd"])
    created = w.now - timedelta(days=age, minutes=w.rng.randint(1, 900))
    due = created + timedelta(days=w.pick([14, 30]))
    paid = min(created + timedelta(days=w.rng.randint(1, 12), hours=2), w.now - timedelta(hours=1))
    number = f"HP-{w.digits(4)}-{w.digits(4)}"
    old, new = row["id"], f"in_{w.code(24)}"
    row = rekey(row, {old: new, 7450: amount, "7450": str(amount), "gbp": cur})
    row |= {
        "number": number,
        "created": unix(created),
        "effective_at": unix(created),
        "webhooks_delivered_at": unix(created),
        "due_date": unix(due),
        "period_start": unix(created),
        "period_end": unix(created + timedelta(days=30)),
        "hosted_invoice_url": f"https://invoice.stripe.com/i/acct_1QbSx/{w.code(30)}?s=ap",
        "invoice_pdf": f"https://pay.stripe.com/invoice/acct_1QbSx/{w.code(30)}/pdf?s=ap",
    }
    row["status_transitions"] |= {
        "finalized_at": unix(created),
        "paid_at": unix(paid) if status == "paid" else None,
    }
    row["lines"]["url"] = f"/v1/invoices/{new}/lines"
    line = row["lines"]["data"][0]
    line["description"] = f"1 × {w.pick(PLANS)} plan"
    line["period"] = {"start": row["period_start"], "end": row["period_end"]}
    money = major(amount)
    facts = [
        Fact("money", money, "The total of the latest invoice", currency=cur.upper()),
        Fact(
            "text",
            number,
            "The number of the latest invoice",
            wrong=[f"HP-{w.digits(4)}-{w.digits(4)}"],
        ),
    ]
    if status == "open":
        facts += [
            Fact("date", due.astimezone(w.tz).date(), "When the latest invoice is due"),
            Fact(
                "status",
                "still unpaid",
                "Whether the latest invoice is paid",
                "implied",
                wrong=["already paid", "fully settled"],
            ),
        ]
    else:
        facts += [
            Fact("date", paid.astimezone(w.tz).date(), "When the latest invoice was paid"),
            Fact(
                "status",
                "paid",
                "Whether the latest invoice is paid",
                wrong=["still unpaid", "overdue"],
            ),
        ]
    return row, facts


@payload("STRIPE_LIST_INVOICES")
def stripe_invoices(w: World) -> Payload:
    customer = f"cus_{w.code(14)}"
    status = w.pick(["open", "open", "paid"])
    latest, facts = stripe_invoice(w, status, w.rng.randint(1, 20))
    count = {"long": 11}.get(w.edge, w.rng.randint(0, 2))
    rows = [latest] + [stripe_invoice(w, "paid", 30 * (i + 1) + 5)[0] for i in range(count)]
    if w.edge == "empty":
        rows, facts = [], nothing("Whether an invoice was found", ["ready to pay", "overdue"])
    for row in rows:
        row["customer"] = customer
    ask = w.pick(
        [
            "How much is my latest invoice, and has it been paid?",
            "Can you check my latest invoice?",
            "Hi, what do I owe you and when is it due?",
        ]
    )
    args = {"customer": customer, "limit": max(3, count + 1)}
    return Payload(args, stripe_list("/v1/invoices", rows, w.edge == "long"), ask, facts)


@payload("STRIPE_LIST_SUBSCRIPTIONS")
def stripe_subscriptions(w: World) -> Payload:
    kind = w.pick(["active", "active", "ending", "ending", "past_due", "trialing"])
    row = base("stripe", "STRIPE_LIST_SUBSCRIPTIONS", 2 if kind == "ending" else 1)["data"][0]
    old_price = row["items"]["data"][0]["price"]["unit_amount"]
    amount, cur, plan = price(w), w.pick(["gbp", "gbp", "eur", "usd"]), w.pick(PLANS)
    interval = w.pick(["month", "month", "year"])
    length = timedelta(days=30 if interval == "month" else 365)
    end = w.when(2, 27, 0, 24)
    start, customer = end - length, f"cus_{w.code(14)}"
    sid = f"sub_{w.code(24)}"
    row = rekey(row, {row["id"]: sid, old_price: amount, str(old_price): str(amount), "gbp": cur})
    began = w.now - timedelta(days=400 if interval == "year" else w.rng.randint(60, 300))
    began = min(began, start)
    row |= {
        "customer": customer,
        "created": unix(began),
        "start_date": unix(began),
        "billing_cycle_anchor": unix(began),
        "latest_invoice": f"in_{w.code(24)}",
    }
    item = row["items"]["data"][0]
    row["items"]["url"] = f"/v1/subscription_items?subscription={sid}"
    item |= {
        "created": unix(began),
        "current_period_start": unix(start),
        "current_period_end": unix(end),
    }
    item["price"]["nickname"] = f"{plan} {interval}ly"
    item["price"]["recurring"]["interval"] = interval
    day = end.astimezone(w.tz).date()
    facts = [
        Fact("money", major(amount), f"The price per {interval}", currency=cur.upper()),
        Fact("text", plan, "The name of the plan", wrong=w.others(PLANS, plan)),
    ]
    if kind == "ending":
        row["cancel_at"] = unix(end)
        row["canceled_at"] = unix(w.stamp(-9, -1))
        facts += [
            Fact("date", day, "The day the subscription ends"),
            Fact(
                "status",
                "set to cancel",
                "What happens at the end of the period",
                "implied",
                wrong=["set to renew", "renewing automatically"],
            ),
        ]
    else:
        facts.append(Fact("date", day, "The day the current period ends"))
        if kind == "active":
            facts.append(
                Fact(
                    "status",
                    "active",
                    "The state of the subscription",
                    wrong=["cancelled", "paused"],
                )
            )
        elif kind == "past_due":
            row["status"] = "past_due"
            facts.append(
                Fact(
                    "status",
                    "past due",
                    "The state of the subscription",
                    wrong=["fully paid up", "cancelled"],
                )
            )
        else:
            row |= {"status": "trialing", "trial_start": unix(start), "trial_end": unix(end)}
            facts.append(
                Fact(
                    "status",
                    "on a free trial",
                    "The state of the subscription",
                    wrong=["on a paid plan", "cancelled"],
                )
            )
    rows = [row]
    if w.edge == "empty":
        rows, facts = [], nothing("Whether a subscription was found", ["active", "set to renew"])
    ask = w.pick(
        [
            "Is my subscription still active, and when does it renew?",
            "What plan am I on and what does it cost?",
            "What happens with my subscription at the end of this period?",
        ]
    )
    return Payload(
        {"customer": customer}, stripe_list("/v1/subscriptions", rows, False), ask, facts
    )


REFUND_STATES = {
    "pending": ("still being processed", ["complete", "rejected"]),
    "succeeded": ("complete", ["still being processed", "rejected"]),
    "failed": ("unsuccessful", ["complete", "on its way"]),
}


@payload("STRIPE_LIST_REFUNDS")
def stripe_refunds(w: World) -> Payload:
    template = base("stripe", "STRIPE_LIST_REFUNDS")["data"][0]
    intent, cur = f"pi_{w.code(24)}", w.pick(["gbp", "eur", "usd"])
    count = {"empty": 0, "long": 12}.get(w.edge, w.rng.randint(1, 3))
    rows, facts, created = [], [], w.stamp(-3, -1)
    for i in range(count):
        amount, status = (
            w.rng.randint(300, 9000),
            w.pick(["pending", "pending", "succeeded", "failed"]),
        )
        rows.append(
            copy.deepcopy(template)
            | {
                "id": f"re_{w.code(24)}",
                "amount": amount,
                "currency": cur,
                "payment_intent": intent,
                "created": unix(created),
                "status": status,
                "reason": w.pick(["requested_by_customer", "duplicate"]),
            }
        )
        if i == 0:
            said, wrong = REFUND_STATES[status]
            facts = [
                Fact(
                    "money", major(amount), "The amount of the latest refund", currency=cur.upper()
                ),
                Fact("date", created.astimezone(w.tz).date(), "The day the latest refund was made"),
                Fact("status", said, "How far the latest refund has got", "implied", wrong=wrong),
            ]
        created -= timedelta(days=w.rng.randint(1, 6), minutes=w.rng.randint(1, 600))
    if not rows:
        facts = nothing("Whether a refund was found", ["complete", "on its way"])
    ask = w.pick(
        [
            "Where is my refund?",
            "Has my refund gone through yet?",
            "How much did you refund me, and when?",
        ]
    )
    return Payload(
        {"payment_intent": intent}, stripe_list("/v1/refunds", rows, w.edge == "long"), ask, facts
    )


@payload("STRIPE_GET_CHARGE")
def stripe_charge(w: World) -> Payload:
    row, person = base("stripe", "STRIPE_GET_CHARGE"), w.pick(PEOPLE)
    amount, cur, created = price(w), w.pick(["gbp", "eur", "usd"]), w.stamp(-6, 0)
    old, new = row["id"], f"ch_{w.code(24)}"
    row = rekey(row, {old: new, 12900: amount, "gbp": cur})
    row |= {
        "created": unix(created),
        "customer": f"cus_{w.code(14)}",
        "description": f"Order {w.digits(5)}",
        "payment_intent": f"pi_{w.code(24)}",
    }
    row["refunds"]["url"] = f"/v1/charges/{new}/refunds"
    row["billing_details"] |= {"email": email(person), "name": full_name(person)}
    card, last4 = row["payment_method_details"]["card"], w.digits(4)
    card["last4"] = last4
    facts = [
        Fact("money", major(amount), "The amount of the payment", currency=cur.upper()),
        Fact("datetime", created, "When the payment was tried"),
        Fact("text", last4, "The last four digits of the card", wrong=[w.digits(4)]),
    ]
    if w.rng.random() < 0.6:
        code, said = w.pick(
            [
                ("insufficient_funds", "insufficient funds"),
                ("expired_card", "an expired card"),
                ("incorrect_cvc", "a wrong security code"),
            ]
        )
        row["failure_message"] = f"Your card was declined: {said}."
        row["outcome"]["reason"] = code
        row["outcome"]["seller_message"] = f"The bank returned the decline code `{code}`."
        facts += [
            Fact(
                "status", "declined", "The result of the payment", wrong=["successful", "approved"]
            ),
            Fact(
                "text",
                said,
                "Why it was declined",
                wrong=w.others(
                    ["insufficient funds", "an expired card", "a wrong security code"], said
                ),
            ),
        ]
    else:
        row |= {
            "status": "succeeded",
            "paid": True,
            "captured": True,
            "amount_captured": amount,
            "failure_code": None,
            "failure_message": None,
            "balance_transaction": f"txn_{w.code(24)}",
        }
        row["outcome"] |= {
            "advice_code": None,
            "network_decline_code": None,
            "network_status": "approved_by_network",
            "reason": None,
            "seller_message": "Payment complete.",
            "type": "authorized",
        }
        facts.append(
            Fact(
                "status", "successful", "The result of the payment", wrong=["declined", "refunded"]
            )
        )
    ask = w.pick(
        [
            "Did my payment go through?",
            "What happened with my card payment?",
            "Was I charged, and how much?",
        ]
    )
    return Payload({"charge": new}, row, ask, facts)


@payload("STRIPE_LIST_DISPUTES")
def stripe_disputes(w: World) -> Payload:
    row = base("stripe", "STRIPE_LIST_DISPUTES")["data"][0]
    amount, cur, created = price(w), w.pick(["gbp", "eur", "usd"]), w.stamp(-12, -2)
    due = w.at(w.day(4, 16), 23, 59)
    status, said, wrong = w.pick(
        [
            ("needs_response", "waiting for a response", ["closed", "under review by the bank"]),
            ("under_review", "under review by the bank", ["closed", "waiting for a response"]),
            ("won", "closed in the shop's favour", ["still open", "lost"]),
            ("lost", "lost", ["closed in the shop's favour", "still open"]),
        ]
    )
    reasons = {
        "product_not_received": "an item that never arrived",
        "duplicate": "being charged twice",
        "fraudulent": "a payment the cardholder doesn't recognise",
        "subscription_canceled": "a cancelled subscription",
    }
    reason = w.pick(reasons)
    charge = f"ch_{w.code(24)}"
    row |= {
        "id": f"du_{w.code(24)}",
        "amount": amount,
        "currency": cur,
        "charge": charge,
        "payment_intent": f"pi_{w.code(24)}",
        "created": unix(created),
        "status": status,
        "reason": reason,
    }
    row["evidence_details"]["due_by"] = unix(due)
    facts = [
        Fact("money", major(amount), "The amount in dispute", currency=cur.upper()),
        Fact("date", created.astimezone(w.tz).date(), "The day the dispute was opened"),
        Fact("date", due.date(), "The last day to send evidence"),
        Fact("status", said, "Where the dispute stands", "implied", wrong=wrong),
        Fact(
            "text",
            reasons[reason],
            "What the dispute is about",
            "implied",
            wrong=w.others(reasons.values(), reasons[reason]),
        ),
    ]
    rows = [row]
    if w.edge == "empty":
        rows, facts = (
            [],
            nothing("Whether a dispute was found", ["under review by the bank", "still open"]),
        )
    ask = w.pick(
        [
            "Is there a dispute on this payment?",
            "What's the state of the chargeback?",
            "By when do we have to answer the dispute?",
        ]
    )
    return Payload({"charge": charge}, stripe_list("/v1/disputes", rows, False), ask, facts)


# --- Shopify -------------------------------------------------------------------------

GOODS = [
    ("Oak serving board", 4250),
    ("Linen napkins, set of 4", 2200),
    ("Beeswax candle", 1800),
    ("Wool throw", 6400),
    ("Stoneware mug", 1450),
    ("Olive wood spoon", 975),
    ("Ceramic vase", 3890),
]
FINANCIAL = {
    "PAID": ("fully paid", ["refunded", "awaiting payment"]),
    "PENDING": ("awaiting payment", ["fully paid", "refunded"]),
    "PARTIALLY_REFUNDED": ("partly refunded", ["fully refunded", "awaiting payment"]),
    "REFUNDED": ("fully refunded", ["awaiting payment", "partly refunded"]),
}
DELIVERY = {
    "IN_TRANSIT": ("on its way", ["delivered", "still in our warehouse"]),
    "DELIVERED": ("delivered", ["on its way", "still in our warehouse"]),
    "DELAYED": ("delayed", ["delivered", "on schedule"]),
}


def shopify_amount(minor: int) -> str:
    """Shopify writes amounts in pounds and drops a final zero."""
    return str(
        Decimal(minor) / 100 if minor % 100 else Decimal(minor // 100).quantize(Decimal("0.1"))
    )


def money_set(minor: int) -> dict:
    return {"shopMoney": {"amount": shopify_amount(minor), "currencyCode": "GBP"}}


@payload("SHOPIFY_GET_ORDER")
def shopify_order(w: World) -> Payload:
    response = base("shopify", "SHOPIFY_GET_ORDER")
    order, name = response["data"]["order"], f"#{w.digits(5)}"
    placed = w.stamp(-9, -2)
    lines = [(g, w.rng.randint(1, 3)) for g in w.rng.sample(GOODS, w.rng.randint(1, 4))]
    total = sum(p * n for (_, p), n in lines)
    state = w.pick(["PAID", "PAID", "PARTIALLY_REFUNDED", "PENDING"])
    refunded = lines[0][0][1] if state == "PARTIALLY_REFUNDED" and total > lines[0][0][1] else 0
    state = state if refunded or state != "PARTIALLY_REFUNDED" else "PAID"
    said, wrong = FINANCIAL[state]
    order |= {
        "id": f"gid://shopify/Order/{w.digits(13)}",
        "name": name,
        "createdAt": z(placed),
        "processedAt": z(placed - timedelta(seconds=2)),
        "displayFinancialStatus": state,
        "currentTotalPriceSet": money_set(total - refunded),
        "totalRefundedSet": money_set(refunded),
        "lineItems": {
            "nodes": [
                {
                    "title": title,
                    "quantity": n,
                    "sku": f"HP-{w.code(3).upper()}-{w.digits(2)}",
                    "originalUnitPriceSet": money_set(cost),
                }
                for (title, cost), n in lines
            ]
        },
    }
    facts = [
        Fact(
            "money", major(total - refunded), f"The current total of order {name}", currency="GBP"
        ),
        Fact("status", said, "Where the payment stands", wrong=wrong),
    ]
    if refunded:
        facts.append(Fact("money", major(refunded), "How much was refunded", currency="GBP"))
    if w.rng.random() < 0.65:
        shipped = placed + timedelta(hours=w.rng.randint(8, 30))
        code, eta = w.pick(DELIVERY), w.when(1, 4, 9, 18)
        said, wrong = DELIVERY[code]
        order["displayFulfillmentStatus"] = "FULFILLED"
        parcel = order["fulfillments"][0]
        parcel |= {"displayStatus": code, "createdAt": z(shipped), "estimatedDeliveryAt": z(eta)}
        track, carrier = f"RM{w.digits(9)}GB", w.pick(["Royal Mail", "DPD", "Evri"])
        parcel["trackingInfo"] = [
            {"company": carrier, "number": track, "url": f"https://track.example/{track}"}
        ]
        facts += [
            Fact("status", said, "Where the parcel is", wrong=wrong),
            Fact(
                "text",
                carrier,
                "Who is delivering it",
                wrong=w.others(["Royal Mail", "DPD", "Evri"], carrier),
            ),
        ]
        if code != "DELIVERED":
            facts.append(Fact("date", eta.date(), "The day it should arrive"))
        else:
            parcel["estimatedDeliveryAt"] = None
    else:
        order |= {"displayFulfillmentStatus": "UNFULFILLED", "fulfillments": []}
        facts.append(
            Fact(
                "status",
                "not shipped yet",
                "Whether the order has shipped",
                "implied",
                wrong=["on its way", "delivered"],
            )
        )
    ask = w.pick(
        [
            f"Where is my order {name}?",
            f"Can you check on order {name} for me?",
            f"What's happening with {name}, and how much did I pay?",
        ]
    )
    return Payload({"id": order["id"]}, response, ask, facts)


@payload("SHOPIFY_LIST_ORDERS")
def shopify_orders(w: World) -> Payload:
    response, person = base("shopify", "SHOPIFY_LIST_ORDERS"), w.pick(PEOPLE)
    count = {"empty": 0, "long": 10}.get(w.edge, w.rng.randint(1, 4))
    nodes, facts, placed = [], [], w.stamp(-4, -1)
    for i in range(count):
        minor, state = w.rng.randint(900, 26000), w.pick(["PAID", "PAID", "PENDING", "REFUNDED"])
        shipped, name = w.pick(["FULFILLED", "UNFULFILLED"]), f"#{w.digits(5)}"
        nodes.append(
            {
                "id": f"gid://shopify/Order/{w.digits(13)}",
                "name": name,
                "createdAt": z(placed),
                "displayFinancialStatus": state,
                "displayFulfillmentStatus": shipped,
                "currentTotalPriceSet": money_set(minor),
            }
        )
        if i == 0:
            said, wrong = FINANCIAL[state]
            facts = [
                Fact("text", name, "The number of the latest order", wrong=[f"#{w.digits(5)}"]),
                Fact("date", placed.astimezone(w.tz).date(), "The day the latest order was placed"),
                Fact("money", major(minor), "The total of the latest order", currency="GBP"),
                Fact("status", said, "Where the payment for the latest order stands", wrong=wrong),
            ]
        placed -= timedelta(days=w.rng.randint(2, 30), minutes=w.rng.randint(1, 900))
    if nodes and w.edge != "long":
        facts.append(Fact("count", len(nodes), "How many orders the customer has placed"))
    response["data"]["orders"] = {
        "nodes": nodes,
        "pageInfo": {"hasNextPage": w.edge == "long", "endCursor": w.code(28) if nodes else None},
    }
    if not nodes:
        facts = nothing("Whether an order was found", ["on its way", "fully paid"])
    ask = w.pick(
        ["Can you find my latest order?", "What did I last order from you, and was it paid?"]
    )
    return Payload({"query": f"email:{email(person)}"}, response, ask, facts)


@payload("SHOPIFY_GET_PRODUCT")
def shopify_product(w: World) -> Payload:
    response = base("shopify", "SHOPIFY_GET_PRODUCT")
    product = response["data"]["product"]
    title = w.pick(["Wool throw", "Linen apron", "Canvas tote", "Cotton robe"])
    first = w.rng.randint(18, 90) * 100
    nodes, total = [], 0
    for i, size in enumerate(["Small", "Medium", "Large"]):
        stock = w.pick([0, 0, w.rng.randint(1, 5), w.rng.randint(6, 60)])
        minor = first + i * w.pick([200, 350, 475])
        total += stock
        nodes.append(
            {
                "id": f"gid://shopify/ProductVariant/{w.digits(8)}",
                "title": size,
                "sku": f"HP-{w.code(3).upper()}-{size[0]}",
                "price": f"{minor / 100:.2f}",
                "compareAtPrice": f"{(minor + 800) / 100:.2f}" if w.rng.random() < 0.3 else None,
                "availableForSale": stock > 0,
                "inventoryQuantity": stock,
            }
        )
    product |= {
        "id": f"gid://shopify/Product/{w.digits(10)}",
        "title": title,
        "totalInventory": total,
    }
    product["variants"]["nodes"] = nodes
    want = w.pick(nodes)
    size, stock = want["title"].lower(), want["inventoryQuantity"]
    facts = [
        Fact(
            "money",
            Decimal(want["price"]),
            f"The price of the {size} {title.lower()}",
            currency="GBP",
        ),
        Fact(
            "status",
            "in stock" if stock else "out of stock",
            f"Whether the {size} one is available",
            "implied",
            wrong=["out of stock"] if stock else ["in stock"],
        ),
    ]
    if stock:
        facts.append(Fact("count", stock, f"How many of the {size} one are left"))
    ask = w.pick(
        [
            f"Do you have the {title.lower()} in {size}?",
            f"How much is the {title.lower()} in {size}, and is it available?",
        ]
    )
    return Payload({"id": product["id"]}, response, ask, facts)


@payload("SHOPIFY_LIST_DISCOUNTS")
def shopify_discounts(w: World) -> Payload:
    response = base("shopify", "SHOPIFY_LIST_DISCOUNTS")
    templates = response["data"]["codeDiscountNodes"]["nodes"]
    season = w.pick(["Winter", "Summer", "Welcome", "Loyalty"])
    percent, code = w.pick([5, 10, 15, 20, 25, 30]), f"{season.upper()}{w.digits(2)}"
    state = w.pick(["ACTIVE", "ACTIVE", "SCHEDULED", "EXPIRED"])
    spans = {
        "ACTIVE": ((-15, -2), (3, 20)),
        "SCHEDULED": ((2, 9), (12, 30)),
        "EXPIRED": ((-40, -20), (-12, -1)),
    }
    start, end = (w.at(w.day(*s), 0) for s in spans[state])
    end = end + timedelta(hours=23, minutes=59, seconds=59)
    limit = w.pick([None, 100, 250, 500])
    node = templates[0]
    node["id"] = f"gid://shopify/DiscountCodeNode/{w.digits(10)}"
    node["codeDiscount"] |= {
        "title": f"{season} offer",
        "status": state,
        "startsAt": z(start),
        "endsAt": z(end),
        "usageLimit": limit,
        "codes": {"nodes": [{"code": code}]},
        "customerGets": {"value": {"percentage": percent / 100}},
    }
    said, wrong = {
        "ACTIVE": ("active", ["expired", "not valid yet"]),
        "SCHEDULED": ("not valid yet", ["active", "expired"]),
        "EXPIRED": ("expired", ["active", "not valid yet"]),
    }[state]
    facts = [
        Fact("percent", percent, "How much the code takes off"),
        Fact("status", said, "Whether the code works now", wrong=wrong),
        Fact("date", start.date(), "The first day the code works"),
        Fact("date", end.date(), "The last day the code works"),
        Fact("text", code, "The code", wrong=[f"{season.upper()}{w.digits(2)}"]),
    ]
    nodes = [node]
    if w.rng.random() < 0.5:
        nodes.append(templates[1])
    if w.edge == "empty":
        nodes, facts = [], nothing("Whether a discount was found", ["active", "valid today"])
    response["data"]["codeDiscountNodes"]["nodes"] = nodes
    ask = w.pick(
        [
            f"Is there a {season.lower()} discount code?",
            f"Does your {season.lower()} code still work, and what do I get?",
        ]
    )
    return Payload({"query": f"title:{season}*"}, response, ask, facts)


# --- Paddle ----------------------------------------------------------------------------


@payload("PADDLE_GET_SUBSCRIPTION")
def paddle_subscription(w: World) -> Payload:
    response = base("paddle", "PADDLE_GET_SUBSCRIPTION")
    row, sid = response["data"], f"sub_01{w.code(24).lower()}"
    unit, seats = w.rng.randint(9, 79) * 100 + w.pick([0, 50, 99]), w.rng.randint(1, 25)
    end = w.when(2, 27, 0, 24)
    start = end - timedelta(days=30)
    plan = w.pick(PLANS)
    row = rekey(row, {row["id"]: sid})
    row["management_urls"] = {
        k: v.replace("sub_01kc8y5ehszzq0yv20ttx3166y", sid)
        for k, v in row["management_urls"].items()
    }
    row |= {
        "current_billing_period": {"starts_at": zus(start), "ends_at": zus(end)},
        "updated_at": zus(w.stamp(-5, 0)),
    }
    began = zus(w.now - timedelta(days=w.rng.randint(60, 400)))
    row |= {"created_at": began, "started_at": began, "first_billed_at": began}
    item = row["items"][0]
    item |= {
        "quantity": seats,
        "previously_billed_at": zus(start),
        "created_at": began,
        "updated_at": zus(start),
    }
    item["price"]["unit_price"]["amount"] = str(unit)
    item["product"]["name"] = f"Ledgerleaf {plan}"
    facts = [
        Fact("money", major(unit), "The price per seat per month", currency="EUR"),
        Fact("count", seats, "How many seats the subscription has"),
        Fact(
            "text",
            f"Ledgerleaf {plan}",
            "The name of the plan",
            wrong=[f"Ledgerleaf {p}" for p in w.others(PLANS, plan)],
        ),
    ]
    day = end.astimezone(w.tz).date()
    change = w.pick([None, None, "pause", "cancel"])
    if change is None:
        row |= {"scheduled_change": None, "next_billed_at": zus(end)}
        item["next_billed_at"] = zus(end)
        facts += [
            Fact("date", day, "The next billing date"),
            Fact(
                "status", "active", "The state of the subscription", wrong=["paused", "cancelled"]
            ),
        ]
    else:
        resume = w.when(40, 90, 9, 10) if change == "pause" else None
        row["scheduled_change"] = {
            "action": change,
            "effective_at": zus(end),
            "resume_at": zus(resume) if resume else None,
        }
        row["next_billed_at"] = item["next_billed_at"] = None
        said = {"pause": "set to pause", "cancel": "set to cancel"}[change]
        facts += [
            Fact("date", day, "The day the scheduled change takes effect"),
            Fact(
                "status",
                said,
                "What happens at the end of the period",
                wrong=[
                    "set to renew as usual",
                    "set to cancel" if change == "pause" else "set to pause",
                ],
            ),
        ]
        if resume:
            facts.append(Fact("date", resume.astimezone(w.tz).date(), "The day it starts again"))
    response["data"] = row
    ask = w.pick(
        [
            "When does my subscription renew?",
            "What am I paying for, and is it still running?",
            "What happens with my subscription after this month?",
        ]
    )
    return Payload({"subscription_id": sid}, response, ask, facts)


@payload("PADDLE_LIST_TRANSACTIONS")
def paddle_transactions(w: World) -> Payload:
    response, sid = base("paddle", "PADDLE_LIST_TRANSACTIONS"), f"sub_01{w.code(24).lower()}"
    templates = {t["status"]: t for t in response["data"]}
    count = {"empty": 0, "long": 8}.get(w.edge, w.rng.randint(1, 3))
    unit = w.rng.randint(9, 79) * 100
    rows, facts, created = [], [], w.stamp(-6, -1)
    for i in range(count):
        status = w.pick(["past_due", "completed"]) if i == 0 else "completed"
        seats, row = w.rng.randint(1, 9), copy.deepcopy(templates[status])
        details, line = row["details"], row["details"]["line_items"][0]
        sub = unit * seats
        tax, tid, number = sub // 5, f"txn_01{w.code(24).lower()}", f"325-{w.digits(5)}"
        total, done = sub + tax, status == "completed"
        fee = round(total * 0.05) + 50
        parts = {"subtotal": str(sub), "tax": str(tax), "total": str(total)}
        ends = {"starts_at": zus(created), "ends_at": zus(created + timedelta(days=30))}
        billed = zus(created + timedelta(seconds=3))
        row |= {
            "id": tid,
            "subscription_id": sid,
            "invoice_number": number,
            "created_at": zus(created),
            "updated_at": billed,
            "billed_at": billed,
            "billing_period": ends,
            "checkout": {"url": f"https://ledgerleaf.example/pay?_ptxn={tid}"},
        }
        row["items"][0]["quantity"] = line["quantity"] = seats
        row["items"][0]["price"]["unit_price"]["amount"] = str(unit)
        line["totals"] |= parts
        line["unit_totals"] |= {
            "subtotal": str(unit),
            "tax": str(unit // 5),
            "total": str(unit + unit // 5),
        }
        details["tax_rates_used"][0]["totals"] |= parts
        money = parts | {"grand_total": str(total), "grand_total_tax": str(tax)}
        details["totals"] |= money | {
            "balance": "0" if done else str(total),
            "fee": str(fee) if done else None,
            "earnings": str(sub - fee) if done else None,
        }
        details["adjusted_totals"] |= money | {
            "fee": str(fee) if done else "0",
            "earnings": str(sub - fee) if done else "0",
        }
        row["payments"][0] |= {
            "amount": str(total),
            "created_at": billed,
            "captured_at": billed if done else None,
        }
        rows.append(row)
        if i == 0:
            said, wrong = (
                ("paid", ["overdue", "refunded"]) if done else ("overdue", ["paid", "refunded"])
            )
            facts = [
                Fact(
                    "money",
                    major(total),
                    "The total of the latest payment, with tax",
                    currency="EUR",
                ),
                Fact("money", major(tax), "The tax in the latest payment", currency="EUR"),
                Fact(
                    "date", created.astimezone(w.tz).date(), "The day the latest payment was billed"
                ),
                Fact("status", said, "Where the latest payment stands", "implied", wrong=wrong),
                Fact(
                    "text",
                    number,
                    "The invoice number of the latest payment",
                    wrong=[f"325-{w.digits(5)}"],
                ),
            ]
        created -= timedelta(days=30, minutes=w.rng.randint(0, 60))
    if not rows:
        facts = nothing("Whether a payment was found", ["paid", "overdue"])
    response["data"] = rows
    last = rows[-1]["id"] if rows else ""
    response["meta"]["pagination"] |= {
        "next": f"https://api.paddle.com/transactions?after={last}",
        "has_more": w.edge == "long",
        "estimated_total": 19 if w.edge == "long" else len(rows),
    }
    ask = w.pick(
        [
            "Did my last payment go through?",
            "How much was I charged this month?",
            "Can you check my latest payment?",
        ]
    )
    return Payload({"subscription_id": sid}, response, ask, facts)


@payload("PADDLE_LIST_ADJUSTMENTS")
def paddle_adjustments(w: World) -> Payload:
    response, tid = base("paddle", "PADDLE_LIST_ADJUSTMENTS"), f"txn_01{w.code(24).lower()}"
    row, created = response["data"][0], w.stamp(-6, -1)
    sub = w.rng.randint(400, 9000)
    tax = sub // 5
    total = sub + tax
    parts = {"subtotal": str(sub), "tax": str(tax), "total": str(total)}
    status = w.pick(["pending_approval", "approved", "rejected"])
    said, wrong = {
        "pending_approval": ("waiting for approval", ["approved", "rejected"]),
        "approved": ("approved", ["rejected", "waiting for approval"]),
        "rejected": ("rejected", ["approved", "waiting for approval"]),
    }[status]
    reason = w.pick(
        [
            "Seat removed mid-month",
            "Charged after cancelling",
            "Service outage",
            "Wrong plan chosen",
        ]
    )
    row |= {
        "id": f"adj_01{w.code(24).lower()}",
        "transaction_id": tid,
        "status": status,
        "reason": reason,
        "created_at": zus(created),
        "updated_at": zus(created),
    }
    row["items"][0]["amount"] = str(total)
    row["items"][0]["totals"] = parts
    row["totals"] |= parts | {"fee": "62", "retained_fee": "50", "earnings": str(sub - 62)}
    facts = [
        Fact("money", major(total), "The amount of the refund, with tax", currency="EUR"),
        Fact("date", created.astimezone(w.tz).date(), "The day the refund was asked for"),
        Fact("status", said, "Where the refund stands", wrong=wrong),
        Fact(
            "text",
            reason.lower(),
            "The reason on file for the refund",
            wrong=["a duplicate payment", "a price change", "a billing error"],
        ),
    ]
    if w.edge == "empty":
        response["data"], facts = (
            [],
            nothing("Whether a refund was found", ["approved", "on its way"]),
        )
    response["meta"]["pagination"]["next"] = f"https://api.paddle.com/adjustments?after={row['id']}"
    response["meta"]["pagination"]["estimated_total"] = len(response["data"])
    ask = w.pick(
        [
            "Has my refund been approved?",
            "What's happening with my refund?",
            "How much am I getting back?",
        ]
    )
    return Payload({"transaction_id": tid}, response, ask, facts)
