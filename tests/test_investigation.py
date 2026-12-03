import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.nexustrace import store
from backend.nexustrace.investigation import Investigator, classify
from backend.nexustrace.model import Record, evidence_id


class InvestigationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store_path = Path(self.temp.name) / "evidence.sqlite3"
        self.record = Record(
            "document", "DOC-1", {"page": 1}, "The review status is complete.",
            "[DOC: manual#p1]", timestamp_raw="2026-07-01T10:00:00Z",
        )
        self.eid = evidence_id("fixture", "docs/manual.pdf", self.record.locator)
        with store.rebuild(self.store_path) as conn:
            store.insert(conn, "docs/manual.pdf", self.eid, self.record)
            store.finish(conn, {"dataset_revision": "fixture", "totals": {"parsed": 1}})
        self.hit = {
            "evidence_id": self.eid, "source_type": "document", "source_path": "docs/manual.pdf",
            "source_id": "DOC-1", "citation": "[DOC: manual#p1]", "locator": {"page": 1},
            "excerpt": self.record.text, "dataset_revision": "fixture",
        }

    def test_classifier_decomposes_and_selects_multi_source_tools(self):
        plan = classify("Which payout was disputed, how much was paid, and who approved it?")
        self.assertGreaterEqual(len(plan.components), 2)
        self.assertIn("finance", plan.domains)
        self.assertIn("read_only_analytics", plan.tools)
        self.assertIn("evidence_graph", plan.tools)
        self.assertIn("sql", plan.source_families)
        self.assertIn("email", plan.source_families)
        policy_plan = classify("What does the Anti-Fraud policy require?")
        self.assertEqual(policy_plan.source_families[0], "document")

    def test_investigation_honors_tool_budget_and_caches_snapshot_result(self):
        service = Investigator(self.store_path, graph_path=None, max_tool_calls=2, cache_ttl_seconds=30)
        with patch("backend.nexustrace.investigation.retrieve", return_value=[self.hit]) as search, \
             patch("backend.nexustrace.qa.ask", return_value={"sources": [], "claims": []}) as answer:
            first = service.run("What is the review status?")
            second = service.run("What is the review status?")
        self.assertEqual(first["tool_calls"], 2)
        self.assertLessEqual(first["iterations"], 5)
        self.assertEqual(second["cache"], "hit")
        self.assertEqual(search.call_count, 1)
        self.assertEqual(answer.call_count, 1)

    def test_empty_family_search_does_not_skip_later_source_families(self):
        service = Investigator(
            self.store_path, graph_path=None, max_iterations=3, max_tool_calls=12
        )
        with patch("backend.nexustrace.investigation.retrieve", return_value=[]) as search, \
             patch("backend.nexustrace.qa.ask", return_value={"sources": [], "claims": []}):
            result = service.run("What is the status of the incident?")
        searched_families = [
            call.kwargs["filters"].source_type
            for call in search.call_args_list
            if call.kwargs.get("filters") is not None
        ]
        self.assertIn("email", searched_families)
        self.assertEqual(result["iterations"], 3)

    def test_verifier_requires_resolving_verbatim_citations_and_claim_terms(self):
        with store.open_store(self.store_path) as conn:
            row = conn.execute("SELECT * FROM evidence WHERE evidence_id=?", (self.eid,)).fetchone()
            source = dict(row)
            source["metadata"] = json.loads(source["metadata"])
            source["locator"] = json.loads(source["locator"])
            source["dataset_revision"] = "fixture"
        claim = {
            "text": "The review status is complete.",
            "evidence_ids": [self.eid],
            "citations": [self.record.citation],
            "support": [{"id": self.eid, "quote": self.record.text}],
        }
        verified, rejected = Investigator._verify_claims([claim], {self.eid: source})
        self.assertEqual(len(verified), 1)
        self.assertEqual(verified[0]["verification"], "verbatim_source_and_lexical_support")
        unsupported = dict(claim, text="The review status is incomplete.")
        unsupported.pop("support")
        verified, rejected = Investigator._verify_claims([unsupported], {self.eid: source})
        self.assertEqual(verified, [])
        self.assertEqual(rejected[0]["reason"], "claim terms are not supported by cited text")

    def test_verifier_rejects_role_reversal_despite_all_terms_appearing_in_source(self):
        source = {
            "evidence_id": self.eid,
            "citation": self.record.citation,
            "source_type": "document",
            "source_id": "DOC-1",
            "source_path": "docs/approvals.pdf",
            "text": "Mira requested the transfer, while Dev approved it.",
            "metadata": {},
        }
        claim = {
            "text": "Dev requested the transfer, while Mira approved it.",
            "evidence_ids": [self.eid],
            "citations": [self.record.citation],
            "support": [{"id": self.eid, "quote": source["text"]}],
        }
        verified, rejected = Investigator._verify_claims([claim], {self.eid: source})
        self.assertEqual(verified, [])
        self.assertEqual(
            rejected[0]["reason"],
            "claim is not an exact quotation from its cited support",
        )

    def test_gateway_event_claim_uses_log_path_and_native_event_type_field(self):
        source = {
            "evidence_id": self.eid,
            "citation": "[LOG: payment_gateway.csv:2]",
            "source_type": "log",
            "source_path": "payment_gateway.csv",
            "source_id": "payment_gateway.csv:2",
            "text": "event_type=AUTH_INIT txn_id=TXN-00001",
            "metadata": {"fields": {"event_type": "AUTH_INIT", "txn_id": "TXN-00001"}},
        }
        claim = {
            "text": "Gateway event types: AUTH_INIT.",
            "evidence_ids": [self.eid],
            "citations": [source["citation"]],
        }
        verified, rejected = Investigator._verify_claims([claim], {self.eid: source})
        self.assertEqual(len(verified), 1)
        self.assertEqual(rejected, [])

    def test_compound_component_coverage_uses_linked_source_facts(self):
        component = "Which creator received a major Q3 payout despite failing mandatory onboarding requirements"
        evidence = {
            self.eid: {
                "evidence_id": self.eid,
                "text": ("payouts creator_id CR-208; creator handle AetherStream; "
                         "KYC status PENDING; policy requires VERIFIED KYC before disbursement"),
            }
        }
        claims = [
            {"text": "Creator id: AetherStream.", "evidence_ids": [self.eid]},
            {"text": "Payout: INR 420,000.", "evidence_ids": [self.eid]},
            {"text": "KYC status at disbursement: PENDING; policy requires verified onboarding.",
             "evidence_ids": [self.eid]},
        ]
        coverage, = Investigator._coverage([component], claims)
        self.assertTrue(coverage["claim_supported"])

        unrelated_evidence = {
            self.eid: {"evidence_id": self.eid, "text": "The review status is complete."}
        }
        unrelated = {"text": "The review status is complete.", "evidence_ids": [self.eid]}
        coverage, = Investigator._coverage([component], [unrelated])
        self.assertFalse(coverage["claim_supported"])

    def test_base_answer_gap_is_cleared_only_when_investigation_covers_component(self):
        coverage = [
            {"component": "Which claimant filed the strike", "claim_supported": True},
            {"component": "which recording was identified", "claim_supported": False},
        ]
        unresolved = Investigator._unresolved_components(
            coverage,
            ["Which claimant filed the strike", "which recording was identified", "No matching source row."],
        )
        self.assertEqual(unresolved, ["which recording was identified", "No matching source row."])

    def test_recording_coverage_matches_structured_content_reference(self):
        component = "which recording was identified"
        evidence = {
            self.eid: {
                "evidence_id": self.eid,
                "text": "dmca_strikes content_reference: Licensed indie track in stream outro VOD 7613",
            }
        }
        claim = {
            "text": "Content reference: Licensed indie track in stream outro (VOD #7613).",
            "evidence_ids": [self.eid],
        }
        coverage, = Investigator._coverage([component], [claim])
        self.assertTrue(coverage["claim_supported"])

    def test_compound_coverage_rejects_context_free_keyword_overlap(self):
        question = "Which agency was named in the HDFC fraud alert, and which containment steps were taken?"
        component = "and which containment steps were taken"
        unrelated_id = self.eid
        relevant_id = "ev_fraud"
        evidence = {
            unrelated_id: {
                "evidence_id": unrelated_id,
                "text": "Data breach response includes bucket lock and WAF containment steps completed.",
            },
            relevant_id: {
                "evidence_id": relevant_id,
                "text": ("HDFC fraud alert: remaining payouts frozen, velocity breaker restored, "
                         "and subnet blocked."),
            },
        }
        claims = [
            {"text": evidence[unrelated_id]["text"], "evidence_ids": [unrelated_id]},
            {"text": evidence[relevant_id]["text"], "evidence_ids": [relevant_id]},
        ]
        coverage, = Investigator._coverage([component], claims, question)
        self.assertTrue(coverage["claim_supported"])
        self.assertEqual(coverage["evidence_ids"], [relevant_id])

    def test_time_coverage_requires_the_requested_action_not_only_a_nearby_sla(self):
        component = "What is the response time for a live copyright removal on a moderator shift"
        claim = {
            "text": "Live copyright complaints are routed immediately.",
            "evidence_ids": [self.eid],
        }
        coverage, = Investigator._coverage([component], [claim])
        self.assertFalse(coverage["claim_supported"])

    def test_temporal_source_coverage_requires_matching_action_and_time_in_passage(self):
        component = "What is the response time for a live copyright removal on a moderator shift"
        evidence = {
            "unrelated": {
                "source_id": "DOC-2",
                "source_path": "docs/shift.pdf",
                "text": "Live copyright complaints are routed immediately.\n\n"
                        "Strike appeals require initial triage within 24 hours.",
            },
            "relevant": {
                "source_id": "DOC-3",
                "source_path": "docs/shift.pdf",
                "text": "Escalation Category First-Response Resolution SLA\n"
                        "Live DMCA Takedown 30 minutes <= 4 hours.",
            },
        }
        self.assertFalse(Investigator._component_has_evidence(
            component, {"unrelated"}, evidence
        ))
        self.assertTrue(Investigator._component_has_evidence(
            component, {"relevant"}, evidence
        ))

    def test_component_coverage_rejects_claims_about_a_different_incident(self):
        component = "What notification window applies to incident INC-2026-020 with severity SEV-2"
        claim = {
            "text": "The SEV-1 notification window is two hours.",
            "evidence_ids": ["wrong"],
        }
        evidence = {
            "wrong": {
                "source_id": "SL-0356",
                "source_path": "slack/incident-thread.json",
                "text": "INC-2026-012 was notified after five hours for a SEV-1 incident.",
            }
        }
        coverage, = Investigator._coverage([component], [claim], evidence=evidence)
        self.assertFalse(coverage["claim_supported"])

    def test_exact_incident_id_does_not_replace_requested_policy_terms(self):
        component = "What acknowledgement SLA and notification window apply to incident INC-2026-020 with severity SEV-2"
        claim = {
            "text": "INC-2026-020 was a SEV-2 ingest node outage.",
            "evidence_ids": ["incident"],
        }
        evidence = {
            "incident": {
                "source_id": "INC-2026-020",
                "source_path": "database/mwi_enterprise.db",
                "text": "The incident severity was SEV-2.",
                "metadata": {"row": {"incident_id": "INC-2026-020", "severity": "SEV-2"}},
            }
        }
        coverage, = Investigator._coverage([component], [claim], evidence=evidence)
        self.assertFalse(coverage["claim_supported"])

    def test_component_coverage_requires_named_policy_source(self):
        component = "What response steps does the Trust & Safety Anti-Fraud policy prescribe?"
        claim = {
            "text": "Trust & Safety shifts require two analysts during evening coverage.",
            "evidence_ids": ["wrong"],
        }
        evidence = {
            "wrong": {
                "source_id": "OPS-TNS-202611",
                "source_path": "documents/Moderation_Team_Shift_Schedule_Nov2026.pdf",
                "text": claim["text"],
            }
        }
        coverage, = Investigator._coverage([component], [claim], evidence=evidence)
        self.assertFalse(coverage["claim_supported"])

    def test_policy_rule_claim_is_extracted_and_verified_from_cited_policy(self):
        source = {
            "evidence_id": self.eid,
            "source_type": "document",
            "source_path": "policies/creator-policy.pdf",
            "source_id": "POL-1",
            "citation": "[DOC: creator-policy.pdf#p2]",
            "text": "Accounts marked PENDING or REJECTED are automatically ineligible for disbursement.",
            "metadata": {},
        }
        claims = Investigator._policy_rule_claims(
            "Which creator failed mandatory onboarding requirements?", {self.eid: source}
        )
        verified, rejected = Investigator._verify_claims(claims, {self.eid: source})
        self.assertEqual(len(verified), 1)
        self.assertEqual(rejected, [])
        self.assertEqual(verified[0]["citations"], [source["citation"]])

    def test_exact_paise_check_must_reconcile_to_cited_row(self):
        source = {
            "evidence_id": self.eid, "citation": self.record.citation,
            "text": "Payout row.", "metadata": {"row": {
                "gross_inr": 112000.0, "platform_fee_inr": 33600.0, "net_inr": 78400.0,
            }},
        }
        claim = {
            "text": ("Gross INR 112,000.00; platform fee INR 33,600.00; net INR 78,400.00; "
                     "gross less fee reconciles to net (INR 78,400.00)."),
            "evidence_ids": [self.eid], "citations": [self.record.citation],
            "calculation_verified": True,
            "calculation": {"kind": "financial_check", "gross_paise": 11200000,
                            "fee_paise": 3360000, "net_paise": 7840000},
        }
        verified, _ = Investigator._verify_claims([claim], {self.eid: source})
        self.assertEqual(verified[0]["verification"], "deterministic_integer_paise_and_row_lineage")
        claim["calculation"]["net_paise"] = 7840001
        verified, rejected = Investigator._verify_claims([claim], {self.eid: source})
        self.assertEqual(verified, [])
        self.assertEqual(rejected[0]["reason"], "calculation does not match its source row")

    def test_financial_check_reports_source_arithmetic_conflict(self):
        source = {"citation": self.record.citation, "text": "Payout row.", "metadata": {"row": {
            "gross_inr": 10, "platform_fee_inr": 2, "net_inr": 7,
        }}}
        check = {"gross": "INR 10.00", "platform_fee": "INR 2.00", "net": "INR 7.00",
                 "gross_minus_fee": "INR 8.00", "reconciles": False}
        claim = {"text": Investigator._financial_claim_text(check), "evidence_ids": [self.eid],
                 "calculation_verified": True, "calculation": {
                     "kind": "financial_check", "gross_paise": 1000, "fee_paise": 200, "net_paise": 700,
                 }}
        verified, rejected = Investigator._verify_claims([claim], {self.eid: source})
        self.assertEqual(rejected, [])
        self.assertIn("does not reconcile", verified[0]["text"])

    def test_amount_conflicts_are_reported_with_both_source_citations(self):
        items = [
            {"evidence_id": "ev_a", "citation": "[SQL: transactions:T-1]", "source_type": "sql",
             "metadata": {"row": {"txn_id": "T-1", "amount_inr": 10.00}}},
            {"evidence_id": "ev_b", "citation": "[LOG: gateway.csv:2]", "source_type": "log",
             "metadata": {"fields": {"txn_id": "T-1", "amount_inr": "11.00"}}},
        ]
        conflict, = Investigator._contradictions(items)
        self.assertEqual(conflict["kind"], "transaction_amount_mismatch")
        self.assertEqual(conflict["amounts_paise"], [1000, 1100])
        self.assertEqual(len(conflict["citations"]), 2)

    def test_severity_matrix_claim_binds_both_columns_to_native_incident(self):
        incident = {"source_type":"sql", "source_id":"INC-2030-001", "evidence_id":"incident",
                    "citation":"[SQL: incidents:INC-2030-001]",
                    "locator":{"table":"incidents"}, "metadata":{"row":{"severity":"SEV-2"}}}
        policy = {"evidence_id":"policy", "citation":"[DOC: runbook.md#L1-L4]", "source_type":"document",
                  "text":"| Severity | Ack SLA | Status Notification |\n| --- | --- | --- |\n"
                         "| SEV-1 | 5 min | 1 hour |\n| SEV-2 | 8 min | 25 min |"}
        question = "What acknowledgement SLA and notification window apply to incident INC-2030-001?"
        claims = Investigator._severity_sla_claims(question, {"incident":incident, "policy":policy})
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0]["evidence_ids"], ["incident", "policy"])
        self.assertIn("Ack SLA 8 min and Status notification 25 min", claims[0]["text"])
        self.assertEqual(Investigator._severity_sla_claims(question + " SEV-1", {"incident":incident,"policy":policy}), [])
