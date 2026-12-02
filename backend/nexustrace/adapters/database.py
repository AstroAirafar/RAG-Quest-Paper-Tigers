"""Catalog and stream an immutable source SQLite database, addressed by primary key."""

import base64
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator

from ..model import Issue, Record


# Each field is an event on this row. A project target is a deadline and remains
# in the row metadata. Never substitute a notification or revocation for a grant.
_EVENT_FIELDS = {
    "agencies": "created_at",
    "channel_status": "updated_at",
    "dmca_strikes": "issued_at",
    "fraud_overrides": "created_at",
    "incidents": "detected_at",
    "payouts": "paid_at",
    "role_permissions": "granted_at",
    "transactions": "created_at",
}
_DIRECTORY_FIELDS = {"handle", "name", "email", "contact_email", "workstation_ip"}
_SQL_TYPES = {type(None): "null", int: "integer", float: "real", str: "text", bytes: "blob"}


def _quoted(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


@contextmanager
def _open(path: Path) -> Iterator[sqlite3.Connection]:
    path = path.resolve(strict=True)
    for suffix in ("-wal", "-journal"):
        if Path(str(path) + suffix).exists():
            raise ValueError(f"Expected a closed SQLite snapshot, found {path.name}{suffix}")
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            yield db
    except sqlite3.DatabaseError as exc:
        raise ValueError(f"Cannot read SQLite source {path.name}: {exc}") from exc


def _catalog(db):
    tables = db.execute("""
        SELECT t.name, t.type, t.wr, t.strict, s.sql
        FROM pragma_table_list t JOIN main.sqlite_schema s ON s.name = t.name AND s.type='table'
        WHERE t.schema = 'main' AND t.type != 'view'
          AND substr(lower(t.name), 1, 7) != 'sqlite_'
        ORDER BY t.name
    """).fetchall()
    for table in tables:
        if table["type"] != "table":
            raise ValueError(f"Unsupported SQLite {table['type']} table: {table['name']}")
    return tables


def _columns(db, table):
    return [dict(row) for row in db.execute(
        "SELECT * FROM pragma_table_xinfo(?) ORDER BY cid", (table,)
    )]


def _primary_key(columns):
    return [c["name"] for c in sorted(columns, key=lambda c: c["pk"]) if c["pk"]]


def _foreign_keys(db, table):
    return [dict(row) for row in db.execute(
        "SELECT * FROM pragma_foreign_key_list(?) ORDER BY id, seq", (table,)
    )]


def _indexes(db, table):
    indexes = []
    for row in db.execute("""
        SELECT i.name, i."unique", i.origin, i.partial, s.sql
        FROM pragma_index_list(?) i LEFT JOIN main.sqlite_schema s ON s.name = i.name AND s.type='index'
        ORDER BY i.name
    """, (table,)):
        index = dict(row)
        # Keep auxiliary columns (key=0), sort direction, collation and the cid
        # of expression-index terms. Their expressions are in the CREATE SQL.
        index["columns"] = [dict(column) for column in db.execute(
            "SELECT * FROM pragma_index_xinfo(?) ORDER BY seqno", (index["name"],)
        )]
        indexes.append(index)
    return indexes


def dictionary(path: Path) -> dict:
    """Read the real schema, count every row and profile each column's storage classes."""
    with _open(path) as db:
        checks = [row[0] for row in db.execute("PRAGMA integrity_check")]
        if checks != ["ok"]:
            raise ValueError(f"SQLite integrity check failed: {checks}")
        tables = []
        for table in _catalog(db):
            name = table["name"]
            columns = _columns(db, name)
            types = [{} for _ in columns]
            count = 0
            for row in db.execute(f"SELECT * FROM {_quoted(name)}"):
                count += 1
                for value, counts in zip(row, types, strict=True):
                    key = _SQL_TYPES[type(value)]
                    counts[key] = counts.get(key, 0) + 1
            for column, counts in zip(columns, types, strict=True):
                column["storage_classes"] = counts
            tables.append({
                "name": name,
                "sql": table["sql"],
                "without_rowid": bool(table["wr"]),
                "strict": bool(table["strict"]),
                "columns": columns,
                "primary_key": _primary_key(columns),
                "foreign_keys": _foreign_keys(db, name),
                "indexes": _indexes(db, name),
                "row_count": count,
            })
        views = [dict(row) for row in db.execute(
            "SELECT name, sql FROM main.sqlite_schema WHERE type='view' ORDER BY name"
        )]
        return {
            "tables": tables,
            "views": views,
            "row_count": sum(t["row_count"] for t in tables),
            "integrity_check": checks,
            "foreign_key_violations": [dict(row) for row in db.execute("PRAGMA foreign_key_check")],
        }


def _json_value(value):
    if isinstance(value, bytes):
        return {"$sqlite_blob_base64": base64.b64encode(value).decode("ascii")}
    return value


def parse(root: Path, relative: str) -> Iterator[Record | Issue]:
    """Stream one unit per ordinary table row, retaining all fields and SQLite NULLs."""
    with _open(root / relative) as db:
        for table in _catalog(db):
            name = table["name"]
            columns = _columns(db, name)
            keys = _primary_key(columns)
            id_fields = set(keys) | {fk["from"] for fk in _foreign_keys(db, name)}
            id_fields.update(c["name"] for c in columns if c["name"].endswith("_id"))
            id_fields.update(_DIRECTORY_FIELDS)
            order = ", ".join(_quoted(k) for k in keys)
            query = f"SELECT * FROM {_quoted(name)}"
            if order:
                query += f" ORDER BY {order}"
            for ordinal, raw in enumerate(db.execute(query), start=1):
                row = {field: _json_value(raw[field]) for field in raw.keys()}
                primary = {key: row[key] for key in keys}
                if not keys or any(v is None for v in primary.values()):
                    yield Issue({"table": name, "scan_ordinal": ordinal},
                                "Row has no complete declared primary key")
                    continue
                key_value = next(iter(primary.values()))
                if len(keys) == 1 and isinstance(key_value, (str, int, float)):
                    source_id = str(key_value)
                else:
                    source_id = json.dumps(primary, ensure_ascii=False, separators=(",", ":"))
                metadata = {"row": row}
                event = _EVENT_FIELDS.get(name)
                if event in row:
                    metadata["timestamp_field"] = event
                money = {field: "INR" for field in row if field.endswith("_inr")}
                if money:
                    metadata["amount_units"] = money
                entities = tuple(sorted({
                    str(value) for field, value in row.items()
                    if field in id_fields and isinstance(value, (str, int)) and value != ""
                }))
                yield Record(
                    source_type="sql",
                    source_id=source_id,
                    locator={"table": name, "primary_key": primary},
                    text=name + " " + json.dumps(row, ensure_ascii=False),
                    citation=f"[SQL: {name}:{source_id}]",
                    metadata=metadata,
                    timestamp_raw=row.get(event),
                    entities=entities,
                )
