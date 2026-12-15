"""SQLite storage: quotes table plus an insert-only audit_log."""
import json
import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS quotes (
    draft_id TEXT PRIMARY KEY,
    rfq_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    lines_key TEXT NOT NULL,
    status TEXT NOT NULL,
    net_total TEXT,
    effective_discount_pct TEXT,
    approver_id TEXT,
    duplicate_of TEXT,
    specialist_review_flags TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending_specialist'
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    field TEXT,
    before TEXT,
    after TEXT
);
CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is insert-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is insert-only'); END;
"""

FIELDS = ("rfq_id", "customer_id", "created_at", "lines_key", "status", "net_total",
          "effective_discount_pct", "approver_id", "duplicate_of", "specialist_review_flags")


def connect(path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    if "state" not in [r["name"] for r in conn.execute("PRAGMA table_info(quotes)")]:  # older db files
        conn.execute("ALTER TABLE quotes ADD COLUMN state TEXT NOT NULL DEFAULT 'pending_specialist'")
    return conn


def _text(value) -> str | None:
    if value is None or isinstance(value, str):
        return value
    return json.dumps(value)


def audit(conn, at: datetime, actor: str, action: str, entity_id: str,
          field: str | None = None, before=None, after=None) -> None:
    conn.execute(
        "INSERT INTO audit_log (at, actor, action, entity_id, field, before, after) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (at.isoformat(), actor, action, entity_id, field, _text(before), _text(after)),
    )


def earlier_quotes(conn, rfq_id: str) -> list[dict]:
    rows = conn.execute("SELECT draft_id, rfq_id, created_at, lines_key FROM quotes WHERE rfq_id = ?", (rfq_id,))
    return [dict(r) for r in rows]


def save_quote(conn, quote: dict, at: datetime, actor: str) -> None:
    """Insert or update a quote; audit creation and every changed field with before/after."""
    new = {f: _text(quote[f]) for f in FIELDS}
    row = conn.execute("SELECT * FROM quotes WHERE draft_id = ?", (quote["draft_id"],)).fetchone()
    if row is None:
        conn.execute(
            f"INSERT INTO quotes (draft_id, {', '.join(FIELDS)}) VALUES ({', '.join('?' * (len(FIELDS) + 1))})",
            (quote["draft_id"], *new.values()),
        )
        audit(conn, at, actor, "quote_created", quote["draft_id"], after=new)
        return
    changed = {f: v for f, v in new.items() if row[f] != v}
    if changed:
        conn.execute(
            f"UPDATE quotes SET {', '.join(f'{f} = ?' for f in changed)} WHERE draft_id = ?",
            (*changed.values(), quote["draft_id"]),
        )
        for f, v in changed.items():
            audit(conn, at, actor, "quote_updated", quote["draft_id"], f, row[f], v)
