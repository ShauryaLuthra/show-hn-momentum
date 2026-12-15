"""Download once, reuse after.

Every answer from a website is saved as a file under data/raw/.
A second run reads the file instead of asking again, so it is fast and
gives the same results. Email addresses are removed before saving.
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"

# something@something.letters  (but not "git@github.com:...", which is a code link)
EMAIL = re.compile(r"\b(?!git@)[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def remove_emails(value):
    """Return a copy of the data with every email address blanked out."""
    if isinstance(value, str):
        return EMAIL.sub("[email removed]", value)
    if isinstance(value, list):
        return [remove_emails(item) for item in value]
    if isinstance(value, dict):
        return {key: remove_emails(item) for key, item in value.items()}
    return value


def load(name):
    """Return {"fetched_at": ..., "data": ...} if already saved, otherwise None."""
    path = RAW_DIR / f"{name}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save(name, data):
    """Save one answer, with the time we downloaded it."""
    path = RAW_DIR / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data": remove_emails(data),
    }
    path.write_text(json.dumps(record), encoding="utf-8")
    return record
