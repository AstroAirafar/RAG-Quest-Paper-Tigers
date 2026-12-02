"""Read-only structured tools for normalized source rows and physical log events."""

import json
import os
from pathlib import Path

from .catalog import schema
from .engine import query
from .language import UnsupportedQuestion, text_to_sql

__all__ = ["schema", "query", "text_to_sql", "UnsupportedQuestion"]


def register(actions):
    for name, label in (("schema", "Discover SQL and log relations with keys and types"),
                        ("sql", "Execute a bounded read-only query with row lineage"),
                        ("log-query", "Query structured logs and join to enterprise records"),
                        ("text-to-sql", "Translate a question and execute the validated SQL")):
        cmd = actions.add_parser(name, help=label)
        cmd.add_argument("--store", type=Path, default=os.getenv("NEXUSTRACE_STORE", "data/indexes/evidence.sqlite3"))
        if name in {"sql","log-query"}:
            cmd.add_argument("statement")
            cmd.add_argument("--params", default="[]", help="JSON array for positional ? placeholders")
        if name == "text-to-sql":
            cmd.add_argument("question")
            cmd.add_argument("--provider", choices=("local","openai","anthropic","gemini"))
            cmd.add_argument("--model")
        if name != "schema":
            cmd.add_argument("--limit", type=int, default=100)
        cmd.set_defaults(phase2_handler=run)


def run(args):
    if args.command == "schema":
        return schema(args.store)
    if args.command == "text-to-sql":
        from ..providers import configured
        from ..qa import make_planner
        provider = configured(args.provider, args.model)
        return text_to_sql(args.store, args.question, limit=args.limit, planner=make_planner(provider) if provider else None)
    return query(args.store, args.statement, json.loads(args.params), limit=args.limit)
