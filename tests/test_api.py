import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from backend.nexustrace import store
from backend.nexustrace.api import ApiConfig, create_app
from backend.nexustrace.model import Record, evidence_id
from backend.nexustrace.providers import Provider, ProviderError


class ApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.store_path = root / "evidence.sqlite3"
        self.record = Record("document", "DOC-1", {"page": 1}, "The local review is complete.",
                             "[DOC: manual#p1]", timestamp_raw="2026-07-01")
        self.eid = evidence_id("fixture", "docs/manual.pdf", self.record.locator)
        with store.rebuild(self.store_path) as conn:
            store.insert(conn, "docs/manual.pdf", self.eid, self.record)
            store.finish(conn, {"dataset_revision": "fixture", "totals": {"parsed": 1}})
        config = ApiConfig(
            store_path=self.store_path, dataset_path=root / "raw", index_path=root / "semantic.sqlite3",
            model_dir=root / "models", graph_path=root / "graph.sqlite3",
        )
        self.service = Mock()
        self.service.run.return_value = {"status": "answered", "answer": "Verified."}
        with patch.dict(os.environ, {"NEXUSTRACE_PROVIDER": "local"}):
            self.client = TestClient(create_app(config, self.service), base_url="http://127.0.0.1")

    def test_health_and_evidence_endpoints_resolve_snapshot_ids(self):
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["dataset_revision"], "fixture")
        self.assertEqual(health.json()["status"], "degraded")
        response = self.client.get(f"/api/evidence/{self.eid}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["citation"], self.record.citation)
        self.assertEqual(response.json()["source_path"], "docs/manual.pdf")
        self.assertNotIn(str(self.store_path.parent), response.text)

    def test_question_routes_validate_modes_and_forward_to_service(self):
        response = self.client.post("/api/ask", json={"question": "What happened?", "mode": "quick"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"], "Verified.")
        self.service.run.assert_called_once_with("What happened?", mode="quick")
        self.assertEqual(self.client.post("/api/investigations", json={"question": "Deep?", "mode": "case_report"}).status_code, 200)
        self.assertEqual(self.client.post("/api/ask", json={"question": "Q", "mode": "unbounded"}).status_code, 422)

    def test_dashboard_stats_describe_the_active_snapshot(self):
        response = self.client.get("/api/stats")
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["dataset_revision"], "fixture")
        self.assertEqual(result["indexed_records"], 1)
        self.assertEqual(result["source_files"], 1)
        self.assertGreaterEqual(result["identifier_links"], 1)
        self.assertEqual(result["sources"], [{"source_type": "document", "records": 1, "files": 1}])

    def test_evidence_fields_are_opt_in_and_excerpts_remain_bounded(self):
        url = f"/api/evidence/{self.eid}"
        self.assertNotIn("timestamp_raw", self.client.get(url).json())
        result = self.client.get(url, params={"include_fields": True, "max_chars": 5}).json()
        self.assertEqual(result["timestamp_raw"], "2026-07-01")
        self.assertIsNone(result["timestamp_utc"])
        self.assertEqual(result["fields"], {})
        self.assertEqual(result["excerpt"], "The l")
        self.assertTrue(result["truncated"])
        self.assertFalse(result["original_verified"])

    def test_request_body_size_is_bounded(self):
        response = self.client.post("/api/ask", json={"question": "x" * 70_000})
        self.assertEqual(response.status_code, 413)

    def test_loopback_authority_and_browser_origin(self):
        self.assertEqual(self.client.get("/health", headers={"host": "external.example"}).status_code, 400)
        response = self.client.post("/api/ask", headers={"origin": "https://external.example"},
                                    json={"question": "What happened?"})
        self.assertEqual(response.status_code, 403)
        self.service.run.assert_not_called()
        self.assertEqual(self.client.get("/health", headers={"origin": "http://127.0.0.1"}).status_code, 200)

    def test_chunked_request_is_bounded_without_content_length(self):
        def chunks():
            yield b'{"question":"'
            yield b"x" * 33_000
            yield b"x" * 33_000
            yield b'"}'
        response = self.client.post("/api/ask", content=chunks(), headers={"content-type": "application/json"})
        self.assertEqual(response.status_code, 413)
        self.service.run.assert_not_called()

    def test_provider_failure_is_reported_as_upstream_failure(self):
        self.service.run.side_effect = ProviderError("openai returned HTTP 503 after 2 attempts.")
        response = self.client.post(
            "/api/ask", json={"question": "What happened?", "provider": "local"}
        )
        self.assertEqual(response.status_code, 502)
        self.assertIn("HTTP 503", response.json()["detail"])

    def test_explicit_provider_fallback_reports_the_actual_answer_engine(self):
        hosted = Mock()
        hosted.run.side_effect = ProviderError("openai returned HTTP 429.")
        option = Provider("openai", "test-model", "placeholder")
        with patch("backend.nexustrace.api.configured", side_effect=lambda name, model: option if name == "openai" else None), \
             patch("backend.nexustrace.api._new_investigator", return_value=hosted):
            response = self.client.post("/api/investigations", json={"question": "Find records", "mode": "deep",
                                                                   "provider": "openai", "offline_fallback": True})
        result = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual((result["provider_requested"], result["provider_used"]), ("openai", "local"))
        self.assertIn("429", result["provider_warning"])
        self.assertNotIn("placeholder", response.text)
        self.service.run.assert_called_once_with("Find records", mode="deep")

    def test_evidence_identifier_is_not_a_path(self):
        self.assertEqual(self.client.get("/api/evidence/../../secret").status_code, 404)
