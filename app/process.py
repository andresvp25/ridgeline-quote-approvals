"""Batch run: price, check stock, route and audit every draft; write outputs/routing_results.json.

Usage: python -m app.process
"""
import json
import os
from datetime import datetime
from decimal import Decimal

from app import config, pricing, reporting, routing, stock, store

ACTOR = "system"
OUTPUT = config.ROOT / "outputs" / "routing_results.json"


def _round(x: Decimal | None) -> float | None:
    return None if x is None else float(pricing.money(x))


def route_draft(draft: dict, data: dict, stock_result: dict | None, earlier: list[dict],
                now: datetime, rules: dict) -> dict:
    """Pure: the routing result for one draft."""
    today = now.date()
    quote = pricing.price_quote(draft, data, today, rules)
    duplicate_of = routing.find_duplicate(draft, earlier, rules)
    result = {
        "draft_id": draft["draft_id"],
        "status": None,
        "net_total": _round(quote["net_total"]),
        "effective_discount_pct": _round(quote["effective_discount"] * 100),
        "approver_id": None,
        "specialist_review_flags": [],
        "duplicate_of": duplicate_of,
    }
    if duplicate_of:
        result["status"] = "duplicate"
        return result

    flags = []
    if reporting.is_export_stale(data["exported_at"], now, rules):
        flags.append({"line": None, "reason": "stale_export"})
    for line in quote["lines"]:
        reasons = list(line["flags"])
        if stock_result is None:
            reasons.append("stock_unavailable")
        else:
            reasons += stock.stock_flags(line["part_number"], stock_result, now, rules)
        flags += [{"line": line["line"], "reason": r} for r in reasons]

    role = routing.required_role(quote["effective_discount"], quote["net_total"], rules)
    if role == rules["approval_tiers"][-1]["role"]:
        result["status"] = "specialist_only"
    else:
        result["status"] = "approver_required"
        region = data["customers"][draft["customer_id"]]["region"]
        result["approver_id"] = routing.find_approver(role, region, data["approvers"], today)
        if result["approver_id"] is None:
            flags.append({"line": None, "reason": "no_available_approver"})
    result["specialist_review_flags"] = flags
    return result


def run(drafts: list[dict], conn, data: dict, stock_result: dict | None, now: datetime, rules: dict) -> list[dict]:
    """Process in received order (for duplicate detection); return results in input order."""
    results = {}
    for draft in sorted(drafts, key=lambda d: datetime.fromisoformat(d["created_at"])):
        result = route_draft(draft, data, stock_result, store.earlier_quotes(conn, draft["rfq_id"]), now, rules)
        store.save_quote(conn, {
            **result,
            "rfq_id": draft["rfq_id"],
            "customer_id": draft["customer_id"],
            "created_at": draft["created_at"],
            "lines_key": routing.lines_key(draft["lines"]),
        }, now, ACTOR)
        results[draft["draft_id"]] = result
    conn.commit()
    return [results[d["draft_id"]] for d in drafts]


def main() -> None:
    now, rules = config.now(), config.load_rules()
    data = reporting.load(config.data_dir() / "reporting_db")
    drafts = json.loads((config.data_dir() / "draft_quotes.json").read_text())["drafts"]
    parts = [l["part_number"] for d in drafts for l in d["lines"]]
    stock_result = stock.fetch_stock(parts, os.getenv("STOCK_API_URL", "http://localhost:8080"))
    with store.connect(config.db_path()) as conn:
        results = run(drafts, conn, data, stock_result, now, rules)
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
