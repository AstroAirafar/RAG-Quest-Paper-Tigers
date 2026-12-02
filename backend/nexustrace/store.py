"""One transactional SQLite snapshot, an external-content FTS5 index and an exact index."""

from contextlib import contextmanager, closing
import json
from pathlib import Path
import sqlite3

from .model import Record, canonical, identifiers, utc


APP_ID = 0x4E585452
VERSION = 1
_SCHEMA = (
    """CREATE TABLE evidence(
        id INTEGER PRIMARY KEY, evidence_id TEXT NOT NULL UNIQUE, source_type TEXT NOT NULL,
        source_path TEXT NOT NULL, source_id TEXT NOT NULL, locator TEXT NOT NULL,
        citation TEXT NOT NULL, timestamp_raw TEXT, timestamp_utc TEXT, text TEXT NOT NULL,
        entities TEXT NOT NULL, metadata TEXT NOT NULL)""",
    """CREATE TABLE exact(
        identifier TEXT NOT NULL COLLATE BINARY, item INTEGER NOT NULL REFERENCES evidence(id),
        PRIMARY KEY(identifier, item)) WITHOUT ROWID""",
    "CREATE TABLE snapshot(id INTEGER PRIMARY KEY CHECK(id=1), manifest TEXT NOT NULL)",
    """CREATE VIRTUAL TABLE words USING fts5(
        text, source_id, source_path, content='evidence', content_rowid='id', tokenize='unicode61')""",
)


def _identity(conn: sqlite3.Connection) -> tuple[int, int]:
    return (conn.execute("PRAGMA application_id").fetchone()[0],
            conn.execute("PRAGMA user_version").fetchone()[0])


@contextmanager
def rebuild(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, isolation_level=None, timeout=30)) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        try:
            app, version = _identity(conn)
            if (app, version) == (APP_ID, VERSION):
                conn.execute("DELETE FROM exact")
                conn.execute("DELETE FROM evidence")
                conn.execute("DELETE FROM snapshot")
            elif app == version == 0 and not conn.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                for statement in _SCHEMA:
                    conn.execute(statement)
                conn.execute(f"PRAGMA application_id={APP_ID}")
                conn.execute(f"PRAGMA user_version={VERSION}")
            else:
                raise ValueError("Output is an unrelated or incompatible database. Choose another store.")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


def insert(conn: sqlite3.Connection, path: str, eid: str, record: Record) -> None:
    keys = identifiers(record)
    cur = conn.execute(
        """INSERT INTO evidence(evidence_id,source_type,source_path,source_id,locator,citation,
           timestamp_raw,timestamp_utc,text,entities,metadata) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (eid, record.source_type, path, record.source_id, canonical(record.locator), record.citation,
         record.timestamp_raw, utc(record.timestamp_raw), record.text, canonical(keys), canonical(record.metadata)),
    )
    conn.executemany("INSERT INTO exact(identifier,item) VALUES(?,?)", ((key, cur.lastrowid) for key in keys))


def finish(conn: sqlite3.Connection, manifest: dict) -> None:
    expected = manifest["totals"]["parsed"]
    count = conn.execute("SELECT count(*) FROM evidence").fetchone()[0]
    if count != expected:
        raise ValueError(f"Evidence row mismatch: stored {count}, parsed {expected}")
    conn.execute("INSERT INTO words(words) VALUES('rebuild')")
    conn.execute("INSERT INTO words(words, rank) VALUES('integrity-check', 1)")
    if conn.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Evidence store foreign-key check failed")
    if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
        raise ValueError("Evidence store consistency check failed")
    manifest["totals"]["indexed"] = count
    manifest["totals"]["identifier_links"] = conn.execute("SELECT count(*) FROM exact").fetchone()[0]
    conn.execute("INSERT INTO snapshot VALUES(1,?)", (canonical(manifest),))


@contextmanager
def open_store(path: Path):
    if not path.is_file():
        raise ValueError(f"No evidence store at {path}. Run ingest first.")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.execute("BEGIN")
        if _identity(conn) != (APP_ID, VERSION):
            raise ValueError("Expected a completed NexusTrace Phase 1 evidence store.")
        conn.row_factory = sqlite3.Row
        yield conn


def manifest_for(conn: sqlite3.Connection) -> dict:
    row = conn.execute("SELECT manifest FROM snapshot WHERE id=1").fetchone()
    if row is None:
        raise ValueError("Evidence store has no complete snapshot.")
    return json.loads(row[0])


def paginate(limit: int, offset: int):
    if not 1 <= limit <= 1000 or offset < 0:
        raise ValueError("Limit must be 1–1000 and offset must be nonnegative.")


_HIT = "e.evidence_id,e.source_type,e.source_path,e.source_id,e.citation,e.timestamp_utc"


def search(conn: sqlite3.Connection, query: str, limit: int, offset: int) -> list[dict]:
    paginate(limit, offset)
    # Each term is a quoted FTS phrase. User input never supplies FTS operators.
    terms = [term for term in query.split() if any(char.isalnum() for char in term)]
    if not terms:
        raise ValueError("Enter at least one searchable word or identifier.")
    expression = " AND ".join('"' + term.replace('"', '""') + '"' for term in terms)
    rows = conn.execute(f"""SELECT {_HIT}, snippet(words,0,'[',']',' … ',26) AS excerpt
        FROM words JOIN evidence e ON words.rowid=e.id WHERE words MATCH ?
        ORDER BY bm25(words,1.0,2.0,0.4),e.id LIMIT ? OFFSET ?""", (expression, limit, offset))
    return [dict(row) for row in rows]


def lookup(conn: sqlite3.Connection, key: str, limit: int, offset: int) -> list[dict]:
    paginate(limit, offset)
    rows = conn.execute(f"""SELECT {_HIT}, substr(e.text,1,220) AS excerpt
        FROM exact JOIN evidence e ON e.id=exact.item WHERE exact.identifier=?
        ORDER BY (e.source_id=?) DESC,e.id LIMIT ? OFFSET ?""", (key, key, limit, offset))
    return [dict(row) for row in rows]
