"""Source adapter contract and deterministic record normalization."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import re


@dataclass(frozen=True)
class Record:
    source_type: str
    source_id: str
    locator: dict
    text: str
    citation: str
    metadata: dict = field(default_factory=dict)
    timestamp_raw: str | None = None
    entities: tuple[str, ...] = ()


@dataclass(frozen=True)
class Issue:
    locator: dict
    message: str


def canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def evidence_id(revision: str, path: str, locator: dict) -> str:
    key = canonical([revision, path, locator]).encode("utf-8")
    return "ev_" + sha256(key).hexdigest()


def utc(value: str | None) -> str | None:
    """Normalize explicitly zoned ISO dates only. Date-only and naive times stay raw."""
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


# Surface mentions supplement identifiers explicitly emitted by structured adapters.
# Keep the whole multi-part token (including incident year/number) in the B-tree.
IDENTIFIER = re.compile(r"(?<![\w-])[A-Z][A-Z0-9]*(?:-[A-Za-z0-9]+)*-\d[A-Za-z0-9]*(?:-[A-Za-z0-9]+)*(?![\w-])")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\d)")
# These literal forms also occur outside structured fields in emails and messages.
BUCKET = re.compile(r"(?<![\w-])mwi-[a-z0-9]+(?:-[a-z0-9]+)+(?![\w-])")
FILENAME = re.compile(
    r"(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:pdf|docx|md|txt|csv|json|log|tar\.gz|zip|parquet)"
    r"(?![\w-])", re.IGNORECASE,
)


def identifiers(record: Record) -> list[str]:
    values = {record.source_id, *record.entities}
    for pattern in (IDENTIFIER, EMAIL, IPV4, BUCKET, FILENAME):
        values.update(pattern.findall(record.text))
    return sorted(value for value in values if value)
