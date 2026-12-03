"""Offline audit, ingestion and evidence retrieval commands."""

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import NamedTemporaryFile

from . import __version__, pipeline, store
from .sources import protect_raw


def _parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(prog="nexustrace", description="NexusTrace evidence CLI")
    cli.add_argument("--version", action="version", version=__version__)
    actions = cli.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("audit", "Scan every source, validate records and export inventory and schema"),
        ("ingest", "Rebuild and validate the searchable evidence snapshot"),
        ("search", "Search for literal words or identifiers with FTS5/BM25"),
        ("lookup", "Look up a complete, case-sensitive identifier"),
        ("inspect", "Open the original evidence for an evidence ID"),
    ):
        cmd = actions.add_parser(name, help=help_text)
        if name in {"audit", "ingest", "inspect"}:
            cmd.add_argument("--dataset", type=Path, default=os.getenv("NEXUSTRACE_DATASET", "data/raw/mwi_dataset"))
        if name != "audit":
            cmd.add_argument("--store", type=Path, default=os.getenv("NEXUSTRACE_STORE", "data/indexes/evidence.sqlite3"))
        if name in {"audit", "ingest"}:
            cmd.add_argument("--reports", type=Path, default=os.getenv("NEXUSTRACE_REPORTS", "data/processed"))
        if name in {"search", "lookup"}:
            cmd.add_argument("query")
            cmd.add_argument("--limit", type=int, default=10)
            cmd.add_argument("--offset", type=int, default=0)
        if name == "inspect":
            cmd.add_argument("evidence_id")
    from . import analytics, api, graph, investigation, qa
    from .retrieval import cli as retrieval_cli
    for module in (analytics, graph, qa, investigation, api, retrieval_cli):
        module.register(actions)
    return cli


def _write(path: Path, value: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                dir=path.parent, delete=False) as file:
            stage = Path(file.name)
            json.dump(value, file, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
            file.write("\n")
        stage.replace(path)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


def _build(args) -> tuple[dict, int]:
    audit = args.command == "audit"
    report_path = args.reports / ("audit.json" if audit else "ingestion-manifest.json")
    schema_path = args.reports / "data-dictionary.json"
    rejected_path = args.reports / "rejected-ingestion.json"
    for target in (report_path, schema_path, rejected_path):
        protect_raw(args.dataset, target)
        if not audit and args.store.resolve() == target.resolve():
            raise ValueError("The evidence store and report files require different paths.")
    try:
        report = pipeline.analyze(args.dataset) if audit else pipeline.ingest(args.dataset, args.store)
    except pipeline.Rejected as exc:
        report = exc.report
        report_path = rejected_path
    _write(report_path, report)
    if audit or report["valid"]:
        _write(schema_path, {"dataset_revision": report["dataset_revision"], "databases": report["databases"]})
    summary = {k: report[k] for k in ("valid", "dataset_revision", "totals", "evidence_by_type")}
    summary["report"] = str(report_path)
    if not report["valid"]:
        summary["issues"] = report["issues"] + [
            {"path": f["path"], "issue_count": len(f["issues"]), "first_issue": f["issues"][0]}
            for f in report["files"] if f["issues"]]
    return summary, 0 if report["valid"] else 1


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        code = 0
        if hasattr(args, "phase2_handler"):
            result = args.phase2_handler(args)
        elif args.command in {"audit", "ingest"}:
            result, code = _build(args)
        else:
            with store.open_store(args.store) as conn:
                if args.command == "inspect":
                    result = pipeline.inspect(args.dataset, conn, args.evidence_id)
                else:
                    query = store.lookup if args.command == "lookup" else store.search
                    result = query(conn, args.query, args.limit, args.offset)
        print(json.dumps(result, ensure_ascii=not sys.stdout.isatty(), indent=2, allow_nan=False))
        return code
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"nexustrace: {exc}", file=sys.stderr)
        return 1
