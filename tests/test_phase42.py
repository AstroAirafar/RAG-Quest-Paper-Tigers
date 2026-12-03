from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from urllib.error import HTTPError
from unittest.mock import MagicMock, patch

from backend.nexustrace import pipeline, store
from backend.nexustrace.analytics.payment import plan
from backend.nexustrace.investigation import Investigator, classify
from backend.nexustrace.money import complete_quote, money_values, paise
from backend.nexustrace.providers import Provider, ProviderError
from backend.nexustrace.qa import _quotes
from backend.nexustrace.retrieval.search import _snippet


class FinancialVerificationTests(unittest.TestCase):
    def test_currency_grouping_precision_and_excerpt_boundaries(self):
        for literal in ("INR 5,01,500.25", "₹501,500.25", "Rs. 501500.2500", "5,01,500.25 INR"):
            with self.subTest(literal=literal):
                self.assertEqual(paise(literal), 50_150_025)
                self.assertEqual(money_values(f"Disputed principal {literal}."), {50_150_025})
        for literal in ("INR 5,0,500", "1,234.567", "--1.25"):
            self.assertIsNone(paise(literal))
        text = "The combined disputed amount was INR 5,01,500.25 after reconciliation."
        boundary = text.index(",")
        excerpt = text[:boundary]
        self.assertFalse(complete_quote(text, excerpt))
        self.assertNotIn("INR 5", _snippet(text, ["amount"], (0, boundary))[0])
        source = {"evidence_id": "a", "citation": "[EMAIL: EM-1]", "source_id": "EM-1", "source_path": "emails.json",
                  "source_type": "email", "text": text, "passage": excerpt}
        self.assertIn("INR 5,01,500.25", _quotes("What was the disputed amount?", [source])[0]["text"])
        claim = {"text": excerpt, "evidence_ids": ["a"], "support": [{"id": "a", "quote": excerpt}]}
        verified, rejected = Investigator._verify_claims([claim], {"a": source})
        self.assertFalse(verified)
        self.assertEqual(len(rejected), 1)

    def test_aggregate_completeness_and_deduplication(self):
        question = "What was the total exposure from failed chargeback reversals?"
        claim = {"text": "Failed chargeback reversals are subject to prior reconciliation for the total exposure.",
                 "evidence_ids": ["policy"]}
        duplicate = dict(claim, text=claim["text"].replace("prior reconciliation", "prior  reconciliation"))
        self.assertEqual(Investigator._deduplicate_claims([claim, duplicate]), [claim])
        coverage = Investigator._coverage([question], [claim], question)
        self.assertFalse(coverage[0]["claim_supported"])
        self.assertEqual(len(classify("Who owns this project? Also identify its department.").components), 2)
        self.assertIsNone(plan("What was the total exposure for chargeback reversals beyond the first quarter?"))

    def test_sql_aggregate_deduplicates_retries_and_flags_conflicting_principal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "raw"
            (root / "database").mkdir(parents=True)
            (root / "logs").mkdir()
            with closing(sqlite3.connect(root / "database/fixture.db")) as conn:
                conn.executescript("""
                    CREATE TABLE transactions(txn_id TEXT PRIMARY KEY, amount_inr REAL, status TEXT, item_type TEXT, created_at TEXT);
                    INSERT INTO transactions VALUES ('TXN-00881',0.10,'FAILED_REVERSAL','MWI_GEMS','2026-07-01T00:00:00Z'),
                      ('TXN-00882',0.20,'FAILED_REVERSAL','MWI_GEMS','2026-07-01T00:02:00Z'),
                      ('TXN-00883',0.30,'FAILED_REVERSAL','MWI_GEMS','2026-08-01T00:02:00Z'),
                      ('TXN-00884',0.05,'FAILED_REVERSAL','MWI_GEMS','2026-08-01T00:03:00Z');
                """)
            (root / "logs/payment_gateway.csv").write_text(
                "timestamp_utc,txn_id,gateway_ref,amount_inr,event_type,status,error_code\n"
                "2026-07-01T00:00:00Z,TXN-00881,PGW-0000881,0.10,CHARGEBACK_REVERSAL,FAILED,E1\n"
                "2026-07-01T00:01:00Z,TXN-00881,PGW-0000881,0.10,CHARGEBACK_REVERSAL,FAILED,E1\n"
                "2026-07-01T00:02:00Z,TXN-00882,PGW-0000882,0.20,CHARGEBACK_REVERSAL,FAILED,E1\n"
                "2026-08-01T00:02:00Z,TXN-00883,PGW-0000883,0.40,CHARGEBACK_REVERSAL,FAILED,E2\n", encoding="utf-8")
            path = root.parent / "index.sqlite3"
            pipeline.ingest(root, path)
            service = Investigator(path)
            complete = service.run("Calculate the total principal for failed chargeback reversals in July 2026", mode="quick")
            self.assertEqual(complete["status"], "answered")
            self.assertEqual(complete["aggregate"]["total_paise"], 30)
            self.assertEqual(complete["aggregate"]["transaction_count"], 2)
            self.assertEqual(complete["aggregate"]["event_count"], 3)
            self.assertEqual(len(complete["claims"][0]["evidence_ids"]), 5)
            incomplete = service.run("Calculate the total principal for failed chargeback reversals")
            self.assertEqual(incomplete["status"], "partial")
            self.assertIsNone(incomplete["aggregate"]["total_paise"])
            self.assertEqual(incomplete["aggregate"]["ledger_total_paise"], 65)
            self.assertEqual(incomplete["aggregate"]["ledger_only_count"], 1)
            self.assertEqual(incomplete["contradictions"][0]["amounts_paise"], [30, 40])
            self.assertFalse(incomplete["component_coverage"][0]["claim_supported"])
            bounded = Investigator(path, max_tool_calls=1).run("Calculate the total principal for failed chargeback reversals in July 2026")
            self.assertEqual(bounded["tool_calls"], 1)
            self.assertEqual(bounded["status"], "partial")
            self.assertEqual(bounded["aggregate"]["total_paise"], 30)

    def test_timeline_preserves_conflicting_and_unzoned_records(self):
        common = {"source_type": "sql", "source_id": "INC-1", "citation": "[SQL: incidents:INC-1]",
                  "text": "Observed by EMP-1", "locator": {"table": "incidents"}}
        events = Investigator._timeline([
            dict(common, evidence_id="a", timestamp_utc="2026-01-01T03:00:00Z"),
            dict(common, evidence_id="b", timestamp_utc="2026-01-01T02:00:00Z"),
            dict(common, evidence_id="c", timestamp_raw="2026-01-01"),
        ])
        self.assertCountEqual([event["time_quality"] for event in events], ["conflicting", "conflicting", "unplaced"])
        self.assertTrue(all("INC-1" in event["entities"] for event in events))

    def test_record_field_claim_binds_the_employee_id_and_directory_name(self):
        sources = {
            "payout": {"source_id": "PAY-1", "citation": "[SQL: payouts:PAY-1]",
                       "metadata": {"row": {"approved_by": "EMP-1"}}},
            "employee": {"source_id": "EMP-1", "citation": "[SQL: employees:EMP-1]",
                         "locator": {"table": "employees"}, "metadata": {"row": {"name": "Mira"}}},
            "other": {"source_id": "EMP-2", "citation": "[SQL: employees:EMP-2]",
                      "locator": {"table": "employees"}, "metadata": {"row": {"name": "Dev"}}},
        }
        for item in sources.values():
            item.update(text="Mira and Dev appear in the evidence.", source_path="db", source_type="sql")
        claim = {"record_field": "approved_by", "evidence_ids": ["payout", "employee", "other"]}
        good = dict(claim, text="Approved by: Mira (EMP-1).")
        bad = dict(claim, text="Approved by: Dev (EMP-1).")
        verified, rejected = Investigator._verify_claims([good, bad], sources)
        self.assertEqual([item["text"] for item in verified], [good["text"]])
        self.assertEqual([item["text"] for item in rejected], [bad["text"]])


