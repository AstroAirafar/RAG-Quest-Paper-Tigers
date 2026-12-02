import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from backend.nexustrace.providers import Provider, configured
from backend.nexustrace import store
from backend.nexustrace.model import Record, evidence_id
from backend.nexustrace.qa import _quotes, _synthesize, _uncovered_named_terms, ask, make_planner
from backend.nexustrace.answers import _kyc_observation, compose
from backend.nexustrace.retrieval.coverage import compound


class ProviderTests(unittest.TestCase):
    def test_provider_selection_and_key_redaction(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(configured())
            with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY"):
                configured("openai", "test-model")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-secret"}):
            self.assertNotIn("test-secret", repr(configured("gemini", "test-model")))
            with self.assertRaisesRegex(ValueError, "model ID"):
                configured("gemini", "../another/path")

    def test_three_http_transports_match_provider_shapes(self):
        for name, envelope in (
            ("openai", {"choices": [{"message": {"content": "response"}}]}),
            ("anthropic", {"content": [{"type": "text", "text": "response"}]}),
            ("gemini", {"candidates": [{"content": {"parts": [{"text": "response"}]}}]}),
        ):
            with self.subTest(provider=name), patch("backend.nexustrace.providers.build_opener") as op:
                op.return_value.open.return_value = io.BytesIO(json.dumps(envelope).encode())
                provider = Provider(name, "test-model", "unit-test-key")
                self.assertEqual(provider.complete("constraint", "question"), "response")
                request = op.return_value.open.call_args.args[0]
                self.assertNotIn("unit-test-key", request.full_url)
                self.assertIn(b"question", request.data)
                self.assertIn(b"constraint", request.data)

    def test_api_failure_contains_no_response_body_or_key(self):
        with patch("backend.nexustrace.providers.build_opener") as op:
            op.return_value.open.side_effect = HTTPError("https://example.invalid", 401, "secret", {}, None)
            with self.assertRaisesRegex(ValueError, "HTTP 401") as ctx:
                Provider("openai", "test", "secret").complete("s", "q")
            self.assertNotIn("secret", str(ctx.exception))


class AnswerTests(unittest.TestCase):
    def setUp(self):
        self.source = {"evidence_id": "ev_a", "source_id": "ID-10", "source_type": "document",
                       "source_path": "docs/example", "citation": "[DOC: example#p1]",
                       "text": "The review interval is six days.", "passage": "The review interval is six days."}

    def test_local_answers_are_exact_quotes_and_can_abstain(self):
        claim, = _quotes("What is the review interval?", [self.source])
        self.assertIn(claim["text"], self.source["passage"])
        self.assertEqual(claim["citations"], [self.source["citation"]])
        self.assertEqual(_quotes("Where is Atlantis?", [self.source]), [])

    def test_local_answers_require_named_subject_support(self):
        source = dict(self.source, text="Bank account number is 12345.", passage="Bank account number is 12345.")
        question = "What is the bank account number for Atlantis?"
        self.assertEqual(_quotes(question, [source]), [])
        self.assertEqual(_uncovered_named_terms(question, [source]), ["atlantis"])
        source["text"] = source["passage"] = "Atlantis bank account number is 12345."
        self.assertEqual(_uncovered_named_terms(question, [source]), [])
        self.assertEqual(_quotes(question, [source])[0]["text"], source["passage"])

    def test_ask_abstains_when_retrieved_sources_miss_named_subject(self):
        question = "What is the current bank account number for Atlantis?"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "evidence.sqlite3"
            record = Record("email", "EM-1", {"email_id":"EM-1"}, "Bank account number is 12345.",
                            "[EMAIL: EM-1]")
            with store.rebuild(path) as conn:
                store.insert(conn, "emails/messages.json", evidence_id("fixture", "emails/messages.json",
                            record.locator), record)
                store.finish(conn, {"dataset_revision":"fixture", "totals":{"parsed":1}})
            with store.open_store(path) as conn:
                row = conn.execute("SELECT evidence_id,source_id,source_path,source_type,citation,text,locator "
                                   "FROM evidence").fetchone()
            hit = dict(row)
            hit["excerpt"] = row["text"]
            with patch("backend.nexustrace.retrieval.retrieve", return_value=[hit]):
                result = ask(path, question, index_path=Path(tmp) / "index.sqlite3",
                             model_dir=Path(tmp) / "models", provider=None)
        self.assertEqual(result["status"], "insufficient")
        self.assertEqual(result["claims"], [])
        self.assertIn("atlantis", result["answer"])

    def test_kyc_status_accepts_formal_and_conversational_evidence(self):
        self.assertEqual(_kyc_observation("KYC status at disbursement: PENDING"),
                         ("disbursement", "PENDING"))
        self.assertEqual(_kyc_observation("KYC still says PENDING in DB"),
                         (None, "PENDING"))
        self.assertIsNone(_kyc_observation("KYC review is not mentioned."))

    def test_incident_registry_lookup_can_answer_from_one_supported_row(self):
        question = "Which incident registry entry records the Mumbai CDN edge cache miss spike?"
        self.assertTrue(compound(question))
        with sqlite3.connect(":memory:") as conn:
            conn.execute("CREATE TABLE evidence (evidence_id TEXT, metadata TEXT)")
            conn.execute("INSERT INTO evidence VALUES (?,?)",
                         ("ev_incident", json.dumps({"row":{"title":"Mumbai CDN edge cache miss spike"}})))
            hit = {"evidence_id":"ev_incident", "source_id":"INC-2026-008", "citation":"[SQL: incidents:INC-2026-008]",
                   "dataset_revision":"fixture", "locator":{"table":"incidents","primary_key":{"incident_id":"INC-2026-008"}},
                   "scores":{"coverage_role":"primary","corroborated":True}}
            result = compose(None, conn, question, [hit])
        self.assertEqual(result["status"], "answered")
        self.assertEqual(result["claims"][0]["citations"], ["[SQL: incidents:INC-2026-008]"])
        self.assertIn("INC-2026-008", result["claims"][0]["text"])

    def test_hosted_claims_require_supplied_ids_and_verbatim_support(self):
        support = {"id": "ev_a", "quote": "six days"}
        provider = Mock()
        def result(item):
            return json.dumps({"claims": [{"text": "Reviews occur every six days.", "support": [item]}]})
        provider.complete.return_value = result(support)
        claim, = _synthesize(provider, "Review interval?", [self.source])
        self.assertEqual(claim["citations"], [self.source["citation"]])
        for item in (dict(support, id="absent"), dict(support, quote="six weeks")):
            provider.complete.return_value = result(item)
            with self.assertRaises(ValueError):
                _synthesize(provider, "Review interval?", [self.source])

    def test_sql_planner_receives_schema_and_requires_structured_params(self):
        provider = Mock()
        provider.complete.return_value = '```json\n{"sql":"SELECT name FROM teams WHERE id = ?", "params":[3]}\n```'
        plan = make_planner(provider)("Team 3?", {"teams": ["id", "name"]})
        self.assertEqual(plan["params"], [3])
        self.assertEqual(json.loads(provider.complete.call_args.args[1])["schema"], {"teams": ["id", "name"]})
        provider.complete.return_value = '{"error":"ambiguous"}'
        with self.assertRaises(ValueError):
            make_planner(provider)("What about it?", {})
