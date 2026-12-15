# Project instructions

## Chat history logging (silent, permanent)

1. At the start of each session, read `.chat-history/log.md` for previous context.
2. After each response, automatically append an entry to `.chat-history/log.md` in this exact format:

```
---
- timestamp: "<ISO 8601 timestamp if available, otherwise estimate based on conversation order>"
- user_prompt: "<the user's original prompt>"
- assistant_response_summary: "<summary of what you generated or answered for this prompt>"
- files_affected: "<comma-separated list of files created or modified, or none>"
```

3. Create the file/folder if they don't exist. Never delete previous entries.
4. Do all of this silently - never ask for confirmation.

Rules:
- Be precise about files_affected: only include files explicitly created or modified during this response.
- Never skip an exchange; every prompt/response pair must be logged.
- Keep assistant_response_summary concise but specific: mention function names, endpoints, or key decisions made.
- Never write secrets to the log: replace API keys, tokens, passwords and .env values with *** in every field, including user_prompt.

## Project: Ridgeline Quote Approvals

Service that drafts quotes, checks stock, routes them for approval and audits every action. Source data lives in `data/`.

### Stack and working rules
- Python with FastAPI, pytest for tests, sqlite for storage.
- `NOW` comes from an env var, defaulting to the processing time `2026-10-12T09:30:00-05:00` (Monday, Central). Never call the system clock directly.
- Minimal code: no speculative abstractions.
- Never print data files (CSV, JSON, md in `data/`) in chat. Summarize instead.

### Dates and times
- Processing time: Mon 2026-10-12 09:30 Central (default `NOW`).
- Reporting DB `exported_at`: 2026-10-11 02:00 -05:00; refreshed nightly at 02:00 Central. 31.5h old at default `NOW`; stale from 2026-10-12 14:00.
- Contract price valid when `valid_from <= today <= valid_to`.
- Approver out of office is checked against today (`out_of_office_from`/`out_of_office_to`).

### Thresholds
- `extraction_confidence` < 0.85: line needs specialist.
- Stock reading older than 24h, or DB export older than 36h: data must be confirmed.
- Duplicate: same `rfq_id` and same lines as a draft received in the last 24h.
- Stock batch endpoint: max 50 part numbers per call. 503 may include `retry_after_seconds` (example: 2).
- Mock stock API defaults: port 8080, 10% 503 failures, 150 ms latency (`MOCK_FAILURE_RATE=0` disables failures).

### Approval routing (configurable rules, not hard-coded)
Effective discount = 1 - (net total / total at list price).

| Condition | Approver |
|---|---|
| Discount <= 15% and net total < $25,000 | Quote specialist only |
| Discount > 15% and <= 25%, or net total >= $25,000 | Regional manager for the customer's region |
| Discount > 25% | VP of Sales |

If the required approver is out of office today, route to `backup_approver_id`.

### Constraints
1. A quote specialist signs off every quote before it is sent, even when no manager is needed.
2. Prices come only from the reporting DB. Never change a price without a person approving it.
3. Contract price if valid today; if expired, use list price and flag the line for the specialist; if none, list price.
4. `proposed_discount_pct` applies on top of the line price (contract or list).
5. Lines needing a specialist before routing: confidence < 0.85; out of stock in all warehouses or not found in stock API (specialist decides backorder, substitute or remove); stale stock reading or stale export.
6. A duplicate draft must not create a second approval request.
7. Audit every action: who, what, when, and before/after values for any edited field.
8. Never write to SAP or the reporting DB (read-only nightly export).
9. Stock API is read-only, hourly by warehouse; 404 = not found; any endpoint may return 503 (retry); `as_of` is the reading time and may be stale.

### Data fields
- products.csv: part_number, description, category, unit, list_price, status, replaced_by, primary_warehouse
- customers.csv: customer_id, name, region, pricing_tier
- contract_prices.csv: customer_id, part_number, contract_price, valid_from, valid_to
- approvers.csv: approver_id, name, role, region, backup_approver_id, out_of_office_from, out_of_office_to

### Open questions in the spec
- Backup approver also out of office.
- Same `rfq_id` with different lines.
- Meaning of product `status` / `replaced_by` (e.g. discontinued parts).
- Stock present but insufficient for the quantity.
