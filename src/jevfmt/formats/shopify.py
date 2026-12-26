from decimal import Decimal

from jevfmt.formats.rules import Context, Implied, Money, MoneyField, Rules, parse


def order_text(o) -> str:
    paid = {
        "PAID": "paid in full",
        "PENDING": "not paid yet",
        "REFUNDED": "refunded in full",
        "PARTIALLY_REFUNDED": "partly refunded",
    }.get(o["displayFinancialStatus"], o["displayFinancialStatus"])
    sent = {"FULFILLED": "shipped", "UNFULFILLED": "not shipped yet"}.get(
        o["displayFulfillmentStatus"], o["displayFulfillmentStatus"]
    )
    return f"{paid}, {sent}"


def get_order(r, ctx: Context) -> Implied:
    o = r["data"]["order"]
    facts: Implied = [(f"order {o['name']}", order_text(o))]
    for f in o["fulfillments"]:
        if f.get("displayStatus") == "DELIVERED":
            facts.append(("parcel", "delivered"))
        elif f.get("displayStatus"):
            facts.append(("parcel", "not delivered yet"))
    return facts


def list_orders(r, ctx: Context) -> Implied:
    orders = r["data"]["orders"]
    facts: Implied = [("number of orders listed", len(orders["nodes"]))]
    facts += [(f"order {o['name']}", order_text(o)) for o in orders["nodes"]]
    if orders["pageInfo"]["hasNextPage"]:
        facts.append(("list", "cut off, there are more orders"))
    return facts


def product(r, ctx: Context) -> Implied:
    p = r["data"]["product"]
    return [
        (f"{p['title']}, {v['title']}", "in stock" if v["availableForSale"] else "out of stock")
        for v in p["variants"]["nodes"]
    ]


def discounts(r, ctx: Context) -> Implied:
    nodes = r["data"]["codeDiscountNodes"]["nodes"]
    facts: Implied = [("number of discounts listed", len(nodes))]
    for n in nodes:
        d = n["codeDiscount"]
        code = d["codes"]["nodes"][0]["code"]
        said = {
            "ACTIVE": "works now",
            "SCHEDULED": "does not work yet",
            "EXPIRED": "no longer works",
        }
        facts.append((f"code {code}", said[d["status"]]))
        value = d.get("customerGets", {}).get("value", {})
        if "percentage" in value:
            facts.append((f"code {code} takes off", f"{value['percentage'] * 100:g}%"))
        elif "amount" in value:
            a = value["amount"]
            facts.append((f"code {code} takes off", Money(Decimal(a["amount"]), a["currencyCode"])))
        if d.get("endsAt"):
            facts.append((f"code {code}, last valid moment", parse(d["endsAt"])))
    return facts


RULES = Rules(
    noise=frozenset("id sku url processedAt endCursor extensions __typename".split()),
    money={
        "shopMoney.amount": MoneyField(False, "@currencyCode"),
        "amount.amount": MoneyField(False, "@currencyCode"),
        "variants.nodes.price": MoneyField(False, "GBP"),
        "variants.nodes.compareAtPrice": MoneyField(False, "GBP"),
    },
    is_error=lambda r: "errors" in r,
    implied={
        "SHOPIFY_GET_ORDER": get_order,
        "SHOPIFY_LIST_ORDERS": list_orders,
        "SHOPIFY_GET_PRODUCT": product,
        "SHOPIFY_LIST_DISCOUNTS": discounts,
    },
)
