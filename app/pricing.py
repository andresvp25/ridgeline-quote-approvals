"""Pure pricing functions. Prices come only from the reporting export."""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def money(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def line_price(product: dict, contract: dict | None, today: date) -> tuple[Decimal, str, list[str]]:
    """Return (unit price, source, flags): contract if valid today, else list."""
    if contract and contract["valid_from"] <= today <= contract["valid_to"]:
        return contract["contract_price"], "contract", []
    flags = ["expired_contract"] if contract and contract["valid_to"] < today else []
    return product["list_price"], "list", flags


def price_line(line: dict, customer_id: str, discount_pct: Decimal, data: dict, today: date, rules: dict) -> dict:
    flags = []
    if line["extraction_confidence"] < rules["min_extraction_confidence"]:
        flags.append("low_confidence")
    product = data["products"].get(line["part_number"])
    if product is None:
        return {**line, "unit_price": None, "price_source": None, "list_total": None,
                "net_total": None, "flags": flags + ["unknown_part"]}

    if product["status"] != "active":
        flags.append("discontinued")
    unit, source, price_flags = line_price(product, data["contracts"].get((customer_id, line["part_number"])), today)
    qty = Decimal(line["quantity"])
    return {
        **line,
        "unit_price": unit,
        "price_source": source,
        "list_total": money(product["list_price"] * qty),
        "net_total": money(unit * qty * (1 - discount_pct / 100)),
        "flags": flags + price_flags,
    }


def price_quote(draft: dict, data: dict, today: date, rules: dict) -> dict:
    discount = Decimal(str(draft["proposed_discount_pct"]))
    lines = [price_line(l, draft["customer_id"], discount, data, today, rules) for l in draft["lines"]]
    priced = [l for l in lines if l["net_total"] is not None]
    net = sum((l["net_total"] for l in priced), Decimal(0))
    list_total = sum((l["list_total"] for l in priced), Decimal(0))
    return {
        "lines": lines,
        "net_total": net,
        "list_total": list_total,
        "effective_discount": effective_discount(net, list_total),
    }


def effective_discount(net_total: Decimal, list_total: Decimal) -> Decimal:
    """1 - net / list total; measured against list price, not contract price."""
    return Decimal(0) if list_total == 0 else 1 - net_total / list_total
