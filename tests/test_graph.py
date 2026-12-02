import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

from backend.nexustrace import graph, store
from backend.nexustrace.model import Record, evidence_id


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.raw = root / "raw"
        self.raw.mkdir()
        self.store = root / "evidence.sqlite3"
        self.sidecar = root / "graph.sqlite3"

    def snapshot(self, revision="fixture-a"):
        rows = []
        for eid, name, address in (("EMP-7", "Tali Rowe", "tali@x.test"),
                                   ("EMP-8", "Sam Bell", "sam1@x.test"),
                                   ("EMP-9", "Sam Bell", "sam2@x.test")):
            rows.append(("db", Record("sql", eid, {"table": "employees", "primary_key": {"emp_id": eid}},
                        f"{eid} {name}", f"[SQL: employees:{eid}]", metadata={
                            "row": {"emp_id": eid, "name": name, "email": address}})))
        rows += [
            ("slack/users.json", Record("slack_user", "U-12", {"user_id": "U-12"}, "Tali",
             "[SLACK_USER: U-12]", {"raw": {"emp_id": "EMP-7", "name": "Tali Rowe",
             "display_name": "tali.r", "email": "tali@x.test"}})),
            ("emails/emails.json", Record("email", "EM-1", {"email_id": "EM-1"}, "Review ledger",
             "[EMAIL: EM-1]", {"raw": {"thread_id": "TH-1", "sender": "tali@x.test"}})),
            ("emails/emails.json", Record("email", "EM-2", {"email_id": "EM-2"}, "Re: review",
             "[EMAIL: EM-2]", {"raw": {"thread_id": "TH-1", "sender": "outside@x.test"}})),
            ("db", Record("sql", "PAY-1", {"table": "payouts", "primary_key": {"payout_id": "PAY-1"}},
             "PAY-1 approved_by EMP-7", "[SQL: payouts:PAY-1]", {"row": {"approved_by": "EMP-7"}})),
            ("documents/a.md", Record("document", "a.md#L1", {"line_start": 1}, "Tali Rowe and Sam Bell",
             "[DOC: a.md#L1]")),
            ("slack/messages.json", Record("slack", "SL-1", {"message_id": "SL-1"}, "Ask Tali Rowe",
             "[SLACK: SL-1]", {"raw": {"user_id": "U-12", "emp_id": "EMP-7"}})),
            ("logs/auth.log", Record("log", "auth.log:1", {"line": 1}, "test log",
             "[LOG: auth.log:1]", {"fields": {"emp_id": "EMP-7"}})),
        ]
        for i, bucket in enumerate(("alpha", "beta"), 1):
            uri = f"s3://{bucket}/assets/ledger.csv"
            rows.append(("logs/acl.json", Record("log", f"acl.json:{i}", {"line": i}, uri,
                         f"[LOG: acl.json:{i}]", {"fields": {"resource": uri, "status": "DENIED"}},
                         entities=(bucket, uri, "ledger.csv"))))
        with store.rebuild(self.store) as db:
            for path, row in rows:
                store.insert(db, path, evidence_id(revision, path, row.locator), row)
            store.finish(db, {"dataset_revision": revision, "totals": {"parsed": len(rows)}})

    def test_resolution_support_ambiguity_and_evidence_expansion(self):
        self.snapshot()
        result = graph.build_graph(self.store, self.sidecar, self.raw)
        self.assertEqual(result, graph.build_graph(self.store, self.sidecar, self.raw))
        with graph.open_graph(self.store, self.sidecar) as db:
            by_user, = graph.resolve(db, "U-12")
            self.assertEqual((by_user["entity_id"], by_user["alias_citation"]),
                             ("EMP-7", "[SLACK_USER: U-12]"))
            self.assertEqual(graph.resolve(db, "  TALI   rowe  ")[0]["entity_id"], "EMP-7")
            ambiguous = graph.expand(db, "Sam Bell")
            self.assertEqual([r["entity_id"] for r in ambiguous["candidates"]], ["EMP-8", "EMP-9"])
            self.assertEqual(ambiguous["evidence"], [])
            self.assertNotIn("document", [r["source_type"] for r in graph.expand(db, "EMP-8")["evidence"]])
            hits = graph.expand(db, "Tali Rowe")
            self.assertEqual({h["source_type"] for h in hits["evidence"]},
                             {"sql", "document", "email", "slack_user", "slack", "log"})
            for h in hits["evidence"]:
                self.assertTrue(db.execute("SELECT 1 FROM src.evidence WHERE evidence_id=? AND citation=?",
                                           (h["evidence_id"], h["citation"])).fetchone())
            approved, = [edge for edge in hits["relationships"] if edge["predicate"] == "approved_by"]
            self.assertEqual(approved["citation"], "[SQL: payouts:PAY-1]")
            sender, = [edge for edge in hits["relationships"] if edge["predicate"] == "sender"]
            self.assertEqual(sender["raw_object"], "tali@x.test")
            self.assertIsNotNone(sender["alias_evidence_id"])
            thread = graph.expand(db, "EM-1")
            self.assertTrue(any(h["source_id"] == "EM-2" and h["relationship_evidence_id"]
                                for h in thread["evidence"]))
            seed = graph.expand(db, approved["evidence_id"])
            self.assertIn("EMP-7", seed["seed_entities"])
            self.assertEqual(graph.expand(db, "EMP-7", 2, 1)["evidence"], hits["evidence"][1:3])

    def test_resource_path_aliases_and_no_actor_inference(self):
        self.snapshot()
        graph.build_graph(self.store, self.sidecar, self.raw)
        with graph.open_graph(self.store, self.sidecar) as db:
            ambiguous = graph.expand(db, "ledger.csv")
            self.assertEqual(len(ambiguous["candidates"]), 2)
            self.assertFalse(ambiguous["evidence"])
            edge, = graph.expand(db, "alpha")["relationships"]
            self.assertEqual((edge["subject"], edge["predicate"], edge["citation"]),
                             ("s3://alpha/assets/ledger.csv", "uri_bucket", "[LOG: acl.json:1]"))
            self.assertFalse(graph.expand(db, "absent")["candidates"])

    def test_snapshot_binding_store_protection_and_rollback(self):
        self.snapshot()
        graph.build_graph(self.store, self.sidecar, self.raw)
        for target in (self.store, self.raw / "accidental.sqlite3"):
            with self.assertRaises(ValueError):
                graph.build_graph(self.store, target, self.raw)
        other = self.raw.parent / "other.sqlite3"
        with closing(sqlite3.connect(other)) as db:
            db.execute("CREATE TABLE keep(x)")
        with self.assertRaisesRegex(ValueError, "unrelated"):
            graph.build_graph(self.store, other, self.raw)
        self.snapshot("fixture-b")
        with self.assertRaisesRegex(ValueError, "different evidence snapshot"):
            with graph.open_graph(self.store, self.sidecar):
                pass
        graph.build_graph(self.store, self.sidecar, self.raw)
        with graph.open_graph(self.store, self.sidecar) as db:
            self.assertTrue(graph.resolve(db, "EMP-7"))
