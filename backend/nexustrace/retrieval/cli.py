import os
from pathlib import Path

from . import DEFAULT_INDEX, DEFAULT_MODELS, Filters, build_index, retrieve
from .search import DEFAULT_RERANK_COUNT, DEFAULT_RRF_K


def register(subparsers):
    for name, help_text in (("index-dense", "Build the pinned local dense index"),
                            ("retrieve", "Rank evidence using lexical, exact, dense or hybrid retrieval")):
        cmd = subparsers.add_parser(name, help=help_text)
        cmd.set_defaults(phase2_handler=run)
        cmd.add_argument("--store", type=Path, default=os.getenv("NEXUSTRACE_STORE", "data/indexes/evidence.sqlite3"))
        cmd.add_argument("--index", type=Path, default=DEFAULT_INDEX)
        cmd.add_argument("--model-dir", type=Path, default=DEFAULT_MODELS)
        if name == "retrieve":
            cmd.add_argument("query")
            cmd.add_argument("--mode", choices=["bm25", "exact", "dense", "hybrid"], default="hybrid")
            cmd.add_argument("--limit", type=int, default=10)
            cmd.add_argument("--offset", type=int, default=0, help="Exact results offset")
            cmd.add_argument("--source-type")
            cmd.add_argument("--source-path")
            cmd.add_argument("--start-utc")
            cmd.add_argument("--end-utc")
            cmd.add_argument("--identifier")
            cmd.add_argument("--thread-context", action="store_true")
            cmd.add_argument("--no-rerank", action="store_true")
            cmd.add_argument("--candidates", type=int, default=30)
            cmd.add_argument("--rerank-count", type=int, default=DEFAULT_RERANK_COUNT)
            cmd.add_argument("--rrf-k", type=int, default=DEFAULT_RRF_K)


def run(args):
    if args.command == "index-dense":
        return build_index(args.store, index_path=args.index, model_dir=args.model_dir)
    filters = Filters(args.source_type, args.source_path, args.start_utc, args.end_utc, args.identifier)
    return retrieve(args.store, args.query, index_path=args.index, model_dir=args.model_dir, mode=args.mode,
                    limit=args.limit, filters=filters, thread_context=args.thread_context, rerank=not args.no_rerank,
                    candidates=args.candidates, rerank_count=args.rerank_count, rrf_k=args.rrf_k, offset=args.offset)
