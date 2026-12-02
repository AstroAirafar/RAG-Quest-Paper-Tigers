"""Release check for the pinned MWI checkout. Run with python -m scripts.verify_dataset."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

from docx import Document
from docx.table import Table
import pdfplumber

from backend.nexustrace import store
from backend.nexustrace.model import canonical, evidence_id
from backend.nexustrace.sources import PIN, snapshot


def require(condition, description):
    if not condition:
        raise ValueError(description)


def sql_rows(path, rows):
    by_table = defaultdict(list)
    for row in rows:
        by_table[json.loads(row["locator"])["table"]].append(row)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")]
        for table in tables:
            quoted = '"' + table.replace('"', '""') + '"'
            keys = [r["name"] for r in sorted(db.execute(f"PRAGMA table_info({quoted})"), key=lambda r: r["pk"])
                    if r["pk"]]
            original = {canonical({k: r[k] for k in keys}): dict(r) for r in db.execute(f"SELECT * FROM {quoted}")}
            for row in by_table.pop(table, []):
                pk = canonical(json.loads(row["locator"])["primary_key"])
                require(original.pop(pk) == json.loads(row["metadata"])["row"], f"SQL row changed: {table}")
            require(not original, f"Unindexed SQL rows in {table}")
        require(not by_table, "Evidence names an absent SQL table")


def messages(path, rows):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    require(len(data) == len(rows), f"Array count mismatch in {path.name}")
    seen = set()
    for row in rows:
        meta = json.loads(row["metadata"])
        index = meta["json_index"]
        require(index not in seen and data[index] == meta["raw"], f"JSON record mismatch in {path.name}")
        seen.add(index)
        require(all(data[index][k] == v for k, v in json.loads(row["locator"]).items()), "JSON ID mismatch")


def lines(path, rows, logs):
    with path.open(encoding="utf-8-sig", newline="") as file:
        original = file.readlines()
    # This pinned release uses one header per CSV and has no blank record separators.
    next_line = 2 if path.suffix == ".csv" else 1
    for row in rows:
        loc = json.loads(row["locator"])
        start = loc["line"] if logs else loc["line_start"]
        end = loc.get("end_line", start) if logs else loc["line_end"]
        require(start == next_line and start <= end, f"Gap or overlap in {path.name} at {start}")
        raw = "".join(original[start-1:end])
        if logs:
            raw = raw.removesuffix("\n").removesuffix("\r")
        require(raw == row["text"], f"Text mismatch in {path.name} at {start}")
        next_line = end + 1
    require(next_line == len(original) + 1, f"Unindexed lines in {path.name}")


def docx_blocks(blocks):
    values = []
    for block in blocks:
        if isinstance(block, Table):
            values.extend(" | ".join(cell.text for cell in row.cells) for row in block.rows)
        else:
            values.append(block.text)
    return "\n".join(values)


def word_document(path, rows):
    doc = Document(path)
    body = list(doc.iter_inner_content())
    parts = {}
    for section in doc.sections:
        for ref in ("header", "even_page_header", "first_page_header", "footer", "even_page_footer", "first_page_footer"):
            part = getattr(section, ref)
            if not part.is_linked_to_previous:
                value = docx_blocks(part.iter_inner_content())
                if value.strip():
                    parts[str(part.part.partname).lstrip("/")] = value
    covered = set()
    for row in rows:
        loc = json.loads(row["locator"])
        if loc["part"] == "word/document.xml":
            start, end = loc["block_start"] - 1, loc["block_end"]
            selected = set(range(start, end))
            require(0 <= start < end <= len(body) and not covered.intersection(selected), "Invalid DOCX body range")
            covered.update(selected)
            text = docx_blocks(body[start:end])
        else:
            text = parts.pop(loc["part"])
        require(text == row["text"], f"DOCX text mismatch in {path.name}")
    require(not parts and all(i in covered or not docx_blocks([block]).strip() for i, block in enumerate(body)),
            f"Unindexed DOCX text in {path.name}")


def verify(root, index):
    raw = snapshot(root)
    require(raw.revision == PIN and not raw.issues, "This verifier requires the clean official pinned Git checkout.")
    digest = hashlib.sha256()
    with store.open_store(index) as conn:
        manifest = store.manifest_for(conn)
        require(manifest["content_sha256"] == raw.content_sha256 and manifest["dataset_revision"] == PIN,
                "Store and source revision differ")
        counts = Counter()
        for file in raw.files:
            name = file["path"]
            path = root / name
            rows = list(conn.execute("SELECT * FROM evidence WHERE source_path=? ORDER BY id", (name,)))
            require(bool(rows), f"No evidence in {name}")
            if file["adapter"] == "database":
                sql_rows(path, rows)
            elif file["adapter"] == "comms":
                messages(path, rows)
            elif path.suffix == ".pdf":
                with pdfplumber.open(path) as pdf:
                    for page, row in zip(pdf.pages, rows, strict=True):
                        require(json.loads(row["locator"]) == {"page": page.page_number}
                                and page.extract_text() == row["text"], f"PDF page mismatch in {name}")
                        page.close()
            elif path.suffix == ".docx":
                word_document(path, rows)
            else:
                lines(path, rows, file["adapter"] == "logs")
            for row in rows:
                require(row["evidence_id"] == evidence_id(PIN, name, json.loads(row["locator"])), "Evidence ID mismatch")
                counts[row["source_type"]] += 1
                digest.update(canonical(dict(row)).encode())
                digest.update(b"\n")
        require(sum(counts.values()) == manifest["totals"]["indexed"] == conn.execute(
            "SELECT count(*) FROM evidence").fetchone()[0], "Store count differs from original-source checks")
        require(dict(counts) == manifest["evidence_by_type"], "Source-type reconciliation failed")
        print(json.dumps({"verified_files": len(raw.files), "verified_records": sum(counts.values()),
                          "dataset_revision": PIN, "logical_evidence_sha256": digest.hexdigest()}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("data/raw/mwi_dataset"))
    parser.add_argument("--store", type=Path, default=Path("data/indexes/evidence.sqlite3"))
    options = parser.parse_args()
    verify(options.dataset, options.store)
