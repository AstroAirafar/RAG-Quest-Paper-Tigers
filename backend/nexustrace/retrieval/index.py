"""Rebuildable dense sidecar. Original parent evidence IDs anchor every text span."""

from contextlib import closing
from dataclasses import asdict
import json
import os
from pathlib import Path
import sqlite3

from ..model import canonical
from ..store import open_store, manifest_for
from .models import ENCODER, DEFAULT_MODELS, infer, load


DEFAULT_INDEX = Path("data/indexes/semantic.sqlite3")
APP_ID = 0x4E585456
SCHEMA = 1
TOKENS, OVERLAP, DIM = 448, 64, 384
_TYPES = ("document", "attachment", "email", "slack", "dataset_readme", "slack_user", "slack_channel")


def binding(manifest):
    return {k: manifest[k] for k in ("dataset_revision", "content_sha256", "pipeline_version")}


def spans(text, tokenizer):
    offsets = tokenizer.encode(text, add_special_tokens=False).offsets
    if len(offsets) <= TOKENS:
        yield 0, len(text)
        return
    # Evidence already ends at an original page/section/message boundary. Overlapping
    # windows cover the tail rather than truncating a long original unit silently.
    for start in range(0, len(offsets), TOKENS - OVERLAP):
        end = min(len(offsets), start + TOKENS)
        yield (0 if start == 0 else offsets[start][0]), (len(text) if end == len(offsets) else offsets[end - 1][1])
        if end == len(offsets):
            break


def build_index(store_path: Path, *, index_path=DEFAULT_INDEX, model_dir=DEFAULT_MODELS):
    from tokenizers import Tokenizer

    output = Path(index_path).resolve()
    raw = Path(os.getenv("NEXUSTRACE_DATASET", "data/raw/mwi_dataset")).resolve()
    if output == Path(store_path).resolve() or output.is_relative_to(raw) or output.is_relative_to(Path("data/raw").resolve()):
        raise ValueError("Dense index needs its own file outside raw data")
    load(ENCODER, str(Path(model_dir).resolve()))  # Validate assets before opening the destination.
    tokenizer = Tokenizer.from_file(str(Path(model_dir) / ENCODER.name / "tokenizer.json"))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    output.parent.mkdir(parents=True, exist_ok=True)
    with open_store(Path(store_path)) as src, closing(sqlite3.connect(output, timeout=30)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("PRAGMA application_id").fetchone()[0] == APP_ID and db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA:
            db.execute("DELETE FROM chunks")
            db.execute("DELETE FROM meta")
        elif db.execute("PRAGMA application_id").fetchone()[0] == 0 and not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
            db.execute("CREATE TABLE chunks(eid TEXT NOT NULL,start INTEGER NOT NULL,end INTEGER NOT NULL,"
                       "vector BLOB NOT NULL CHECK(length(vector)=1536),PRIMARY KEY(eid,start)) WITHOUT ROWID")
            db.execute("CREATE TABLE meta(info TEXT NOT NULL)")
            db.execute(f"PRAGMA application_id={APP_ID}")
            db.execute(f"PRAGMA user_version={SCHEMA}")
        else:
            raise ValueError("Dense output is an unrelated or incompatible database")
        report = {**binding(manifest_for(src)), "schema": SCHEMA, "encoder": asdict(ENCODER),
                  "pooling": "l2_normalized_cls", "dimensions": DIM, "chunk_tokens": TOKENS,
                  "overlap_tokens": OVERLAP, "unit": "tokenizer wordpieces", "source_types": list(_TYPES),
                  "dense_scope": "narrative, directories and SQL except transactions; logs use lexical/exact",
                  "records": 0, "chunks": 0}

        def flush(batch):
            # Pad to the longest member of each length bucket to reduce CPU work.
            batch.sort(key=lambda item: len(item[3]))
            for pos in range(0, len(batch), 8):
                group = batch[pos:pos + 8]
                vectors = infer(ENCODER, [entry[3] for entry in group], model_dir)
                db.executemany("INSERT INTO chunks VALUES(?,?,?,?)",
                               ((eid, start, end, v.astype("<f4", copy=False).tobytes())
                                for (eid, start, end, _), v in zip(group, vectors, strict=True)))
            report["chunks"] += len(batch)
            batch.clear()

        batch = []
        marks = ",".join("?" for _ in _TYPES)
        sql = (f"SELECT evidence_id,source_path,source_type,text FROM evidence WHERE source_type IN ({marks}) "
               "OR (source_type='sql' AND json_extract(locator,'$.table')!='transactions') ORDER BY id")
        for row in src.execute(sql, _TYPES):
            report["records"] += 1
            prefix = Path(row["source_path"]).stem.replace("_", " ") if row["source_type"] in ("document", "attachment") else ""
            for start, end in spans(row["text"], tokenizer):
                passage = row["text"][start:end]
                batch.append((row["evidence_id"], start, end, f"{prefix}\n{passage}" if prefix else passage))
                if len(batch) == 64:
                    flush(batch)
        if batch:
            flush(batch)
        if db.execute("SELECT count(*) FROM chunks").fetchone()[0] != report["chunks"]:
            raise ValueError("Dense chunk count mismatch")
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Dense index failed integrity check")
        db.execute("INSERT INTO meta VALUES(?)", (canonical(report),))
        return report


def attach(conn, path, manifest):
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"Dense index missing at {path}. Run index-dense.")
    conn.execute("ATTACH DATABASE ? AS semantic", (path.resolve().as_uri() + "?mode=ro",))
    if (conn.execute("PRAGMA semantic.application_id").fetchone()[0] != APP_ID or
            conn.execute("PRAGMA semantic.user_version").fetchone()[0] != SCHEMA):
        raise ValueError("Incompatible dense index. Run index-dense.")
    row = conn.execute("SELECT info FROM semantic.meta").fetchone()
    if not row:
        raise ValueError("Incomplete dense index. Run index-dense.")
    info = json.loads(row[0])
    expected = {**binding(manifest), "encoder": asdict(ENCODER), "chunk_tokens": TOKENS,
                "overlap_tokens": OVERLAP, "dimensions": DIM}
    if any(info.get(k) != v for k, v in expected.items()):
        raise ValueError("Dense index revision, model or configuration mismatch. Run index-dense.")
    return info
