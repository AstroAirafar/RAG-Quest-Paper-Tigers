"""Shared source audit, strict ingestion gate and original-evidence resolution."""

from collections import Counter
from contextlib import closing
import csv
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3

from . import __version__, store
from .adapters.database import dictionary
from .model import Issue, Record, canonical, evidence_id, utc
from .sources import PIN, adapter_name, checksum, protect_raw, reader, snapshot, source_path


class Rejected(ValueError):
    def __init__(self, report: dict):
        super().__init__("Source validation failed. The ingest transaction was rolled back.")
        self.report = report


def _measure(path: Path, adapter: str, report: dict, entry: dict) -> int | None:
    """Count source rows independently of the adapter for the tabular/event formats."""
    if adapter == "database":
        schema = dictionary(path)
        report["databases"][entry["path"]] = schema
        if schema["foreign_key_violations"]:
            entry["issues"].append({"message": "Declared SQLite foreign keys have violations. See data dictionary."})
        return schema["row_count"]
    if adapter == "comms":
        with path.open(encoding="utf-8-sig") as stream:
            rows = json.load(stream)
        if not isinstance(rows, list):
            raise ValueError("Expected an array of communication records")
        return len(rows)
    if adapter == "logs":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            entry["physical_lines"] = sum(1 for _ in stream)
            if path.suffix == ".csv":
                stream.seek(0)
                rows = csv.reader(stream)
                next(rows, None)
                return sum(1 for _ in rows)
            return entry["physical_lines"]
    return None


def _missing_reference(record: Record) -> str | None:
    if record.source_type == "email":
        if any(not ref["exists"] for ref in record.metadata["attachment_refs"]):
            return "Referenced attachment unavailable in the dataset"
    if record.source_type == "slack":
        context = record.metadata["context"]
        if not context["user_directory"] or not context["channel_directory"]:
            return "Missing or ambiguous Slack user/channel directory record"
        if record.metadata["raw"]["is_thread_reply"] and not context["parent_message_id"]:
            return "Missing or ambiguous Slack thread parent"
    return None


def analyze(root: Path, conn: sqlite3.Connection | None = None) -> dict:
    original = snapshot(root)
    report = dict(format_version=1, pipeline_version=__version__, dataset_revision=original.revision,
                  git_head=original.git_head, official_pin=PIN, content_sha256=original.content_sha256,
                  files=original.files, issues=original.issues.copy(), databases={}, evidence_by_type={})
    types = Counter()
    for entry in report["files"]:
        name, adapter = entry["path"], entry["adapter"]
        entry.update(parsed=0, failed_rows=0, expected_rows=None, issues=[])
        if adapter is None:
            entry["status"] = "unsupported"
            entry["issues"].append({"message": "Unsupported source path or format"})
            continue
        seen = set()
        bounds = []
        try:
            path = source_path(root, name)
            entry["expected_rows"] = _measure(path, adapter, report, entry)
            for record in reader(adapter)(root, name):
                if isinstance(record, Issue):
                    entry["issues"].append(asdict(record))
                    entry["failed_rows"] += 1
                    continue
                eid = evidence_id(original.revision, name, record.locator)
                if eid in seen or not record.locator or not record.text.strip() or not record.source_id:
                    entry["issues"].append(dict(locator=record.locator, message="Duplicate locator or empty evidence"))
                    entry["failed_rows"] += 1
                    continue
                seen.add(eid)
                if problem := _missing_reference(record):
                    entry["issues"].append(dict(locator=record.locator, message=problem))
                if timestamp := utc(record.timestamp_raw):
                    bounds = [min(bounds[0], timestamp), max(bounds[1], timestamp)] if bounds else [timestamp, timestamp]
                if conn is not None:
                    store.insert(conn, name, eid, record)
                types[record.source_type] += 1
                entry["parsed"] += 1
            accounted = entry["parsed"] + entry["failed_rows"]
            if entry["expected_rows"] is not None and entry["expected_rows"] != accounted:
                entry["issues"].append({"message": f"Source count {entry['expected_rows']} differs from parsed + failed {accounted}"})
        except (ValueError, OSError, sqlite3.DatabaseError, csv.Error) as exc:
            entry["issues"].append({"message": str(exc), "scope": "file"})
        entry["status"] = "failed" if entry["issues"] else "ok"
        entry["timestamp_utc_range"] = bounds or None
    latest = snapshot(root)
    if (latest.content_sha256, latest.revision, latest.issues) != (
            original.content_sha256, original.revision, original.issues):
        report["issues"].append("The dataset changed during the scan.")
    files = report["files"]
    report["evidence_by_type"] = dict(sorted(types.items()))
    report["totals"] = dict(files=len(files), bytes=sum(f["bytes"] for f in files),
                            parsed=sum(types.values()), failed_rows=sum(f["failed_rows"] for f in files),
                            failed_files=sum(f["status"] == "failed" for f in files),
                            unsupported_files=sum(f["status"] == "unsupported" for f in files))
    report["valid"] = not report["issues"] and all(f["status"] == "ok" for f in files)
    return report


def ingest(root: Path, path: Path) -> dict:
    protect_raw(root, path)
    if not root.is_dir():
        raise ValueError(f"Missing dataset directory: {root}")
    with store.rebuild(path) as conn:
        report = analyze(root, conn)
        if not report["valid"]:
            report["totals"]["indexed"] = 0
            raise Rejected(report)
        store.finish(conn, report)
    return report


def inspect(root: Path, conn: sqlite3.Connection, eid: str) -> dict:
    row = conn.execute("SELECT * FROM evidence WHERE evidence_id=?", (eid,)).fetchone()
    if row is None:
        raise ValueError(f"Unknown evidence ID: {eid}")
    manifest = store.manifest_for(conn)
    current = snapshot(root)
    if current.content_sha256 != manifest["content_sha256"] or current.revision != manifest["dataset_revision"]:
        raise ValueError("The original dataset differs from this index. Supply the matching checkout or rebuild.")
    relative = row["source_path"]
    path = source_path(root, relative)
    locator = json.loads(row["locator"])
    # Go through the same structural reader against the raw file, then verify the result.
    # Closing matters when returning early from a PDF, CSV or SQLite generator on Windows.
    with closing(reader(adapter_name(relative))(root, relative)) as records:
        for record in records:
            if isinstance(record, Record) and record.locator == locator:
                if record.text != row["text"] or canonical(record.metadata) != row["metadata"]:
                    raise ValueError("The original record differs from the indexed record.")
                return {**asdict(record), "entities": json.loads(row["entities"]), "evidence_id": eid,
                        "source_path": relative, "source_sha256": checksum(path),
                        "timestamp_utc": row["timestamp_utc"], "dataset_revision": current.revision}
    raise ValueError("Indexed locator does not resolve in the original source.")
