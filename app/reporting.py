"""Read-only access to the reporting DB export. Never writes back."""
import csv
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path


def _rows(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _date(s: str) -> date | None:
    return date.fromisoformat(s) if s else None


def load(directory: Path) -> dict:
    """Load the export into plain dicts keyed for lookup."""
    products = {
        r["part_number"]: {**r, "list_price": Decimal(r["list_price"])}
        for r in _rows(directory / "products.csv")
    }
    customers = {r["customer_id"]: r for r in _rows(directory / "customers.csv")}
    contracts = {
        (r["customer_id"], r["part_number"]): {
            **r,
            "contract_price": Decimal(r["contract_price"]),
            "valid_from": _date(r["valid_from"]),
            "valid_to": _date(r["valid_to"]),
        }
        for r in _rows(directory / "contract_prices.csv")
    }
    approvers = {
        r["approver_id"]: {
            **r,
            "out_of_office_from": _date(r["out_of_office_from"]),
            "out_of_office_to": _date(r["out_of_office_to"]),
        }
        for r in _rows(directory / "approvers.csv")
    }
    meta = json.loads((directory / "export_metadata.json").read_text())
    return {
        "products": products,
        "customers": customers,
        "contracts": contracts,
        "approvers": approvers,
        "exported_at": datetime.fromisoformat(meta["exported_at"]),
    }


def age_hours(as_of: datetime, now: datetime) -> float:
    return (now - as_of).total_seconds() / 3600


def is_export_stale(exported_at: datetime, now: datetime, rules: dict) -> bool:
    return age_hours(exported_at, now) > rules["max_export_age_hours"]
