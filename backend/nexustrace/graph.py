"""Local, evidence-backed entity directory and relationship index."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from collections import defaultdict
from contextlib import closing, contextmanager
from pathlib import Path

from . import store
from .sources import protect_raw

DEFAULT_GRAPH = Path("data/graph/entities.sqlite3")
_DEFAULT_DATA = Path("data/raw/mwi_dataset")
_APP = 0x4E584752
_VERSION = 2
_SCHEMA = (
    "CREATE TABLE binding(signature TEXT PRIMARY KEY,revision TEXT NOT NULL)",
    "CREATE TABLE proof(item INTEGER PRIMARY KEY,eid TEXT UNIQUE NOT NULL)",
    "CREATE TABLE entity(id TEXT PRIMARY KEY,kind TEXT NOT NULL,label TEXT NOT NULL) WITHOUT ROWID",
    """CREATE TABLE alias(norm TEXT,id TEXT REFERENCES entity,spelling TEXT NOT NULL,
       item INTEGER NOT NULL REFERENCES proof,PRIMARY KEY(norm,id)) WITHOUT ROWID""",
    """CREATE TABLE occurrence(id TEXT REFERENCES entity,item INTEGER REFERENCES proof,
       role TEXT,priority INTEGER NOT NULL,basis INTEGER REFERENCES proof,
       PRIMARY KEY(id,item,role)) WITHOUT ROWID""",
    "CREATE INDEX occurrence_by_item ON occurrence(item,id)",
    """CREATE TABLE edge(subject TEXT REFERENCES entity,predicate TEXT,object TEXT REFERENCES entity,
       item INTEGER REFERENCES proof,raw_object TEXT,basis INTEGER REFERENCES proof,
       PRIMARY KEY(subject,predicate,object,item)) WITHOUT ROWID""",
    "CREATE INDEX edge_by_object ON edge(object,subject)",
)

# The target of each relationship is the value actually recorded in this column.
_TABLES = {
    "employees": ("employee", "name", {"manager_id": "reports_to", "workstation_ip": "directory_workstation_ip"}),
    "agencies": ("agency", "name", {}),
    "creators": ("creator", "handle", {"agency_id": "represented_by"}),
    "channel_status": ("creator", "", {"updated_by": "channel_status_updated_by"}),
    "dmca_strikes": ("strike", "", {"creator_id": "issued_against"}),
    "projects": ("project", "name", {"lead_emp_id": "led_by"}),
    "transactions": ("transaction", "", {"viewer_id": "viewer", "creator_id": "creator"}),
    "payouts": ("payout", "", {"creator_id": "payee", "approved_by": "approved_by"}),
    "fraud_overrides": ("override", "", {"creator_id": "creator", "analyst_id": "analyst"}),
    "role_permissions": ("permission_record", "", {"emp_id": "grantee", "permission_scope": "recorded_scope"}),
    "incidents": ("incident", "title", {"owner_id": "owned_by"}),
}
_DOC_TYPES = {"attachment", "document", "dataset_readme"}


def _norm(text):
    return " ".join(text.casefold().split())


def _signature(manifest_text):
    return hashlib.sha256(manifest_text.encode("utf-8")).hexdigest()


class _Builder:
    def __init__(self, db):
        self.db = db
        self.ids = {}
        self.names = defaultdict(dict)
        self.scan_names = set()

    def alias(self, value, key, item, *, scan=False):
        if not isinstance(value, str) or not value.strip():
            return
        norm = _norm(value)
        if key not in self.names[norm]:
            self.names[norm][key] = item
            self.db.execute("INSERT INTO alias VALUES(?,?,?,?)", (norm, key, value, item))
        if scan and len(norm) >= 3:
            self.scan_names.add(norm)

    def define(self, key, kind, label, item):
        if key not in self.ids:
            self.db.execute("INSERT INTO entity VALUES(?,?,?)", (key, kind, label or key))
            self.ids[key] = kind
            self.alias(key, key, item)

    def match(self, value, item, kind="identifier"):
        if value in self.ids:
            return value, None
        candidates = self.names.get(_norm(value), {})
        if len(candidates) == 1:
            return next(iter(candidates.items()))
        if candidates:
            return None, None
        self.define(value, kind, value, item)
        return value, None

    def occurrence(self, key, item, role, priority, basis=None):
        if key:
            self.db.execute("INSERT OR IGNORE INTO occurrence VALUES(?,?,?,?,?)",
                            (key, item, role, priority, basis))

    def relation(self, subject, predicate, raw, item, kind="identifier"):
        if not isinstance(raw, str) or not raw.strip():
            return
        target, basis = self.match(raw, item, kind)
        if target:
            self.db.execute("INSERT OR IGNORE INTO edge VALUES(?,?,?,?,?,?)",
                            (subject, predicate, target, item, raw, basis))
            self.occurrence(target, item, predicate, 1, basis)

    def catalog(self, row):
        item, native, source = row["id"], row["source_id"], row["source_type"]
        metadata = json.loads(row["metadata"])
        fields = metadata.get("raw", {})
        key = native
        if source == "sql":
            table = json.loads(row["locator"])["table"]
            kind, label, _ = _TABLES.get(table, (table, "", {}))
            fields = metadata["row"]
            label = fields.get(label)
            self.define(key, kind, label, item)
            self.alias(label, key, item, scan=True)
            self.alias(fields.get("email"), key, item)
            # An agency's contact mailbox is a communication endpoint. A
            # message from that address cannot identify an individual sender.
            if address := fields.get("contact_email"):
                self.define(address, "mailbox", address, item)
                self.relation(key, "directory_contact_mailbox", address, item)
        elif source == "slack_user":
            employee = fields.get("emp_id")
            if self.ids.get(employee) == "employee":
                key = employee
                self.alias(native, key, item)
            else:
                self.define(key, source, fields.get("name"), item)
            for name in ("display_name", "name", "email"):
                self.alias(fields.get(name), key, item, scan=name != "email")
        elif source in _DOC_TYPES:
            key = row["source_path"]
            self.define(key, source, Path(key).name, item)
            self.alias(Path(key).name, key, item)
            self.alias(metadata.get("document_fields", {}).get("Document ID"), key, item)
        else:
            self.define(key, source, fields.get("channel_name") if source == "slack_channel" else None, item)
            if source == "slack_channel":
                for name in ("name", "channel_name"):
                    self.alias(fields.get(name), key, item, scan=name == "channel_name")
        self.occurrence(key, item, "source_record", 0)

    def structured(self, row, metadata):
        source, key, item = row["source_type"], row["source_id"], row["id"]
        fields = metadata.get("raw", {})
        if source == "sql":
            table = json.loads(row["locator"])["table"]
            for field, predicate in _TABLES.get(table, ("", "", {}))[2].items():
                if predicate == "payee" and metadata["row"].get("status") != "PAID":
                    predicate = "designated_recipient"
                self.relation(key, predicate, metadata["row"].get(field), item)
        elif source == "email":
            self.relation(key, "in_thread", fields.get("thread_id"), item, "email_thread")
            self.relation(key, "sender", fields.get("sender"), item, "mailbox")
            for field, predicate in (("recipients", "recipient"), ("cc", "cc")):
                for value in fields.get(field, []):
                    self.relation(key, predicate, value, item, "mailbox")
            for ref in metadata.get("attachment_refs", []):
                if ref.get("exists") and self.ids.get(ref.get("source_path")) == "attachment":
                    self.relation(key, "has_attachment", ref["source_path"], item)
        elif source == "slack":
            self.relation(key, "posted_in", fields.get("channel_id"), item)
            self.relation(key, "author_user", fields.get("user_id"), item)
            self.relation(key, "reported_employee", fields.get("emp_id"), item)
            parent = metadata.get("context", {}).get("parent_message_id")
            if parent:
                self.relation(key, "reply_to", parent, item)
        elif source == "slack_channel":
            for user in fields.get("member_user_ids", []):
                self.relation(key, "lists_member", user, item)
        elif source == "log":
            fields = metadata["fields"]
            self.occurrence(row["source_path"], item, "source_record", 0)
            resource = fields.get("resource", "")
            if resource.startswith("s3://"):
                bucket, _, object_key = resource[5:].partition("/")
                if bucket:
                    self.occurrence(bucket, item, "resource_bucket", 1)
                    if object_key:
                        self.occurrence(resource, item, "recorded_resource", 1)
                        self.relation(resource, "uri_bucket", bucket, item)
            # Each field describes this event. Never attribute an IP to a person
            # merely because it occurs in the same event or employee directory.
            for field in ("actor_ip", "ip", "viewer_ip", "creator_id", "emp_id", "viewer_id",
                          "txn_id", "gateway_ref", "strike_id", "override_id", "actor",
                          "target", "node", "host", "channel_id", "incident", "key_id"):
                value = fields.get(field)
                if value:
                    target, basis = self.match(value, item)
                    self.occurrence(target, item, "log." + field, 1, basis)

    def build(self, src):
        self.db.executemany("INSERT INTO proof VALUES(?,?)",
                            src.execute("SELECT id,evidence_id FROM evidence ORDER BY id"))
        # Establish namespace and alias ambiguities before resolving source references.
        for row in src.execute("""SELECT * FROM evidence WHERE source_type!='log'
                ORDER BY CASE WHEN source_type='sql' AND json_extract(locator,'$.table')='creators' THEN 0
                              WHEN source_type='sql' THEN 1 ELSE 2 END,id"""):
            self.catalog(row)
        for path, item in src.execute("""SELECT source_path,min(id) FROM evidence
                                         WHERE source_type='log' GROUP BY source_path"""):
            self.define(path, "log_file", Path(path).name, item)
            self.alias(Path(path).name, path, item)
        # Register all URI aliases before matching mentions. The same object
        # basename in two buckets must stay ambiguous throughout the snapshot.
        for item, uri in src.execute("""SELECT id,json_extract(metadata,'$.fields.resource') AS uri
                                        FROM evidence WHERE source_type='log' AND uri LIKE 's3://%'
                                        ORDER BY id"""):
            bucket, _, object_key = uri[5:].partition("/")
            if bucket:
                self.define(bucket, "bucket", bucket, item)
                if object_key:
                    self.define(uri, "s3_object", uri, item)
                    self.alias(object_key, uri, item)
                    self.alias(object_key.rsplit("/", 1)[-1], uri, item)
                else:
                    self.alias(uri, bucket, item)
        pattern = None
        if self.scan_names:
            patterns = (re.escape(value).replace(r"\ ", r"\s+") for value in
                        sorted(self.scan_names, key=lambda s: (-len(s), s)))
            pattern = re.compile(r"(?<!\w)(?:" + "|".join(patterns) + r")(?!\w)", re.I)
        for row in src.execute("SELECT * FROM evidence ORDER BY id"):
            item, source = row["id"], row["source_type"]
            metadata = json.loads(row["metadata"])
            self.structured(row, metadata)
            for value in json.loads(row["entities"]):
                if value == row["source_id"]:
                    continue
                key, basis = self.match(value, item)
                self.occurrence(key, item, "indexed_reference", 2, basis)
            if source in _DOC_TYPES or source in {"slack", "email", "log"}:
                text = metadata["fields"].get("message", "") if source == "log" else row["text"]
                for match in pattern.finditer(text) if pattern and text else ():
                    candidates = self.names[_norm(match[0])]
                    if len(candidates) == 1:
                        key, basis = next(iter(candidates.items()))
                        self.occurrence(key, item, "name_in_text", 2, basis)


def _identity(conn):
    return (conn.execute("PRAGMA application_id").fetchone()[0],
            conn.execute("PRAGMA user_version").fetchone()[0])


def build_graph(store_path: Path, graph_path: Path = DEFAULT_GRAPH, dataset: Path = _DEFAULT_DATA):
    graph_path, store_path = Path(graph_path).resolve(), Path(store_path).resolve()
    protect_raw(Path(dataset), graph_path)
    protect_raw(Path("data/raw"), graph_path)
    if graph_path in {Path(str(store_path) + suffix) for suffix in ("", "-wal", "-shm", "-journal")}:
        raise ValueError("Graph output collides with the evidence store")
    with store.open_store(store_path) as src:
        manifest = store.manifest_for(src)
        signature = _signature(src.execute("SELECT manifest FROM snapshot").fetchone()[0])
        graph_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(graph_path, timeout=30, isolation_level=None)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            try:
                identity = _identity(db)
                if identity in {(_APP, 1), (_APP, _VERSION)}:
                    for table in ("occurrence", "edge", "alias", "entity", "proof", "binding"):
                        db.execute(f"DELETE FROM {table}")
                    db.execute(f"PRAGMA user_version={_VERSION}")
                elif identity == (0, 0) and not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                    for statement in _SCHEMA:
                        db.execute(statement)
                    db.execute(f"PRAGMA application_id={_APP}")
                    db.execute(f"PRAGMA user_version={_VERSION}")
                else:
                    raise ValueError("Graph path contains an unrelated or incompatible database")
                _Builder(db).build(src)
                counts = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                          for t in ("proof", "entity", "alias", "occurrence", "edge")}
                linked_records = db.execute("SELECT count(DISTINCT item) FROM occurrence").fetchone()[0]
                if counts["proof"] != manifest["totals"]["indexed"] or linked_records != counts["proof"]:
                    raise ValueError("Graph evidence count does not reconcile to the Phase 1 manifest")
                if db.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("Graph references a missing evidence or entity record")
                db.execute("INSERT INTO binding VALUES(?,?)", (signature, manifest["dataset_revision"]))
                db.commit()
            except BaseException:
                db.rollback()
                raise
    return {"dataset_revision": manifest["dataset_revision"], "manifest_sha256": signature, **counts}


@contextmanager
def open_graph(store_path: Path, graph_path: Path = DEFAULT_GRAPH):
    graph_path = Path(graph_path).resolve()
    if not graph_path.is_file():
        raise ValueError(f"No graph at {graph_path}. Run graph-build first.")
    with closing(sqlite3.connect(graph_path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("ATTACH DATABASE ? AS src", (Path(store_path).resolve().as_uri() + "?mode=ro",))
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if _identity(db) != (_APP, _VERSION):
            raise ValueError("Expected a NexusTrace entity graph")
        if db.execute("PRAGMA src.application_id").fetchone()[0] != store.APP_ID:
            raise ValueError("Expected a NexusTrace evidence store")
        manifest = db.execute("SELECT manifest FROM src.snapshot WHERE id=1").fetchone()
        binding = db.execute("SELECT signature FROM binding").fetchone()
        if not manifest or not binding or _signature(manifest[0]) != binding[0]:
            raise ValueError("Graph belongs to a different evidence snapshot. Run graph-build.")
        yield db


def resolve(conn, query: str, limit=20, offset=0):
    store.paginate(limit, offset)
    if not query.strip():
        raise ValueError("Entity name or identifier is required")
    return [dict(row) for row in conn.execute("""
        SELECT e.id entity_id,e.kind,e.label,a.spelling matched_alias,p.eid alias_evidence_id,
               s.citation alias_citation FROM alias a JOIN entity e USING(id)
        JOIN proof p ON p.item=a.item JOIN src.evidence s ON s.evidence_id=p.eid
        WHERE a.norm=? ORDER BY e.id LIMIT ? OFFSET ?""", (_norm(query), limit, offset))]


def expand(conn, query: str, limit=20, offset=0):
    store.paginate(limit, offset)
    candidates = resolve(conn, query, 1000)
    output = {"candidates": candidates, "evidence": [], "relationships": []}
    if len(candidates) == 1:
        keys = [candidates[0]["entity_id"]]
    else:
        seed = conn.execute("SELECT item FROM proof WHERE eid=?", (query,)).fetchone()
        if candidates or not seed:
            return output
        # Broad source files provide a fallback when a narrative log event has
        # no participant. Bound the number of distinct participants used as seeds.
        rows = conn.execute("""
            SELECT o.id,e.kind FROM occurrence o JOIN entity e USING(id) WHERE o.item=?
            GROUP BY o.id ORDER BY MIN(CASE WHEN e.kind='log_file' THEN 4 ELSE o.priority END),o.id
            LIMIT 16""", (seed[0],))
        participants = list(rows)
        keys = [r[0] for r in participants if r[1] != "log_file"] or [r[0] for r in participants]
        output.update(seed_evidence_id=query, seed_entities=keys)
    seeds = json.dumps(keys)
    evidence_sql = """
        WITH seeds(id) AS (SELECT value FROM json_each(?)), neighbors AS (
           SELECT object other,predicate,MIN(item) bridge FROM edge JOIN seeds ON id=subject
           GROUP BY object,predicate UNION ALL
           SELECT subject other,predicate,MIN(item) FROM edge JOIN seeds ON id=object
           GROUP BY subject,predicate
        ), links AS (
           SELECT o.item,o.role,o.priority,o.basis,seeds.id via,NULL bridge
           FROM occurrence o JOIN seeds ON seeds.id=o.id
           UNION ALL
           SELECT near.item,near.role,3,near.basis,nb.other,nb.bridge FROM neighbors nb JOIN occurrence near
             ON near.id=nb.other AND (near.priority=0 OR (nb.predicate='in_thread' AND near.role='in_thread'))
        ), selected AS (
           SELECT *,ROW_NUMBER() OVER(PARTITION BY item ORDER BY priority,role,via,bridge) choice FROM links
        ), ranked AS (
           SELECT s.evidence_id,s.source_type,s.source_id,s.source_path,s.citation,s.timestamp_utc,
             substr(s.text,1,280) excerpt,selected.role,selected.via,selected.priority,
             b.eid alias_evidence_id,x.eid relationship_evidence_id,
             ROW_NUMBER() OVER(PARTITION BY s.source_type ORDER BY priority,s.source_path,s.id) position
           FROM selected JOIN proof p USING(item) JOIN src.evidence s ON s.evidence_id=p.eid
           LEFT JOIN proof b ON b.item=selected.basis LEFT JOIN proof x ON x.item=selected.bridge
           WHERE choice=1)
        SELECT * FROM ranked ORDER BY position,priority,source_type,source_path,source_id LIMIT ? OFFSET ?
    """
    output["evidence"] = [dict(r) for r in conn.execute(evidence_sql, (seeds, limit, offset))]
    output["relationships"] = [dict(r) for r in conn.execute("""
        WITH seeds(id) AS (SELECT value FROM json_each(?))
        SELECT subject,predicate,object,raw_object,p.eid evidence_id,s.citation,b.eid alias_evidence_id
        FROM edge e JOIN proof p ON p.item=e.item JOIN src.evidence s ON s.evidence_id=p.eid
        LEFT JOIN proof b ON b.item=e.basis WHERE subject IN seeds OR object IN seeds
        ORDER BY (subject IN seeds) DESC,predicate,subject,object,e.item LIMIT ? OFFSET ?
        """, (seeds, limit, offset))]
    return output


def neighborhood(conn, value, *, by_id=False, predicate=None, limit=28):
    """Project one small, revision-bound neighborhood from the existing edge table."""
    revision = conn.execute("SELECT revision FROM binding").fetchone()[0]
    if by_id:
        node = conn.execute("SELECT id AS entity_id,kind,label FROM entity WHERE id=?", (value,)).fetchone()
        candidates = [dict(node)] if node else []
    else:
        candidates = resolve(conn, value, limit=20)
    result = {"dataset_revision": revision, "candidates": candidates, "nodes": [], "edges": [],
              "predicates": [], "truncated": False}
    if len(candidates) != 1:
        return result
    seed = candidates[0]["entity_id"]
    result["seed"] = seed
    scope = "subject=? OR object=?"
    result["predicates"] = [row[0] for row in conn.execute(
        f"SELECT DISTINCT predicate FROM edge WHERE {scope} ORDER BY predicate", (seed, seed))]
    restriction = " AND e.predicate=?" if predicate is not None else ""
    params = (seed, seed, predicate, limit + 1) if predicate is not None else (seed, seed, limit + 1)
    edges = [dict(row) for row in conn.execute(f"""
        SELECT e.subject,e.predicate,e.object,e.raw_object,p.eid AS evidence_id,s.citation,s.source_type,
               b.eid AS alias_evidence_id,bs.citation AS alias_citation
        FROM edge e JOIN proof p ON p.item=e.item JOIN src.evidence s ON s.evidence_id=p.eid
        LEFT JOIN proof b ON b.item=e.basis LEFT JOIN src.evidence bs ON bs.evidence_id=b.eid
        WHERE ({scope}){restriction}
        ORDER BY e.predicate,e.subject,e.object,e.item LIMIT ?
    """, params)]
    result["edges"] = edges[:limit]
    result["truncated"] = len(edges) > limit
    keys = sorted({seed, *(row["subject"] for row in result["edges"]), *(row["object"] for row in result["edges"])})
    result["nodes"] = [dict(row) for row in conn.execute("""
        SELECT id,kind,label FROM entity WHERE id IN (SELECT value FROM json_each(?)) ORDER BY kind,id
    """, (json.dumps(keys),))]
    return result


def register(subparsers):
    for name, description in (("graph-build", "Build evidence-backed entity relationships"),
                              ("entity", "Resolve an exact identifier, name or alias"),
                              ("expand", "Expand an entity into cited related evidence")):
        parser = subparsers.add_parser(name, help=description)
        parser.set_defaults(phase2_handler=run)
        parser.add_argument("--store", type=Path, default=os.getenv("NEXUSTRACE_STORE", "data/indexes/evidence.sqlite3"))
        parser.add_argument("--graph", type=Path, default=os.getenv("NEXUSTRACE_GRAPH", str(DEFAULT_GRAPH)))
        if name == "graph-build":
            parser.add_argument("--dataset", type=Path, default=os.getenv("NEXUSTRACE_DATASET", str(_DEFAULT_DATA)))
        else:
            parser.add_argument("query")
            parser.add_argument("--limit", type=int, default=20)
            parser.add_argument("--offset", type=int, default=0)


def run(args):
    if args.command == "graph-build":
        return build_graph(args.store, args.graph, args.dataset)
    with open_graph(args.store, args.graph) as db:
        action = resolve if args.command == "entity" else expand
        return action(db, args.query, args.limit, args.offset)
