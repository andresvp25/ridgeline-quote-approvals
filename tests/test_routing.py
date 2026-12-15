from datetime import date
from decimal import Decimal as D

import pytest

from app import config, routing

RULES = config.load_rules()
TODAY = date(2026, 10, 12)


@pytest.mark.parametrize("discount, net, role", [
    ("0.05", "1000", "quote_specialist"),        # tier: specialist only
    ("0.20", "1000", "regional_manager"),        # tier: regional manager
    ("0.30", "1000", "vp_sales"),                # tier: VP of Sales
    ("0.10", "25000", "regional_manager"),       # net total drives regional
    ("0.10", "24999.99", "quote_specialist"),
    ("0.15", "1000", "quote_specialist"),        # 15% boundary is not over
    ("0.1501", "1000", "regional_manager"),
    ("0.25", "1000", "regional_manager"),        # 25% boundary is not over
    ("0.2501", "1000", "vp_sales"),
    ("0.30", "50000", "vp_sales"),               # VP wins over the net-total rule
])
def test_required_role(discount, net, role):
    assert routing.required_role(D(discount), D(net), RULES) == role


def approver(aid, role="regional_manager", region="East", backup=None, ooo=None):
    start, end = ooo or (None, None)
    return {"approver_id": aid, "role": role, "region": region, "backup_approver_id": backup,
            "out_of_office_from": start, "out_of_office_to": end}


def test_approver_in_office():
    people = {"A": approver("A")}
    assert routing.find_approver("regional_manager", "East", people, TODAY) == "A"


def test_backup_when_out_of_office():
    away = (date(2026, 10, 10), date(2026, 10, 14))
    people = {"A": approver("A", backup="B", ooo=away), "B": approver("B", role="vp_sales", region="ALL")}
    assert routing.find_approver("regional_manager", "East", people, TODAY) == "B"


def test_backup_also_out_or_loop_returns_none():
    away = (date(2026, 10, 10), date(2026, 10, 14))
    people = {"A": approver("A", backup="B", ooo=away), "B": approver("B", backup="A", ooo=away)}
    assert routing.find_approver("regional_manager", "East", people, TODAY) is None


def draft(did, created, lines=(("P1", 2),), rfq="R1"):
    return {"draft_id": did, "rfq_id": rfq, "created_at": created,
            "lines": [{"part_number": p, "quantity": q} for p, q in lines]}


def earlier(d):
    return {"draft_id": d["draft_id"], "rfq_id": d["rfq_id"], "created_at": d["created_at"],
            "lines_key": routing.lines_key(d["lines"])}


def test_duplicate_same_rfq_and_lines_within_24h():
    first = draft("D1", "2026-10-11T10:00:00-05:00")
    second = draft("D2", "2026-10-12T09:00:00-05:00", lines=(("P1", 2),))
    assert routing.find_duplicate(second, [earlier(first)], RULES) == "D1"


def test_not_duplicate_outside_window_or_different_lines():
    first = draft("D1", "2026-10-10T10:00:00-05:00")
    assert routing.find_duplicate(draft("D2", "2026-10-12T09:00:00-05:00"), [earlier(first)], RULES) is None
    near = draft("D3", "2026-10-12T08:00:00-05:00")
    other = draft("D4", "2026-10-12T09:00:00-05:00", lines=(("P1", 3),))
    assert routing.find_duplicate(other, [earlier(near)], RULES) is None
