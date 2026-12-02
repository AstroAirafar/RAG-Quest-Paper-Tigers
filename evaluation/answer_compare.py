"""Measure local answer status and gold-citation coverage without storing answer text."""

import json
from pathlib import Path
from statistics import mean
from time import perf_counter

from backend.nexustrace.qa import ask
from backend.nexustrace.store import manifest_for, open_store


UNANSWERABLE = (
    "What was the population of Atlantis on Mars?",
    "What was the ambient air temperature in Paris on 2026-03-01?",
    "What is the current bank account number for Atlantis?",
)


def score_case(case, result):
    expected = set(case["gold"])
    observed = {citation for claim in result.get("claims", []) for citation in claim.get("citations", [])}
    complete = result["status"] == "answered" and not result.get("missing")
    return {
        "status": result["status"],
        "answer_complete": complete,
        "gold_citations_found": len(expected & observed),
        "gold_citations_total": len(expected),
        "gold_citations_complete": expected <= observed,
        "complete_with_gold": complete and expected <= observed,
    }


def _summary(rows):
    return {
        "cases": len(rows),
        "answer_complete_rate": mean(row["answer_complete"] for row in rows) if rows else 0,
        "complete_with_gold_rate": mean(row["complete_with_gold"] for row in rows) if rows else 0,
        "gold_citation_recall": (sum(row["gold_citations_found"] for row in rows) /
                                 sum(row["gold_citations_total"] for row in rows)) if rows else 0,
    }


def main():
    cases = json.loads(Path(__file__).with_name("questions.json").read_text(encoding="utf-8"))
    cases = [case for case in cases if case["split"] in {"holdout", "official"}]
    store_path = Path("data/indexes/evidence.sqlite3")
    index_path = Path("data/indexes/semantic.sqlite3")
    model_dir = Path("data/indexes/models")
    graph_path = Path("data/graph/entities.sqlite3")
    results = {"by_split": {}, "unanswerable": {}}
    rows_by_split = {}
    with open_store(store_path) as conn:
        results["dataset_revision"] = manifest_for(conn)["dataset_revision"]
    for case in cases:
        start = perf_counter()
        answer = ask(store_path, case["question"], index_path=index_path, model_dir=model_dir,
                     graph_path=graph_path, provider=None)
        row = score_case(case, answer)
        row["seconds"] = round(perf_counter() - start, 4)
        rows_by_split.setdefault(case["split"], []).append(row)
    for split, rows in rows_by_split.items():
        results["by_split"][split] = {**_summary(rows), "cases": rows}
    abstentions = []
    for question in UNANSWERABLE:
        answer = ask(store_path, question, index_path=index_path, model_dir=model_dir,
                     graph_path=graph_path, provider=None)
        abstentions.append({"status": answer["status"], "abstained": answer["status"] == "insufficient"
                            and not answer.get("claims")})
    results["unanswerable"] = {
        "cases": len(abstentions),
        "abstention_rate": mean(row["abstained"] for row in abstentions),
        "results": abstentions,
    }
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