class ProviderTransportTests(unittest.TestCase):
    @staticmethod
    def response(payload):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        return response

    def test_three_transports_and_model_metadata_contracts(self):
        shapes = {
            "openai": ({"choices": [{"message": {"content": "{}"}}]}, "chat/completions", "Authorization"),
            "anthropic": ({"content": [{"type": "text", "text": "{}"}]}, "messages", "X-api-key"),
        }
        for name, (payload, endpoint, header) in shapes.items():
            with self.subTest(name=name), patch("backend.nexustrace.providers.build_opener") as opener:
                provider = Provider(name, "test-model", "placeholder", retries=0)
                transport = opener.return_value.open
                transport.return_value = self.response(payload)
                self.assertEqual(provider.complete("Return JSON", "{}"), "{}")
                request = transport.call_args.args[0]
                self.assertTrue(request.full_url.endswith(endpoint))
                self.assertIn(header, request.headers)
                self.assertNotIn("placeholder", request.full_url)
                transport.return_value = self.response({"id": "test-model"})
                provider.probe()
                probe = transport.call_args.args[0]
                self.assertEqual(probe.get_method(), "GET")
                self.assertIsNone(probe.data)

    def test_vertex_sdk_uses_adc_model_metadata_and_bounded_generation(self):
        provider = Provider(
            "gemini", "gemini-3.5-flash", "", timeout_seconds=7, retries=1,
            project="nexustrace-rag-quest", location="global",
        )
        client = MagicMock()
        client.models.generate_content.return_value.text = '{"claims":[]}'
        client.models.get.return_value.name = "publishers/google/models/gemini-3.5-flash"
        response_schema = {"type": "OBJECT", "properties": {"claims": {"type": "ARRAY"}}}
        with patch("google.genai.Client", return_value=client) as create_client:
            self.assertEqual(
                provider.complete("system", "prompt", response_json_schema=response_schema), '{"claims":[]}'
            )
            options = create_client.call_args.kwargs["http_options"]
            self.assertEqual(options.timeout, 7000)
            self.assertEqual(options.retry_options.attempts, 1)
            self.assertEqual(create_client.call_args.kwargs["enterprise"], True)
            self.assertEqual(create_client.call_args.kwargs["project"], "nexustrace-rag-quest")
            request = client.models.generate_content.call_args.kwargs
            self.assertEqual(request["model"], "gemini-3.5-flash")
            self.assertEqual(request["contents"], "prompt")
            self.assertEqual(request["config"].max_output_tokens, 4000)
            self.assertEqual(request["config"].response_mime_type, "application/json")
            self.assertEqual(request["config"].response_json_schema, response_schema)
            provider.probe()
        client.models.get.assert_called_once_with(model="gemini-3.5-flash")
        self.assertEqual(client.close.call_count, 2)

    def test_vertex_transient_failure_retries_inside_one_deadline(self):
        from google.genai.errors import APIError

        provider = Provider(
            "gemini", "gemini-3.5-flash", "", timeout_seconds=10, retries=1,
            project="nexustrace-rag-quest", location="global",
        )
        first = MagicMock()
        first.models.generate_content.side_effect = APIError(503, {}, None)
        second = MagicMock()
        second.models.generate_content.return_value.text = '{"claims":[]}'
        with patch("google.genai.Client", side_effect=[first, second]) as create_client, \
             patch("backend.nexustrace.providers.time.sleep") as sleep:
            self.assertEqual(provider.complete("system", "prompt"), '{"claims":[]}')
        self.assertEqual(create_client.call_count, 2)
        self.assertEqual(create_client.call_args_list[0].kwargs["http_options"].timeout, 10000)
        self.assertLessEqual(create_client.call_args_list[1].kwargs["http_options"].timeout, 10000)
        self.assertEqual(sleep.call_count, 1)
        first.close.assert_called_once()
        second.close.assert_called_once()

    def test_provider_limits_and_retry_after(self):
        provider = Provider("openai", "test-model", "placeholder", timeout_seconds=5, retries=1)
        with patch("backend.nexustrace.providers.build_opener") as opener, patch("backend.nexustrace.providers.time.sleep") as sleep:
            with self.assertRaisesRegex(ProviderError, "context"):
                provider.complete("JSON", "x" * 40_001)
            opener.assert_not_called()
            transport = opener.return_value.open
            transport.side_effect = [HTTPError("https://example.invalid", 429, "limited", {"Retry-After": "1"}, io.BytesIO()),
                                     self.response({"choices": [{"message": {"content": "{}"}}]})]
            self.assertEqual(provider.complete("JSON", "{}"), "{}")
            sleep.assert_called_once_with(1.0)
            transport.reset_mock()
            transport.side_effect = HTTPError("https://example.invalid", 429, "limited", {"Retry-After": "60"}, io.BytesIO())
            with self.assertRaisesRegex(ProviderError, "429"):
                provider.complete("JSON", "{}")
            self.assertEqual(transport.call_count, 1)


