"""Focused source-checked Part 4.2 questions outside the existing labeled splits."""

import json
from time import perf_counter

from backend.nexustrace.investigation import Investigator


CASES = (
    ("finance", "Calculate the total gateway-recorded principal for failed chargeback reversals in October 2026.",
     "case_report", "501,500.00", "[LOG: payment_gateway.csv:635]"),
    ("security", "What is the notified at for incident INC-2026-009?", "quick",
     "2026-08-19T06:35:00Z", "[SQL: incidents:INC-2026-009]"),
    ("fraud", "What is the reason for fraud override OVR-102?", "quick",
     "False positive on regional ISP CGNAT block", "[SQL: fraud_overrides:OVR-102]"),
    ("compliance", "What is the permission scope for role permission PERM-0002?", "quick",
     "staging-deploy", "[SQL: role_permissions:PERM-0002]"),
    ("operations", "What is the department for project PRJ-02?", "quick",
     "Finance", "[SQL: projects:PRJ-02]"),
)


def main():
    service = Investigator()
    observations = []
    for domain, question, mode, value, citation in CASES:
        start = perf_counter()
        result = service.run(question, mode=mode)
        sources = [*(result.get("evidence") or []), *(result.get("sources") or []),
                   *((result.get("calculation") or {}).get("sources") or [])]
        actual = result["answer"] if isinstance(result["answer"], str) else json.dumps(result["answer"])
        passed = result["status"] == "answered" and value in actual and citation in {item["citation"] for item in sources}
        observations.append({"domain": domain, "mode": mode, "status": result["status"], "checked_value_and_citation": passed,
                             "elapsed_seconds": round(perf_counter() - start, 3)})
    print(json.dumps(observations, indent=2))
    return 0 if all(item["checked_value_and_citation"] for item in observations) else 1


if __name__ == "__main__":
    raise SystemExit(main())
