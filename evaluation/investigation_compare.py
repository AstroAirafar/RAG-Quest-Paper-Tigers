"""Measure local investigation completion, cited coverage and abstention."""

import argparse
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

from backend.nexustrace.investigation import Investigator
from backend.nexustrace.store import manifest_for, open_store
from evaluation.answer_compare import UNANSWERABLE
from evaluation.compare import _validate_output, _write_report


def score_case(case, result, seconds, connection=None):
    expected = set(case["gold"])
    observed = {
        citation
        for claim in result.get("claims", [])
        for citation in claim.get("citations", [])
    }
    found = expected & observed
    coverage = result.get("component_coverage", [])
    complete = (
        result["status"] == "answered"
        and bool(result.get("claims"))
        and not result.get("unresolved")
        and bool(coverage) and all(item["claim_supported"] for item in coverage)
    )
    citation_links = 0
    resolved_links = 0
    if connection is not None:
        for claim in result.get("claims", []):
            for eid, citation in zip(claim["evidence_ids"], claim["citations"], strict=True):
                citation_links += 1
                resolved_links += bool(connection.execute(
                    "SELECT 1 FROM evidence WHERE evidence_id=? AND citation=?", (eid,citation)
                ).fetchone())
    return {
        "status": result["status"],
        "answer_complete": complete,
        "gold_citations_found": len(found),
        "gold_citations_total": len(expected),
        "gold_citations_complete": expected <= observed,
        "complete_with_gold": complete and expected <= observed,
        "verified_claims": result["verification"]["verified_claims"],
        "rejected_claims": len(result["verification"]["rejected_claims"]),
        "citation_links": citation_links,
        "resolved_citation_links": resolved_links,
        "tool_calls": result["tool_calls"],
        "iterations": result["iterations"],
        "seconds": round(seconds, 3),
    }


def _summary(rows):
    return {
        "cases": len(rows),
        "verified_claims": sum(row["verified_claims"] for row in rows),
        "rejected_claims": sum(row["rejected_claims"] for row in rows),
        "citation_links": sum(row["citation_links"] for row in rows),
        "resolved_citation_links": sum(row["resolved_citation_links"] for row in rows),
        "answer_complete_rate": mean(row["answer_complete"] for row in rows) if rows else 0,
        "complete_with_gold_rate": mean(row["complete_with_gold"] for row in rows) if rows else 0,
        "gold_citation_recall": (
            sum(row["gold_citations_found"] for row in rows)
            / sum(row["gold_citations_total"] for row in rows)
        ) if rows else 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--split", choices=("all", "holdout", "official", "phase3", "independent"), default="all"
    )
    parser.add_argument("--questions-file", type=Path)
    parser.add_argument("--out", type=Path, help="Write an atomic, local JSON metrics report")
    args = parser.parse_args()

    if args.questions_file:
        question_file = args.questions_file
    elif args.split == "independent":
        question_file = Path(__file__).with_name("phase3-independent.json")
    else:
        question_file = Path(__file__).with_name("questions.json")
    cases = json.loads(question_file.read_text(encoding="utf-8"))
    selected = (
        {"holdout", "official", "phase3"}
        if args.split == "all" else {args.split}
    )
    cases = [case for case in cases if case["split"] in selected]
    if not cases:
        parser.error("No questions found for the selected split.")
    service = Investigator()
    output = _validate_output(args.out, service.store_path) if args.out else None
    results = {"mode": "deep", "by_split": {}, "unanswerable": {}}
    rows_by_split = {}
    with open_store(service.store_path) as conn:
        results["dataset_revision"] = manifest_for(conn)["dataset_revision"]
        for case in cases:
            if not case["gold"]:
                parser.error("Each answerable case requires at least one gold citation.")
            for citation in case["gold"]:
                if conn.execute("SELECT count(*) FROM evidence WHERE citation=?", (citation,)).fetchone()[0] != 1:
                    parser.error(f"Gold citation does not uniquely resolve: {citation}")
    for number, case in enumerate(cases, 1):
        start = perf_counter()
        answer = service.run(case["question"], mode="deep")
        with open_store(service.store_path) as conn:
            row = score_case(case, answer, perf_counter() - start, conn)
        row["case"] = number
        rows_by_split.setdefault(case["split"], []).append(row)
    for split, rows in rows_by_split.items():
        results["by_split"][split] = {**_summary(rows), "cases": rows}

    if args.split in {"all", "holdout"}:
        abstentions = []
        for question in UNANSWERABLE:
            answer = service.run(question, mode="deep")
            abstentions.append({
                "status": answer["status"],
                "abstained": answer["status"] == "insufficient" and not answer.get("claims"),
            })
        results["unanswerable"] = {
            "cases": len(abstentions),
            "abstention_rate": mean(row["abstained"] for row in abstentions) if abstentions else 0,
            "results": abstentions,
        }
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        _write_report(output, results)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