class HostedPlanningTests(unittest.TestCase):
    def test_vertex_plan_drives_bounded_investigation_and_evidence_synthesis(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "raw"
            documents = root / "documents"
            documents.mkdir(parents=True)
            text = "Incident response guidance is in the cloud operations manual."
            (documents / "manual.md").write_text(text, encoding="utf-8")
            store_path = Path(tmp) / "evidence.sqlite3"
            pipeline.ingest(root, store_path)
            with store.open_store(store_path) as conn:
                row = conn.execute("SELECT evidence_id,citation FROM evidence").fetchone()
                manifest = store.manifest_for(conn)
            plan_response = json.dumps({
                "components": ["Where is the incident response guide?"],
                "domains": ["security"],
                "source_families": ["document"],
                "tools": ["hybrid_search", "source_inspection", "policy_and_timeline_review"],
            })
            quote_response = json.dumps({
                "claims": [{
                    "text": text,
                    "support": [{"id": row["evidence_id"], "quote": text}],
                }]
            })
            hit = {
                "evidence_id": row["evidence_id"], "citation": row["citation"],
                "excerpt": text, "dataset_revision": manifest["dataset_revision"],
            }
            provider = Provider(
                "gemini", "gemini-3.5-flash", "", project="nexustrace-rag-quest", location="global",
            )
            service = Investigator(
                store_path, index_path=Path(tmp) / "index.sqlite3", model_dir=Path(tmp) / "models",
                graph_path=None, provider=provider, max_tool_calls=1, cache_ttl_seconds=0,
            )
            with patch.object(Provider, "complete", autospec=True,
                              side_effect=[plan_response, quote_response]) as complete, \
                 patch("backend.nexustrace.investigation.retrieve", return_value=[hit]), \
                 patch("backend.nexustrace.qa.ask", return_value={"claims": [], "sources": [], "missing": []}):
                result = service.run("Where is the incident response guide?", mode="deep")
            self.assertEqual((result["provider_used"], result["provider_model"]),
                             ("gemini", "gemini-3.5-flash"))
            self.assertEqual(result["provider_calls"], 2)
            self.assertEqual(result["plan"]["planner"], "gemini")
            self.assertNotIn("evidence_graph", result["plan"]["tools"])
            self.assertIn("evidence_synthesis", [item["tool"] for item in result["tool_trace"]])
            self.assertEqual(result["claims"][0]["citations"], [row["citation"]])
            self.assertEqual(result["verification"]["verified_claims"], 1)
            self.assertEqual(complete.call_count, 2)
