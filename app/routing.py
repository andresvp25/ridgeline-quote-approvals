"""Pure routing: approval tier, out-of-office backup, duplicate detection."""
from datetime import date, datetime, timedelta
from decimal import Decimal


def required_role(effective_discount: Decimal, net_total: Decimal, rules: dict) -> str:
    """First tier whose conditions match (any condition); last tier is the default."""
    for tier in rules["approval_tiers"]:
        conditions = []
        if "discount_over" in tier:
            conditions.append(effective_discount > Decimal(str(tier["discount_over"])))
        if "net_total_at_least" in tier:
            conditions.append(net_total >= Decimal(str(tier["net_total_at_least"])))
        if not conditions or any(conditions):
            return tier["role"]


def is_out_of_office(approver: dict, today: date) -> bool:
    start, end = approver["out_of_office_from"], approver["out_of_office_to"]
    return bool(start and end and start <= today <= end)


def find_approver(role: str, region: str, approvers: dict, today: date) -> str | None:
    """Approver for role (and region, for regional roles), following backups while out of office."""
    candidates = [a for a in approvers.values() if a["role"] == role and a["region"] in (region, "ALL")]
    if not candidates:
        return None
    current, seen = candidates[0], set()
    while is_out_of_office(current, today):
        seen.add(current["approver_id"])
        backup = approvers.get(current["backup_approver_id"])
        if backup is None or backup["approver_id"] in seen:
            return None
        current = backup
    return current["approver_id"]


def lines_key(lines: list[dict]) -> str:
    return "|".join(sorted(f"{l['part_number']}x{l['quantity']}" for l in lines))


def find_duplicate(draft: dict, earlier: list[dict], rules: dict) -> str | None:
    """draft_id of an earlier draft with the same rfq_id and lines received within the window.

    `earlier` items need draft_id, rfq_id, created_at (ISO) and lines_key.
    """
    received = datetime.fromisoformat(draft["created_at"])
    window = timedelta(hours=rules["duplicate_window_hours"])
    key = lines_key(draft["lines"])
    for e in earlier:
        if e["draft_id"] == draft["draft_id"] or e["rfq_id"] != draft["rfq_id"] or e["lines_key"] != key:
            continue
        if timedelta(0) <= received - datetime.fromisoformat(e["created_at"]) <= window:
            return e["draft_id"]
    return None
