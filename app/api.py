"""FastAPI service: list/get/audit quotes; specialist then routed approver approve or reject.

Run with: uvicorn app.api:app
"""
import json
from contextlib import closing

from fastapi import FastAPI, Header, HTTPException

from app import config, reporting, store

app = FastAPI(title="Ridgeline quote approvals")


def _user(conn, user_id: str | None, action: str, entity_id: str) -> dict:
    """Resolve the X-User-Id to an approver record; audit and reject unknown users."""
    users = reporting.load(config.data_dir() / "reporting_db")["approvers"]
    if user_id is None or user_id not in users:
        store.audit(conn, config.now(), user_id or "anonymous", f"{action}_denied", entity_id, "reason", None, "unknown_user")
        conn.commit()
        raise HTTPException(401, "missing or unknown X-User-Id")
    return users[user_id]


def _row(row) -> dict:
    return {**dict(row), "specialist_review_flags": json.loads(row["specialist_review_flags"])}


def _get(conn, draft_id: str):
    row = conn.execute("SELECT * FROM quotes WHERE draft_id = ?", (draft_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "quote not found")
    return row


def _read(user_id: str | None, action: str, entity_id: str, query):
    with closing(store.connect(config.db_path())) as conn:
        user = _user(conn, user_id, action, entity_id)
        result = query(conn)
        store.audit(conn, config.now(), user["approver_id"], action, entity_id)
        conn.commit()
        return result


@app.get("/quotes")
def list_quotes(x_user_id: str | None = Header(None)):
    return _read(x_user_id, "quotes_listed", "quotes",
                 lambda c: [_row(r) for r in c.execute("SELECT * FROM quotes ORDER BY draft_id")])


@app.get("/quotes/{draft_id}")
def get_quote(draft_id: str, x_user_id: str | None = Header(None)):
    return _read(x_user_id, "quote_viewed", draft_id, lambda c: _row(_get(c, draft_id)))


@app.get("/quotes/{draft_id}/audit")
def get_audit(draft_id: str, x_user_id: str | None = Header(None)):
    def query(conn):
        _get(conn, draft_id)
        return [dict(r) for r in conn.execute("SELECT * FROM audit_log WHERE entity_id = ? ORDER BY id", (draft_id,))]
    return _read(x_user_id, "audit_viewed", draft_id, query)


def _decide(draft_id: str, user_id: str | None, decision: str) -> dict:
    action = f"quote_{decision}"
    with closing(store.connect(config.db_path())) as conn:
        user = _user(conn, user_id, action, draft_id)
        quote = _get(conn, draft_id)
        state = quote["state"]

        def deny(code: int, reason: str):
            store.audit(conn, config.now(), user["approver_id"], f"{action}_denied", draft_id, "reason", state, reason)
            conn.commit()
            raise HTTPException(code, reason)

        if quote["status"] == "duplicate" or state not in ("pending_specialist", "pending_approver"):
            deny(409, f"quote is not awaiting a decision (state: {state})")
        if state == "pending_specialist":
            allowed = user["role"] == "quote_specialist"
        else:
            allowed = user["approver_id"] == quote["approver_id"]
        if not allowed:
            deny(403, f"{user['approver_id']} may not act on a quote in state {state}")

        if decision == "reject":
            new = "rejected"
        elif state == "pending_specialist" and quote["status"] == "approver_required":
            new = "pending_approver"
        else:
            new = "approved"
        # Conditional update: only succeeds if nobody changed the state since we read it.
        changed = conn.execute("UPDATE quotes SET state = ? WHERE draft_id = ? AND state = ?",
                               (new, draft_id, state)).rowcount
        if not changed:
            deny(409, "quote status already changed")
        store.audit(conn, config.now(), user["approver_id"], action, draft_id, "state", state, new)
        conn.commit()
        return _row(_get(conn, draft_id))


@app.post("/quotes/{draft_id}/approve")
def approve(draft_id: str, x_user_id: str | None = Header(None)):
    return _decide(draft_id, x_user_id, "approve")


@app.post("/quotes/{draft_id}/reject")
def reject(draft_id: str, x_user_id: str | None = Header(None)):
    return _decide(draft_id, x_user_id, "reject")


@app.patch("/quotes/{draft_id}")
def patch_quote(draft_id: str, x_user_id: str | None = Header(None)):
    with closing(store.connect(config.db_path())) as conn:
        store.audit(conn, config.now(), x_user_id or "anonymous", "quote_patch_rejected", draft_id)
        conn.commit()
    raise HTTPException(501, "editing quotes is not implemented")
