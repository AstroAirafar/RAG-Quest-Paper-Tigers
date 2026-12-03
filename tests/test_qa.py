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
from backend.nexustrace import analytics, store
from backend.nexustrace.investigation import Investigator
from backend.nexustrace.model import Record, evidence_id
from backend.nexustrace.qa import _quotes, _synthesize, _uncovered_named_terms, ask, make_planner
from backend.nexustrace.answers import _kyc_observation, compose
from backend.nexustrace.retrieval.coverage import clauses, compound


class ProviderTests(unittest.TestCase):
    def test_provider_selection_and_key_redaction(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(configured())
            with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY"):
                configured("openai", "test-model")
            with self.assertRaisesRegex(ValueError, "NEXUSTRACE_VERTEX_PROJECT"):
                configured("gemini")
        with patch.dict(os.environ, {
            "NEXUSTRACE_VERTEX_PROJECT": "nexustrace-rag-quest",
            "NEXUSTRACE_VERTEX_LOCATION": "global",
        }, clear=True):
            provider = configured("gemini")
            self.assertEqual((provider.model, provider.project, provider.location),
                             ("gemini-3.5-flash", "nexustrace-rag-quest", "global"))
            self.assertEqual(provider.key, "")
            with self.assertRaisesRegex(ValueError, "model ID"):
                configured("gemini", "../another/path")

    def test_three_http_transports_match_provider_shapes(self):
        for name, envelope in (
            ("openai", {"choices": [{"message": {"content": "response"}}]}),
            ("anthropic", {"content": [{"type": "text", "text": "response"}]}),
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

    def test_transient_provider_failure_retries_with_a_bounded_attempt_count(self):
        response = io.BytesIO(json.dumps({"choices": [{"message": {"content": "response"}}]}).encode())
        with patch("backend.nexustrace.providers.build_opener") as op, \
             patch("backend.nexustrace.providers.time.sleep"):
            op.return_value.open.side_effect = [
                HTTPError("https://example.invalid", 503, "unavailable", {}, None),
                response,
            ]
            provider = Provider("openai", "test-model", "unit-test-key", retries=1)
            self.assertEqual(provider.complete("system", "question"), "response")
            self.assertEqual(op.return_value.open.call_count, 2)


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

    def test_quote_ranking_prefers_the_requested_phrase_over_contextual_terms(self):
        question = "What is the response time for a live copyright removal on a moderator shift?"
        passage = (
            "Live moderator shift response time is two minutes.\n\n"
            "First-response: Live copyright removal complaints are escalated immediately."
        )
        source = dict(self.source, text=passage, passage=passage)
        claim, = _quotes(question, [source])
        self.assertIn("copyright removal", claim["text"].casefold())

    def test_temporal_answer_rejects_nearby_sla_and_selects_matching_action(self):
        question = "What is the response time for a live copyright removal on a moderator shift?"
        unrelated = dict(
            self.source,
            evidence_id="ev_unrelated",
            citation="[DOC: shift#p2]",
            text="Live copyright complaints are routed immediately.\n\n"
                 "Strike appeals require initial triage within 24 hours.",
            passage="Live copyright complaints are routed immediately.\n\n"
                    "Strike appeals require initial triage within 24 hours.",
        )
        relevant = dict(
            self.source,
            evidence_id="ev_relevant",
            citation="[DOC: shift#p3]",
            text="Escalation Category First-Response Resolution Mandatory Escalation Contact\n"
                 "SLA SLA\nLive DMCA Takedown 30 minutes <= 4 hours.",
            passage="Escalation Category First-Response Resolution Mandatory Escalation Contact\n"
                    "SLA SLA\nLive DMCA Takedown 30 minutes <= 4 hours.",
        )
        claims = _quotes(question, [unrelated, relevant], max_results=5)
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0]["citations"], ["[DOC: shift#p3]"])
        self.assertIn("First-Response", claims[0]["text"])
        self.assertIn("30 minutes", claims[0]["text"])

    def test_leading_identifier_context_is_attached_to_the_first_question_component(self):
        question = "For transaction TXN-00001, what amount was recorded and which gateway stages are logged?"
        self.assertEqual(
            clauses(question),
            [
                "For transaction TXN-00001 what amount was recorded",
                "which gateway stages are logged",
            ],
        )

    def test_local_answer_excerpt_does_not_cut_a_token_at_the_size_limit(self):
        passage = "review status" + " ok " * 394 + "can continue."
        source = dict(self.source, text=passage, passage=passage)
        claim, = _quotes("What is the review status?", [source])
        self.assertNotEqual(claim["text"][-2:], "ca")
        evidence = {
            "ev_a": {
                "evidence_id": "ev_a", "citation": self.source["citation"],
                "source_type": "document", "source_id": "ID-10",
                "source_path": "docs/example", "text": passage, "metadata": {},
            }
        }
        verified, rejected = Investigator._verify_claims([claim], evidence)
        self.assertEqual(len(verified), 1)
        self.assertEqual(rejected, [])

    def test_local_answers_require_named_subject_support(self):
        source = dict(self.source, text="Bank account number is 12345.", passage="Bank account number is 12345.")
        question = "What is the bank account number for Atlantis?"
        self.assertEqual(_quotes(question, [source]), [])
        self.assertEqual(_uncovered_named_terms(question, [source]), ["atlantis"])
        source["text"] = source["passage"] = "Atlantis bank account number is 12345."
        self.assertEqual(_uncovered_named_terms(question, [source]), [])
        self.assertEqual(_quotes(question, [source])[0]["text"], source["passage"])

    def test_local_quotes_require_the_requested_record_identifier(self):
        question = "What notification window applies to incident INC-2026-020 with severity SEV-2?"
        source = dict(
            self.source,
            text="The two-hour notification window is described for SEV-1, SEV-2, and SEV-3 generally.",
            passage="The two-hour notification window is described for SEV-1, SEV-2, and SEV-3 generally.",
        )
        self.assertEqual(_quotes(question, [source]), [])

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

    def test_auto_numeric_planning_falls_back_to_retrieved_evidence(self):
        question = "How many giraffes are described in the report?"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "evidence.sqlite3"
            record = Record("document", "DOC-2", {"page": 1},
                            "The report describes two giraffes in the exhibit.",
                            "[DOC: exhibit#p1]")
            with store.rebuild(path) as conn:
                store.insert(conn, "docs/exhibit.pdf", evidence_id("fixture", "docs/exhibit.pdf",
                            record.locator), record)
                store.finish(conn, {"dataset_revision": "fixture", "totals": {"parsed": 1}})
            with store.open_store(path) as conn:
                hit = dict(conn.execute("SELECT evidence_id,source_type,source_path,source_id,citation,locator,text "
                                        "FROM evidence").fetchone())
            hit["excerpt"] = hit.pop("text")
            with patch("backend.nexustrace.analytics.text_to_sql",
                       side_effect=analytics.UnsupportedQuestion("unsupported local question")):
                with patch("backend.nexustrace.retrieval.retrieve", return_value=[hit]):
                    result = ask(path, question, index_path=Path(tmp) / "index.sqlite3",
                                 model_dir=Path(tmp) / "models", provider=None)
        self.assertEqual(result["status"], "excerpts")
        self.assertEqual(result["claims"][0]["citations"], ["[DOC: exhibit#p1]"])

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

    def test_permission_fields_resolve_the_employee_and_revocation_timestamp(self):
        question = "Which employee was granted permission PERM-0001, and when was it revoked?"
        with sqlite3.connect(":memory:") as conn:
            conn.execute("CREATE TABLE evidence (evidence_id TEXT, metadata TEXT)")
            conn.executemany("INSERT INTO evidence VALUES (?,?)", [
                ("ev_permission", json.dumps({"row": {
                    "perm_id": "PERM-0001", "emp_id": "EMP-087",
                    "revoked_at": "2026-09-01T00:00:00Z",
                }})),
                ("ev_employee", json.dumps({"row": {
                    "emp_id": "EMP-087", "name": "Example Employee",
                }})),
            ])
            hits = [
                {
                    "evidence_id": "ev_permission", "source_id": "PERM-0001",
                    "citation": "[SQL: role_permissions:PERM-0001]",
                    "locator": {"table": "role_permissions", "primary_key": {"perm_id": "PERM-0001"}},
                    "scores": {"coverage_role": "primary", "corroborated": True},
                },
                {
                    "evidence_id": "ev_employee", "source_id": "EMP-087",
                    "citation": "[SQL: employees:EMP-087]",
                    "scores": {"coverage_role": "related_row"},
                },
            ]
            result = compose(None, conn, question, hits)
        self.assertEqual(result["status"], "answered")
        self.assertTrue(any("Example Employee" in claim["text"] for claim in result["claims"]))
        self.assertTrue(any("2026-09-01" in claim["text"] for claim in result["claims"]))
        self.assertIn("[SQL: employees:EMP-087]", result["claims"][0]["citations"])

    def test_hosted_claims_require_supplied_ids_and_verbatim_support(self):
        support = {"id": "ev_a", "quote": self.source["text"]}
        provider = Mock()
        def result(item):
            return json.dumps({"claims": [{"text": self.source["text"], "support": [item]}]})
        provider.complete.return_value = result(support)
        claim, = _synthesize(provider, "Review interval?", [self.source])
        self.assertEqual(claim["citations"], [self.source["citation"]])
        for item in (dict(support, id="absent"), dict(support, quote="six weeks")):
            provider.complete.return_value = result(item)
            with self.assertRaises(ValueError):
                _synthesize(provider, "Review interval?", [self.source])
        provider.complete.return_value = json.dumps({
            "claims": [{"text": "Reviews occur every six days.",
                        "support": [{"id": "ev_a", "quote": self.source["text"]}]}]
        })
        with self.assertRaisesRegex(ValueError, "exact quotation"):
            _synthesize(provider, "Review interval?", [self.source])

    def test_hosted_synthesis_sends_only_bounded_redacted_passages(self):
        source = dict(
            self.source,
            passage="Contact alice@example.com or +91 98765 43210. api_key=secret-value. " + "x" * 3000,
        )
        provider = Mock()
        provider.complete.return_value = 'Structured answer: {"claims":[]} End.'
        self.assertEqual(_synthesize(provider, "Review evidence?", [source]), [])
        payload = json.loads(provider.complete.call_args.args[1])
        self.assertIn("claims", provider.complete.call_args.kwargs["response_json_schema"]["properties"])
        sent = payload["sources"][0]["text"]
        self.assertIn("[REDACTED_EMAIL]", sent)
        self.assertIn("[REDACTED_PHONE]", sent)
        self.assertIn("[REDACTED_SECRET]", sent)
        self.assertNotIn("alice@example.com", sent)
        self.assertNotIn("98765 43210", sent)
        self.assertNotIn("secret-value", sent)
        self.assertLessEqual(len(sent), 1200)

    def test_sql_planner_receives_schema_and_requires_structured_params(self):
        provider = Mock()
        provider.complete.return_value = '```json\n{"sql":"SELECT name FROM teams WHERE id = ?", "params":[3]}\n```'
        plan = make_planner(provider)("Team 3?", {"teams": ["id", "name"]})
        self.assertEqual(plan["params"], [3])
        self.assertEqual(json.loads(provider.complete.call_args.args[1])["schema"], {"teams": ["id", "name"]})
        provider.complete.return_value = '{"error":"ambiguous"}'
        with self.assertRaises(ValueError):
            make_planner(provider)("What about it?", {})
