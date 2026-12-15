import json
import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_NOW = "2026-10-12T09:30:00-05:00"


def now() -> datetime:
    """Current time for all business rules; never use the system clock."""
    return datetime.fromisoformat(os.getenv("NOW", DEFAULT_NOW))


def data_dir() -> Path:
    return Path(os.getenv("DATA_DIR", ROOT / "data"))


def db_path() -> Path:
    return Path(os.getenv("DB_PATH", ROOT / "quotes.db"))


def load_rules(path: Path | None = None) -> dict:
    path = path or Path(os.getenv("RULES_PATH", ROOT / "rules.json"))
    return json.loads(Path(path).read_text())
