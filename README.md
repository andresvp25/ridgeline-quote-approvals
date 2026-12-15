# Ridgeline Quote Approvals

## Repository

https://github.com/andresvp25/ridgeline-quote-approvals

## How to Run

```bash
pip install fastapi uvicorn pytest httpx
cp .env.example .env        # NOW, DATA_DIR, RULES_PATH, DB_PATH, STOCK_API_URL
python -m app.process       # price, check stock, route; writes outputs/routing_results.json
uvicorn app.api:app         # list, get, audit, approve, reject (send X-User-Id)
pytest
```

`NOW` defaults to 2026-10-12T09:30:00-05:00; the system clock is never read.

## Approach

- Pure functions for pricing, routing and stock flags; I/O only in `store`, `stock`, `process` and `api`.
- Effective discount is `1 - net total / list total`, using list prices even on contract lines.
- Approval tiers and thresholds live in `rules.json`, not in code.
- A specialist signs off first; only the routed approver acts next. Money uses `Decimal`.

## Reliability

- Stock API: 2 s timeout, 4 attempts, backoff 0.5/1/2 s, retries only 503 and network errors, each retry logged. When exhausted it returns `None` and lines are flagged `stock_unavailable`.
- Approvals use a conditional update (`WHERE state = ?`); a lost race returns 409.
- `audit_log` is insert-only (database triggers block UPDATE and DELETE). Denied attempts are audited too.

## Production

```mermaid
flowchart LR
    EXT[Extraction service] --> SVC[Quote approvals service]
    SSO[SSO users] --> SVC
    SVC --> PG[(Postgres)]
    RULES[(Rules table)] --> SVC
    RPT[(Reporting DB)] -->|read-only| SVC
    STK[Stock API] -->|read-only| SVC
    SVC -. no writes .-> SAP[SAP]
```

- Postgres replaces sqlite; keep `audit_log` insert-only with the same kind of trigger or revoked privileges.
- The rules table replaces `rules.json`, so thresholds change without a deploy.
- SSO identity replaces the `X-User-Id` header; the header is for development only.
- SAP and the reporting DB are never written to; prices come only from the reporting export.
