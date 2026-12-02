"""Streaming parsers with one-based physical locators for all three MWI log formats."""

import csv
import json
import re
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from ..model import Issue, Record


_COLUMNS = {
    "gifting_events.csv": {"timestamp_utc", "viewer_id", "viewer_created_at", "viewer_ip",
                           "creator_id", "item_type", "amount_inr"},
    "payment_gateway.csv": {"timestamp_utc", "txn_id", "gateway_ref", "event_type",
                            "amount_inr", "status", "error_code"},
}
_ACL_FIELDS = {"timestamp_utc", "actor_ip", "resource", "action", "status", "details"}
_TAG = re.compile(r"^\[(?P<tag>[A-Z_]+)\]\s+")
_PROCESS = re.compile(r"^(?:(?P<host>[\w.-]+) )?(?P<process>[\w.-]+(?:\([\w:]+\))?)"
                      r"(?:\[(?P<pid>\d+)\])?:\s*(?P<message>.*)$")
_KV = re.compile(r'(\w+)=(?:"([^"]*)"|(\S+))(?=\s|$)')
_IP = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\d)")
_REFERENCE_FIELDS = {"actor", "target", "node", "host", "incident", "gateway_ref", "resource", "ip"}


def _timestamp(raw: str) -> str:
    if not isinstance(raw, str):
        raise ValueError("expected a timestamp string")
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError("invalid event timestamp") from exc
    if dt.tzinfo is None:
        raise ValueError("missing timezone on event timestamp")
    return raw


def _record(path: Path, locator: dict, raw: str, fields: dict, **context) -> Record:
    timestamp = _timestamp(fields.get("timestamp_utc"))
    entities = [
        value for key, value in fields.items()
        if isinstance(value, str) and value and (key.endswith(("_id", "_ip")) or key in _REFERENCE_FIELDS)
    ]
    if resource := fields.get("resource"):
        if resource.startswith("s3://"):
            bucket, _, key = resource[5:].partition("/")
            entities.append(bucket)
            if key:
                entities.extend([key, key.rsplit("/", 1)[-1]])
    if "amount_inr" in fields:
        if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", fields["amount_inr"]):
            raise ValueError("invalid decimal amount_inr")
        amount = Decimal(fields["amount_inr"])
        # Decimal strings retain exact precision across SQLite/JSON consumers.
        context["amount"] = {"currency": "INR", "value": format(amount, "f")}
    if path.suffix == ".log":
        entities.extend(_IP.findall(raw))
    line = locator["line"]
    return Record(source_type="log", source_id=f"{path.name}:{line}", locator=locator, text=raw,
                  citation=f"[LOG: {path.name}:{line}]", metadata={"fields": fields, **context},
                  timestamp_raw=timestamp, entities=tuple(dict.fromkeys(entities)))


def _text_fields(raw: str) -> dict:
    timestamp, space, body = raw.partition(" ")
    if not space or not body.strip():
        raise ValueError("missing timestamp or event")
    fields = {"timestamp_utc": timestamp}
    tag = _TAG.match(body)
    if tag:
        fields["tag"] = tag["tag"]
        body = body[tag.end():]
    if re.match(r"^\w+=", body):
        # Match across the entire message to keep spaces and inner equals signs
        # inside quoted values (e.g. a claimant or a denied query).
        pos = 0
        while pos < len(body):
            match = _KV.match(body, pos)
            if not match or (match[3] and match[3].startswith('"')):
                raise ValueError("malformed key/value event")
            key = match[1]
            if key in fields:
                raise ValueError(f"duplicate event field {key}")
            fields[key] = match[2] if match[2] is not None else match[3]
            pos = match.end()
            while pos < len(body) and body[pos].isspace():
                pos += 1
    elif process := _PROCESS.match(body):
        fields.update({key: value for key, value in process.groupdict().items() if value is not None})
    else:
        # Preserve valid timestamped free text even when there is no process prefix.
        fields["message"] = body
    return fields


class _RowLines:
    """Expose the consumed source lines of each logical CSV row, including embedded CRLF."""

    def __init__(self, stream):
        self.stream = iter(stream)
        self.lines: list[str] = []

    def __iter__(self):
        return self

    def __next__(self):
        line = next(self.stream)
        self.lines.append(line)
        return line

    def pop(self):
        text = "".join(self.lines).removesuffix("\n").removesuffix("\r")
        self.lines.clear()
        return text


def _csv_rows(path, stream) -> Iterator[Record | Issue]:
    source = _RowLines(stream)
    reader = csv.reader(source, strict=True)
    try:
        columns = next(reader)
    except (StopIteration, csv.Error) as exc:
        raise ValueError("missing or malformed CSV header") from exc
    header_text = source.pop()
    if not columns or not all(columns) or len(set(columns)) != len(columns):
        raise ValueError("empty or duplicate CSV header")
    expected = _COLUMNS.get(path.name, {"timestamp_utc"})
    if missing := expected.difference(columns):
        raise ValueError(f"CSV header missing fields: {', '.join(sorted(missing))}")
    while True:
        start = reader.line_num + 1
        try:
            values = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:
            source.pop()
            yield Issue({"line": start, "end_line": reader.line_num}, f"invalid CSV: {exc}")
            continue
        raw = source.pop()
        locator = {"line": start, "end_line": reader.line_num}
        if len(values) != len(columns):
            yield Issue(locator, f"expected {len(columns)} CSV values, got {len(values)}")
            continue
        fields = dict(zip(columns, values, strict=True))
        try:
            record = _record(path, locator, raw, fields, csv_header=header_text)
        except ValueError as exc:
            yield Issue(locator, str(exc))
        else:
            yield record


def parse(root: Path, relative: str) -> Iterator[Record | Issue]:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Log path outside dataset root")
    if path.suffix not in {".csv", ".json", ".log"}:
        raise ValueError(f"Unknown log format: {path.name}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix == ".csv":
            yield from _csv_rows(path, stream)
            return
        for number, line in enumerate(stream, 1):
            raw = line.removesuffix("\n").removesuffix("\r")
            locator = {"line": number}
            try:
                if path.suffix == ".json":
                    fields = json.loads(raw)
                    if not isinstance(fields, dict) or not _ACL_FIELDS.issubset(fields):
                        raise ValueError("missing cloud audit fields")
                    if any(not isinstance(fields[key], str) for key in _ACL_FIELDS):
                        raise ValueError("invalid cloud audit field type")
                else:
                    fields = _text_fields(raw)
                record = _record(path, locator, raw, fields)
            except ValueError as exc:
                yield Issue(locator, str(exc))
            else:
                yield record
