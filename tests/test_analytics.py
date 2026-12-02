from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from backend.nexustrace import analytics, pipeline


class StructuredToolsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name) / "raw"
        (root / "database").mkdir(parents=True)
        (root / "logs").mkdir()
        with closing(sqlite3.connect(root / "database/fixture.db")) as conn:
            conn.executescript("""
                CREATE TABLE transactions(txn_id TEXT PRIMARY KEY, amount_inr REAL, status TEXT);
                INSERT INTO transactions VALUES ('T-1',0.10,'PAID'),('T-2',0.20,'PAID');
            """)
        (root / "logs/gateway.csv").write_text(
            "timestamp_utc,txn_id,amount_inr\n2026-07-01T00:00:00Z,T-1,0.10\n"
            "2026-07-01T00:01:00Z,T-1,0.10\n2026-07-01T00:02:00Z,T-2,0.20\n", encoding="utf-8")
        self.db = root.parent / "index.sqlite3"
        pipeline.ingest(root, self.db)

    def test_money_join_lineage_and_transaction_deduplication(self):
        sql = ("SELECT INR_SUM_BY(t.txn_id,t.amount_inr) AS rupees, COUNT(*) AS events FROM transactions t "
               "JOIN log_gateway g ON t.txn_id=g.txn_id WHERE t.status=?")
        result = analytics.query(self.db, sql, ["PAID"])
        self.assertEqual(result["rows"][0]["values"], {"rupees":"0.30","events":3})
        self.assertEqual(set(result["rows"][0]["evidence_ids"]), {s["evidence_id"] for s in result["sources"]})
        self.assertEqual({s["citation"] for s in result["sources"]}, {"[SQL: transactions:T-1]", "[SQL: transactions:T-2]",
                         "[LOG: gateway.csv:2]", "[LOG: gateway.csv:3]", "[LOG: gateway.csv:4]"})

    def test_cte_and_local_natural_language(self):
        result = analytics.query(self.db, "WITH a AS (SELECT txn_id FROM transactions WHERE status=?) "
                                          "SELECT COUNT(*) AS n FROM a", ["PAID"])
        self.assertEqual(result["rows"][0]["values"]["n"], 2)
        self.assertEqual(len(result["rows"][0]["evidence_ids"]), 2)
        result = analytics.text_to_sql(self.db, "What is the total amount INR for transactions where status is paid?")
        self.assertEqual(result["rows"][0]["values"]["total_inr"], "0.30")
        self.assertEqual(result["params"], ["paid"])
        with self.assertRaises(analytics.UnsupportedQuestion):
            analytics.text_to_sql(self.db, "How many transactions happened some time last week?")

    def test_defensive_controls_and_limits(self):
        for sql in ("DELETE FROM transactions", "PRAGMA user_version", "ATTACH DATABASE 'x' AS x",
                    "SELECT * FROM evidence", "SELECT load_extension('x') FROM transactions",
                    "SELECT txn_id FROM transactions; SELECT status FROM transactions",
                    "SELECT t.txn_id FROM transactions t CROSS JOIN transactions u"):
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                analytics.query(self.db, sql)
        with self.assertRaises(ValueError):
            analytics.query(self.db, "SELECT * FROM transactions", limit=501)
        result = analytics.query(self.db, "SELECT txn_id FROM transactions ORDER BY txn_id", limit=1)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["sources"]), 1)
        with self.assertRaises(ValueError):
            analytics.query(self.db, "SELECT txn_id FROM transactions", timeout=0.0)

    def test_empty_scope_null_and_conflicting_values(self):
        empty = analytics.query(self.db, "SELECT COUNT(*) AS n, INR_SUM(amount_inr) AS total FROM transactions WHERE status=?", ["VOID"])
        self.assertEqual(empty["rows"], [{"values":{"n":0,"total":None}, "evidence_ids":[]}])
        with self.assertRaises(ValueError):
            analytics.query(self.db, "SELECT INR_SUM_BY(status,amount_inr) AS total FROM transactions")

    def test_execution_budget_includes_schema_discovery(self):
        def delayed_catalog(_):
            time.sleep(0.02)
            return {"tables": {}}

        with patch("backend.nexustrace.analytics.engine.catalog", side_effect=delayed_catalog):
            with self.assertRaisesRegex(ValueError, "time budget"):
                analytics.query(self.db, "SELECT txn_id FROM transactions", timeout=0.001)
