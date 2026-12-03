"""Expose source rows and parsed log fields from the same Phase 1 snapshot."""

from collections import OrderedDict
from copy import deepcopy
import json
from pathlib import Path
import re
import threading

from ..store import manifest_for, open_store


def quote(name):
    return '"' + name.replace('"', '""') + '"'


_NUMERIC_LOG_FIELDS = {
    "duration_sec", "duration_days", "active_strikes", "active_streams", "bytes_rx",
    "dropped_frames", "bitrate_kbps", "jitter_ms", "cpu_pct", "mem_pct", "confidence",
    "pid", "mature_flag",
}
_RESERVED = {"source_path", "line_number", "end_line_number", "event_utc", "raw_text"}
_CACHE = OrderedDict()
_CACHE_LOCK = threading.Lock()


def catalog(conn):
    manifest = manifest_for(conn)
    identity = (manifest.get("dataset_revision"), manifest.get("content_sha256"), manifest.get("pipeline_version"))
    if all(identity):
        with _CACHE_LOCK:
            if identity in _CACHE:
                _CACHE.move_to_end(identity)
                return deepcopy(_CACHE[identity])
    tables = {}

    def add(name, info):
        folded = name.casefold()
        if (folded in tables or folded.startswith(("sqlite_", "__nx_"))
                or folded in {"evidence", "snapshot", "exact", "words"}):
            raise ValueError(f"Ambiguous or reserved analytics table name: {name}")
        if any(c.casefold().startswith("__nx_") for c in info["columns"]):
            raise ValueError(f"Reserved analytics column name in {name}")
        tables[folded] = dict(info, name=name)

    for path, database in manifest["databases"].items():
        for t in database["tables"]:
            add(t["name"], {"source_type": "sql", "source_path": path,
                            "columns": {c["name"]: c["type"] for c in t["columns"]},
                            "primary_key": t["primary_key"], "foreign_keys": t["foreign_keys"],
                            "row_count": t["row_count"]})
    log_fields = {}
    for path, column in conn.execute("""
        SELECT DISTINCT e.source_path, f.key FROM evidence e, json_each(e.metadata, '$.fields') f
        WHERE e.source_type='log' ORDER BY e.source_path, f.key
    """):
        fields = log_fields.setdefault(path, {})
        if column.casefold() in _RESERVED:
            raise ValueError(f"Log field collides with source coordinates: {path} {column}")
        # CSV amounts stay decimal strings. Numeric operational measurements
        # gain numeric affinity in the temporary analysis relation.
        fields[column] = "NUMERIC" if column in _NUMERIC_LOG_FIELDS else "TEXT"
    for entry in manifest["files"]:
        if entry["adapter"] != "logs":
            continue
        path = entry["path"]
        name = "log_" + re.sub(r"[^a-z0-9_]", "_", Path(path).stem.lower())
        fields = dict(log_fields.get(path, {}))
        fields.update(source_path="TEXT", line_number="INTEGER", end_line_number="INTEGER",
                      event_utc="TEXT", raw_text="TEXT")
        add(name, {"source_type": "log", "source_path": path, "columns": fields,
                   "primary_key": ["line_number"], "foreign_keys": [], "row_count": entry["parsed"]})
    result = {"dataset_revision": manifest["dataset_revision"],
              "content_sha256": manifest["content_sha256"], "tables": tables}
    if all(identity):
        with _CACHE_LOCK:
            _CACHE[identity] = deepcopy(result)
            _CACHE.move_to_end(identity)
            while len(_CACHE) > 8:
                _CACHE.popitem(last=False)
    return result


def schema(store_path: Path):
    with open_store(Path(store_path)) as conn:
        return catalog(conn)


def materialize(conn, table):
    """Materialize referenced relations only. Never execute schema DDL from the input."""
    name, cols = table["name"], table["columns"]
    is_log = table["source_type"] == "log"
    columns = []
    values = []
    params = []
    for col, declared_type in cols.items():
        affinity = declared_type.upper()
        # SQLite permits arbitrary type declarations; use safe canonical affinities.
        if affinity not in {"TEXT", "INTEGER", "REAL", "NUMERIC", "BLOB"}:
            affinity = "BLOB"
        columns.append(f"{quote(col)} {affinity}")
        if is_log and col in _RESERVED:
            values.append({"source_path": "source_path", "line_number": "json_extract(locator,'$.line')",
                           "end_line_number": "coalesce(json_extract(locator,'$.end_line'),json_extract(locator,'$.line'))",
                           "event_utc": ("CASE WHEN instr(timestamp_utc,'.')=0 "
                                         "THEN replace(timestamp_utc,'Z','.000000Z') ELSE timestamp_utc END"),
                           "raw_text": "text"}[col])
        else:
            values.append("json_extract(metadata, ?)")
            params.append( ("$.fields." if is_log else "$.row.") + json.dumps(col, ensure_ascii=False))
    target = "temp." + quote(name)
    conn.execute(f"CREATE TEMP TABLE {quote(name)} ({', '.join(columns)}, __nx_refs INTEGER NOT NULL)")
    predicate = "source_type=? AND source_path=?"
    params.extend([table["source_type"], table["source_path"]])
    if not is_log:
        predicate += " AND json_extract(locator,'$.table')=?"
        params.append(name)
    conn.execute(f"INSERT INTO {target} SELECT {', '.join(values)}, id FROM main.evidence WHERE {predicate}",
                 params)
