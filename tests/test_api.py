import json

import pytest
from fastapi.testclient import TestClient

from app import config, reporting, store
from app.api import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    people = reporting.load(config.data_dir() / "reporting_db")["approvers"].values()
    ids = {
        "specialist": next(a["approver_id"] for a in people if a["role"] == "quote_specialist"),
        "approver": next(a["approver_id"] for a in people if a["role"] == "vp_sales"),
    }
    with store.connect(config.db_path()) as conn:
        store.save_quote(conn, {
            "draft_id": "D1", "rfq_id": "R1", "customer_id": "C1", "created_at": "2026-10-12T08:00:00-05:00",
            "lines_key": "P1x1", "status": "approver_required", "net_total": 100.0,
            "effective_discount_pct": 30.0, "approver_id": ids["approver"],
            "specialist_review_flags": [], "duplicate_of": None,
        }, config.now(), "system")
    return TestClient(app), ids


def test_approver_cannot_act_before_specialist(client):
    c, ids = client
    r = c.post("/quotes/D1/approve", headers={"X-User-Id": ids["approver"]})
    assert r.status_code == 403
    assert c.get("/quotes/D1", headers={"X-User-Id": ids["specialist"]}).json()["state"] == "pending_specialist"
    actions = [a["action"] for a in c.get("/quotes/D1/audit", headers={"X-User-Id": ids["specialist"]}).json()]
    assert "quote_approve_denied" in actions


def test_specialist_then_approver_then_409(client):
    c, ids = client
    h = lambda who: {"X-User-Id": ids[who]}
    assert c.post("/quotes/D1/approve", headers=h("specialist")).json()["state"] == "pending_approver"
    assert c.post("/quotes/D1/approve", headers=h("specialist")).status_code == 403
    assert c.post("/quotes/D1/approve", headers=h("approver")).json()["state"] == "approved"
    assert c.post("/quotes/D1/reject", headers=h("approver")).status_code == 409
