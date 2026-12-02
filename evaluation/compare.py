"""Evaluate retrieval on local relevance judgments, selecting parameters on development queries."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
from importlib.metadata import version
import json
import platform
from pathlib import Path
from statistics import mean, median
from tempfile import NamedTemporaryFile
from time import perf_counter

from backend.nexustrace.retrieval import retrieve
from backend.nexustrace.retrieval.models import ENCODER, RERANKER
from backend.nexustrace.store import manifest_for, open_store


RESULT_LIMIT = 20
CANDIDATES_PER_CHANNEL = 30


def _validate_output(path, store_path):
    output = Path(path).resolve()
    protected_roots = (Path("data/raw"), Path("data/indexes"), Path("data/graph"))
    if any(output.is_relative_to(root.resolve()) for root in protected_roots):
        raise ValueError("Evaluation output must be outside raw data and generated indexes.")
    store = Path(store_path).resolve()
    protected_files = {store, *(Path(str(store) + suffix) for suffix in ("-wal", "-shm", "-journal"))}
    if output in protected_files:
        raise ValueError("Evaluation output cannot replace the evidence store or its journal.")
    return output


def _write_report(path, results):
    stage = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                dir=path.parent, delete=False) as file:
            stage = Path(file.name)
            json.dump(results, file, indent=2)
            file.write("\n")
        stage.replace(path)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


CONFIGS = {
    "bm25": {"mode": "bm25"},
    "dense": {"mode": "dense"},
    "rrf": {"mode": "hybrid", "rerank": False, "rrf_k": 60, "rerank_count": 40},
    "rerank40": {"mode": "hybrid", "rerank": True, "rrf_k": 60, "rerank_count": 40},
    "rerank24": {"mode": "hybrid", "rerank": True, "rrf_k": 20, "rerank_count": 24},
}


def evaluate(store_path, cases, configurations):
    measurements = defaultdict(list)
    for name in configurations:
        for case in cases:
            start = perf_counter()
            hits = retrieve(store_path, case["question"], limit=RESULT_LIMIT,
                            candidates=CANDIDATES_PER_CHANNEL, **CONFIGS[name])
            elapsed = perf_counter() - start
            gold = set(case["gold"])
            ranks = [i for i, hit in enumerate(hits, 1) if hit["citation"] in gold]
            measurements[name].append({
                "question": case["question"], "gold_count": len(gold), "ranks": ranks,
                "recall_at_10": sum(rank <= 10 for rank in ranks) / len(gold),
                "recall_at_20": len(ranks) / len(gold), "rr_at_10": 1/min(ranks) if ranks and min(ranks)<=10 else 0,
                "seconds": round(elapsed, 4),
            })
    return {name: {"mean_recall_at_10": mean(r["recall_at_10"] for r in rows),
                   "mean_recall_at_20": mean(r["recall_at_20"] for r in rows),
                   "mrr_at_10": mean(r["rr_at_10"] for r in rows),
                   "median_seconds": median(r["seconds"] for r in rows), "cases": rows}
            for name, rows in measurements.items()}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--store", type=Path, default=Path("data/indexes/evidence.sqlite3"))
    cli.add_argument("--out", type=Path, default=Path("data/evaluation/retrieval.json"))
    args = cli.parse_args()
    args.out = _validate_output(args.out, args.store)
    cases = json.loads(Path(__file__).with_name("questions.json").read_text(encoding="utf-8"))
    with open_store(args.store) as conn:
        revision = manifest_for(conn)["dataset_revision"]
        for case in cases:
            for citation in case["gold"]:
                if conn.execute("SELECT count(*) FROM evidence WHERE citation=?", (citation,)).fetchone()[0] != 1:
                    raise ValueError(f"Gold citation does not uniquely resolve: {citation}")
    dev = evaluate(args.store, [c for c in cases if c["split"] == "dev"], CONFIGS)
    selected = max((k for k in CONFIGS if CONFIGS[k]["mode"] == "hybrid"),
                   key=lambda k: (dev[k]["mean_recall_at_10"], dev[k]["mrr_at_10"],
                                  dev[k]["mean_recall_at_20"], -dev[k]["median_seconds"]))
    results = {"dataset_revision": revision, "run_utc": datetime.now(timezone.utc).isoformat(),
               "runtime": {"python": platform.python_version(), "platform": platform.platform(),
                           "numpy": version("numpy"), "onnxruntime": version("onnxruntime"),
                           "tokenizers": version("tokenizers")},
               "models": {
                   model.name: {"repo": model.repo, "revision": model.revision,
                                "files": [{"path": path, "algorithm": algorithm, "digest": expected}
                                          for path, algorithm, expected in model.files]}
                   for model in (ENCODER, RERANKER)},
               "evaluation_settings": {"result_limit": RESULT_LIMIT,
                                       "candidates_per_channel": CANDIDATES_PER_CHANNEL,
                                       "timing_runs_per_case": 1},
               "configurations": CONFIGS, "selected": selected, "dev": dev}
    for split in ("holdout", "official"):
        results[split] = evaluate(args.store, [c for c in cases if c["split"] == split], [selected])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    _write_report(args.out, results)
    print(json.dumps({"selected": selected, "report": str(args.out), "metrics": {
        split: {k: {m:v for m,v in data.items() if m != "cases"} for k,data in results[split].items()}
        for split in ("dev", "holdout", "official")}}, indent=2))


if __name__ == "__main__":
    main()
