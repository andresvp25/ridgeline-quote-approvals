"""Read-only client for the Ridgeline stock API (batch endpoint)."""
import json
import logging
import time
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 2
BACKOFF_SECONDS = (0.5, 1, 2)  # waits between the 4 attempts
BATCH_SIZE = 50  # API maximum; the server silently truncates beyond this


def _get(url: str, sleep) -> dict | None:
    attempts = len(BACKOFF_SECONDS) + 1
    for attempt in range(1, attempts + 1):
        try:
            with urlopen(url, timeout=TIMEOUT_SECONDS) as resp:
                return json.load(resp)
        except HTTPError as e:
            if e.code != 503:
                raise
            reason = "503 service_unavailable"
        except (URLError, TimeoutError, ConnectionError) as e:
            reason = f"network error: {e}"
        if attempt == attempts:
            log.error("stock API failed after %d attempts (%s): %s", attempts, reason, url)
            return None
        wait = BACKOFF_SECONDS[attempt - 1]
        log.warning("stock API attempt %d/%d failed (%s); retrying in %ss", attempt, attempts, reason, wait)
        sleep(wait)


def fetch_stock(part_numbers: list[str], base_url: str, sleep=time.sleep) -> dict | None:
    """Return {"items": {part: item}, "not_found": set} or None if retries are exhausted."""
    items, not_found = {}, set()
    unique = list(dict.fromkeys(part_numbers))
    for i in range(0, len(unique), BATCH_SIZE):
        query = urlencode({"part_numbers": ",".join(unique[i:i + BATCH_SIZE])})
        body = _get(f"{base_url.rstrip('/')}/v1/stock?{query}", sleep)
        if body is None:
            return None
        items.update({it["part_number"]: it for it in body["items"]})
        not_found.update(body["not_found"])
    return {"items": items, "not_found": not_found}


def stock_flags(part_number: str, stock: dict, now: datetime, rules: dict) -> list[str]:
    """Pure: flags a line for the specialist based on a fetch_stock result."""
    item = stock["items"].get(part_number)
    if item is None:
        return ["not_found"]
    flags = []
    if all(qty <= 0 for qty in item["warehouses"].values()):
        flags.append("out_of_stock")
    age_hours = (now - datetime.fromisoformat(item["as_of"])).total_seconds() / 3600
    if age_hours > rules["max_stock_age_hours"]:
        flags.append("stale_stock")
    return flags
