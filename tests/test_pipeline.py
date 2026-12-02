import contextlib
import io
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from backend.nexustrace import cli, pipeline, store
from backend.nexustrace.model import Record, identifiers, utc
from backend.nexustrace.sources import snapshot


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "raw"
        (self.root / "documents").mkdir(parents=True)
        self.file = self.root / "documents" / "rules.md"
        self.file.write_bytes(b"# Intake\nRefer to CASE-105.\n# Review\nEscalate to CASE-1050.\n")
        self.db = self.base / "store.sqlite3"

    def test_lookup_search_and_raw_preview(self):
        report = pipeline.ingest(self.root, self.db)
        self.assertEqual(report["totals"]["indexed"], 2)
        with store.open_store(self.db) as conn:
            self.assertEqual(len(store.lookup(conn, "CASE-105", 10, 0)), 1)
            self.assertFalse(store.lookup(conn, "CASE-10", 10, 0))
            self.assertFalse(store.lookup(conn, "case-105", 10, 0))
            hit, = store.search(conn, "Escalate CASE-1050", 1, 0)
            self.assertEqual(pipeline.inspect(self.root, conn, hit["evidence_id"])["text"],
                             "# Review\nEscalate to CASE-1050.\n")
            with self.assertRaisesRegex(ValueError, "Unknown evidence ID"):
                pipeline.inspect(self.root, conn, "not-an-id")
            self.assertFalse(store.search(conn, 'unseen" OR Escalate', 10, 0))
            with self.assertRaises(ValueError):
                store.search(conn, "*", 1, 0)
            with self.assertRaises(ValueError):
                store.lookup(conn, "CASE-105", 0, 0)

    def test_rebuild_is_idempotent_and_drops_removed_sources(self):
        extra = self.root / "documents" / "extra.txt"
        extra.write_text("CASE-105", encoding="utf-8")
        reports, hits = [], []
        for _ in range(2):
            reports.append(pipeline.ingest(self.root, self.db))
            with store.open_store(self.db) as conn:
                hits.append(store.lookup(conn, "CASE-105", 100, 0))
                self.assertEqual(store.lookup(conn, "CASE-105", 1, 1), hits[-1][1:])
        self.assertEqual(reports[0], reports[1])
        self.assertEqual(hits[0], hits[1])
        extra.unlink()
        pipeline.ingest(self.root, self.db)
        with store.open_store(self.db) as conn:
            self.assertEqual(len(store.lookup(conn, "CASE-105", 100, 0)), 1)

    def test_invalid_input_rolls_back_and_stale_preview_fails(self):
        good = pipeline.ingest(self.root, self.db)
        logs = self.root / "logs"
        logs.mkdir()
        (logs / "audit.log").write_text("broken timestamp\n", encoding="utf-8")
        (self.root / "unknown.bin").write_bytes(b"unexpected")
        with self.assertRaises(pipeline.Rejected) as caught:
            pipeline.ingest(self.root, self.db)
        totals = caught.exception.report["totals"]
        self.assertEqual((totals["failed_rows"], totals["unsupported_files"], totals["indexed"]), (1, 1, 0))
        with store.open_store(self.db) as conn:
            self.assertEqual(store.manifest_for(conn), good)
            hit, = store.lookup(conn, "CASE-105", 2, 0)
            with self.assertRaisesRegex(ValueError, "differs from this index"):
                pipeline.inspect(self.root, conn, hit["evidence_id"])

    def test_protect_sources_and_foreign_store(self):
        before = snapshot(self.root)
        with self.assertRaisesRegex(ValueError, "outside the raw dataset"):
            pipeline.ingest(self.root, self.file)
        with contextlib.closing(sqlite3.connect(self.db)) as conn:
            conn.execute("CREATE TABLE unrelated(x)")
        with self.assertRaisesRegex(ValueError, "unrelated"):
            pipeline.ingest(self.root, self.db)
        self.assertEqual(snapshot(self.root), before)
        with self.assertRaisesRegex(ValueError, "Missing dataset"):
            pipeline.ingest(self.root / "absent", self.db)

    def test_cli_outputs_and_failure_status(self):
        def run(*args):
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = cli.main([str(arg) for arg in args])
            return code, stdout.getvalue(), stderr.getvalue()

        reports = self.base / "reports"
        paths = ["--dataset", self.root, "--reports", reports]
        self.assertEqual(run("audit", *paths)[0], 0)
        self.assertTrue(json.loads((reports / "audit.json").read_text())["valid"])
        self.assertEqual(run("ingest", *paths, "--store", self.db)[0], 0)
        for command, query in [("search", "Intake"), ("lookup", "CASE-105")]:
            code, out, _ = run(command, query, "--store", self.db)
            self.assertEqual(code, 0)
            hit, = json.loads(out)
            code, preview, _ = run("inspect", hit["evidence_id"], "--store", self.db, "--dataset", self.root)
            self.assertEqual(code, 0)
            self.assertIn("CASE-105", json.loads(preview)["text"])
        self.assertEqual(run("lookup", "x", "--store", self.db.with_suffix(".absent"))[0], 1)
        self.assertEqual(run("audit", "--dataset", self.root, "--reports", self.root)[0], 1)

    def test_normalization_preserves_precision_and_identifier_boundaries(self):
        self.assertEqual(utc("2026-07-02T08:00:00.123+05:30"), "2026-07-02T02:30:00.123000Z")
        self.assertIsNone(utc("2026-07-01"))
        self.assertIsNone(utc(None))
        keys = identifiers(Record("document", "s", {"page": 1},
                                  "INC-2000-002 mwi-fixtures-test/objects/ledger.csv 10.0.0.5.", "[DOC: s]"))
        self.assertTrue({"INC-2000-002", "mwi-fixtures-test", "ledger.csv", "10.0.0.5"} <= set(keys))
        self.assertNotIn("INC-2000", keys)
