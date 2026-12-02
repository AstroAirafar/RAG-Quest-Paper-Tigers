import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from backend.nexustrace.adapters.database import dictionary, parse
from backend.nexustrace.model import Issue, Record


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "snapshot #1.db"
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE creators (creator_id TEXT PRIMARY KEY, handle TEXT UNIQUE);
                CREATE TABLE payouts (
                    payout_id TEXT PRIMARY KEY,
                    creator_id TEXT REFERENCES creators(creator_id), net_inr REAL, paid_at TEXT
                );
                CREATE INDEX large_payout ON payouts(net_inr DESC) WHERE net_inr > 50;
                CREATE VIEW amounts AS SELECT net_inr FROM payouts;
                INSERT INTO creators VALUES ('C-1', 'sample');
                INSERT INTO payouts VALUES ('P-2','C-1',125.5,'2030-01-02T02:00:00+02:00');
                INSERT INTO payouts VALUES ('P-1','C-1',12.5,NULL);
            """)

    def test_dictionary_catalog_and_storage_classes(self):
        result = dictionary(self.path)
        self.assertEqual(result["row_count"], 3)
        self.assertEqual(result["views"][0]["name"], "amounts")
        self.assertEqual(result["integrity_check"], ["ok"])
        self.assertEqual(result["foreign_key_violations"], [])
        table = next(t for t in result["tables"] if t["name"] == "payouts")
        self.assertEqual(table["primary_key"], ["payout_id"])
        self.assertEqual(table["foreign_keys"][0]["table"], "creators")
        self.assertEqual(table["foreign_keys"][0]["to"], "creator_id")
        self.assertEqual(table["columns"][-1]["storage_classes"], {"text": 1, "null": 1})
        index = next(i for i in table["indexes"] if i["name"] == "large_payout")
        self.assertTrue(index["partial"])
        self.assertEqual(index["columns"][0]["name"], "net_inr")
        self.assertTrue(index["columns"][0]["desc"])
        self.assertIn("WHERE", index["sql"])

    def test_rows_round_trip_by_primary_key_and_preserve_source(self):
        digest = hashlib.sha256(self.path.read_bytes()).digest()
        first = list(parse(self.root, self.path.name))
        self.assertEqual(first, list(parse(self.root, self.path.name)))
        self.assertEqual([r.source_id for r in first], ["C-1", "P-1", "P-2"])
        paid = first[-1]
        self.assertEqual(paid.locator, {"table": "payouts", "primary_key": {"payout_id": "P-2"}})
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            raw = db.execute("SELECT * FROM payouts WHERE payout_id=?",
                             (paid.locator["primary_key"]["payout_id"],)).fetchone()
        self.assertEqual(paid.metadata["row"], dict(raw))
        self.assertEqual(paid.citation, "[SQL: payouts:P-2]")
        self.assertEqual(paid.timestamp_raw, "2030-01-02T02:00:00+02:00")
        self.assertIsNone(first[1].timestamp_raw)
        self.assertEqual(paid.metadata["amount_units"], {"net_inr": "INR"})
        self.assertIn("C-1", paid.entities)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).digest(), digest)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_composite_key_quoted_names_and_blob(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript('''
                CREATE TABLE "select ""items""" (
                    id INTEGER, sub TEXT, raw BLOB, PRIMARY KEY(sub,id)
                ) WITHOUT ROWID;
                INSERT INTO "select ""items""" VALUES (7,'a:b',X'00FF');
            ''')
        table = next(t for t in dictionary(self.path)["tables"] if t["without_rowid"])
        self.assertEqual(table["primary_key"], ["sub", "id"])
        self.assertEqual(table["indexes"][0]["origin"], "pk")
        record = next(r for r in parse(self.root, self.path.name) if r.locator["table"] == table["name"])
        self.assertEqual(record.locator["primary_key"], {"sub": "a:b", "id": 7})
        self.assertEqual(record.metadata["row"]["raw"], {"$sqlite_blob_base64": "AP8="})

    def test_missing_primary_keys_are_reported_per_row(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE draft (value TEXT);
                INSERT INTO draft VALUES ('first'), ('second');
                INSERT INTO creators VALUES (NULL, 'key absent');
            """)
        items = list(parse(self.root, self.path.name))
        problems = [item for item in items if isinstance(item, Issue)]
        self.assertEqual(len(problems), 3)
        self.assertEqual([i.locator["scan_ordinal"] for i in problems if i.locator["table"] == "draft"],
                         [1, 2])
        self.assertEqual(sum(isinstance(i, Record) for i in items), 3)

    def test_foreign_key_violations_preserved_in_audit(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("INSERT INTO payouts VALUES ('bad','missing',NULL,NULL)")
            db.commit()
        violations = dictionary(self.path)["foreign_key_violations"]
        self.assertEqual(len(violations), 1)
        self.assertEqual(violations[0]["parent"], "creators")

    def test_invalid_or_non_quiescent_snapshot(self):
        missing = self.root / "absent.db"
        with self.assertRaises(FileNotFoundError):
            dictionary(missing)
        self.assertFalse(missing.exists())
        corrupt = self.root / "corrupt.db"
        corrupt.write_bytes(b"invalid contents")
        with self.assertRaisesRegex(ValueError, "Cannot read SQLite"):
            list(parse(self.root, corrupt.name))
        Path(str(self.path) + "-wal").touch()
        with self.assertRaisesRegex(ValueError, "closed SQLite snapshot"):
            dictionary(self.path)
