"""Validate and execute one bounded SELECT with source-row lineage."""

import json
import math
from pathlib import Path
import re
import sqlite3
import time

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from ..store import open_store
from .catalog import catalog, materialize


_NODES = set("""
    select from table identifier tablealias alias column star join where and or not eq neq gt gte lt lte
    is null boolean literal placeholder paren in between like add sub mul div neg
    group having order ordered limit offset with cte distinct count sum avg min max
    cast datatype round abs lower upper length coalesce case if anonymous substring
""".split())
_MONEY = {"inr_sum", "inr_sum_by", "inr_paise"}
_FUNCTIONS = {"count", "sum", "avg", "min", "max", "round", "abs", "lower", "upper",
              "length", "coalesce", "like", "substr", "substring", "__nx_row", "__nx_group", *_MONEY}
_MAX_REFS = 60_000


def _parse(sql):
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 8192:
        raise ValueError("SQL must contain 1–8192 characters")
    try:
        statements = sqlglot.parse(sql, read="sqlite")
    except (SqlglotError, RecursionError) as exc:
        raise ValueError("Invalid SQLite SELECT syntax") from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise ValueError("One read-only SELECT or non-recursive WITH … SELECT is required")
    tree = statements[0]
    nodes = list(tree.walk())
    if len(nodes) > 500:
        raise ValueError("SQL exceeds the expression complexity limit")
    for node in nodes:
        if node.key not in _NODES:
            raise ValueError(f"Unsupported SQL construct for a citable query: {node.key}")
        if isinstance(node, exp.Identifier) and node.name.lower().startswith("__nx_"):
            raise ValueError("Reserved internal identifier")
        if isinstance(node, exp.Anonymous) and node.name.lower() not in _MONEY:
            raise ValueError(f"Unsupported function: {node.name}")
        if isinstance(node, exp.Select) and node is not tree and not isinstance(node.parent, exp.CTE):
            raise ValueError("Use a named non-recursive CTE for a derived relation")
        if isinstance(node, (exp.Table, exp.Column)) and (node.db or node.catalog):
            raise ValueError("Database-qualified names are unavailable")
        if isinstance(node, exp.Placeholder) and node.this is not None:
            raise ValueError("Use positional ? parameters")
        if isinstance(node, exp.TableAlias) and node.columns:
            raise ValueError("Alias output columns in the SELECT list")
        if isinstance(node, (exp.Min, exp.Max)) and node.expressions:
            raise ValueError("MIN and MAX take one aggregate argument")
    return tree


def _is_aggregate(node):
    return (isinstance(node, exp.AggFunc)
            or isinstance(node, exp.Anonymous) and node.name.lower() in {"inr_sum", "inr_sum_by"})


def _check_groups(block, projections):
    groups = block.args.get("group")
    keys = set()
    aliases = {p.alias.casefold(): p.this for p in projections if p.alias}
    for group in groups.expressions if groups else ():
        if isinstance(group, exp.Literal) and group.is_int and 1 <= int(group.this) <= len(projections):
            group = projections[int(group.this) - 1].unalias()
        elif isinstance(group, exp.Column) and not group.table and group.name.casefold() in aliases:
            group = aliases[group.name.casefold()]
        keys.add(group)
    for projection in projections:
        # A projection can compute on grouped expressions or on aggregate
        # results. SQLite's permissive "bare column" rule picks an arbitrary row.
        for node in projection.walk(prune=lambda n: n in keys or _is_aggregate(n)):
            if isinstance(node, exp.Column) and node not in keys:
                raise ValueError("Ungrouped column in aggregate output; group or aggregate it explicitly")


def _instrument_block(block, relations, used):
    if block.args.get("distinct"):
        raise ValueError("Use GROUP BY to retain all sources for distinct output rows")
    from_clause = block.args.get("from")
    if from_clause is None:
        raise ValueError("Select from a discovered source table")
    joins = block.args.get("joins", [])
    if len(joins) > 3:
        raise ValueError("At most three joins are supported per SELECT")
    for join in joins:
        if (join.method or join.side not in {"", "LEFT"} or join.kind not in {"", "INNER", "OUTER"}
                or not (join.args.get("on") or join.args.get("using"))):
            raise ValueError("Joins require an explicit INNER/LEFT ON or USING condition")
    aliases = {}
    for table in [from_clause.this, *(j.this for j in joins)]:
        if not isinstance(table, exp.Table) or not isinstance(table.this, exp.Identifier):
            raise ValueError("A named source table or CTE is required")
        key = table.name.casefold()
        if key not in relations:
            raise ValueError(f"Unknown analytics table: {table.name}")
        alias = table.alias_or_name
        if alias.casefold() in {a.casefold() for a in aliases}:
            raise ValueError("Give each joined table a unique alias")
        aliases[alias] = relations[key]["columns"]
        if "source_type" in relations[key]:
            used.add(key)
    # Expand user stars before appending the private lineage column.
    expanded = []
    for projection in block.expressions:
        if projection.is_star:
            if len(aliases) > 1 and (not isinstance(projection, exp.Column) or not projection.table):
                raise ValueError("Qualify star projections in a join")
            alias = projection.table if isinstance(projection, exp.Column) else next(iter(aliases))
            alias = next((a for a in aliases if a.casefold() == alias.casefold()), None)
            if alias is None:
                raise ValueError("Unknown qualifier on star projection")
            expanded.extend(exp.column(c, table=alias, quoted=True) for c in aliases[alias])
        else:
            expanded.append(projection)
    names = [p.output_name or p.sql(dialect="sqlite") for p in expanded]
    if not names or len(names) > 100 or len(set(n.casefold() for n in names)) != len(names):
        raise ValueError("Select at most 100 uniquely named columns, using aliases where needed")
    group = bool(block.args.get("group")) or any(_is_aggregate(n) for n in block.walk())
    if group:
        _check_groups(block, expanded)
    refs = [exp.column("__nx_refs", table=alias, quoted=True) for alias in aliases]
    lineage = exp.Anonymous(this="__nx_group" if group else "__nx_row", expressions=refs)
    block.set("expressions", [*expanded, exp.alias_(lineage, "__nx_refs")])
    return names


def _compile(tree, tables):
    visible = dict(tables)
    used = set()
    with_clause = tree.args.pop("with", None)
    if with_clause:
        if with_clause.args.get("recursive") or len(with_clause.expressions) > 4:
            raise ValueError("Use at most four non-recursive CTEs")
        for cte in with_clause.expressions:
            name = cte.alias.casefold()
            if name in visible or not isinstance(cte.this, exp.Select) or cte.this.args.get("with"):
                raise ValueError("CTEs need unique names and a single SELECT")
            cols = _instrument_block(cte.this, visible, used)
            visible[name] = {"columns": cols}
    _instrument_block(tree, visible, used)
    if with_clause:
        tree.set("with", with_clause)
    return tree.sql(dialect="sqlite", comments=False), used


def _collect(refs, values):
    for value in values:
        if isinstance(value, int):
            refs.add(value)
        elif value:
            refs.update(map(int, value.split(",")))
    if len(refs) > _MAX_REFS:
        raise ValueError("Source scope exceeds the citation budget")


class _Scope:
    def __init__(self):
        self.refs = set()

    def step(self, *values):
        _collect(self.refs, values)

    def finalize(self):
        return ",".join(map(str, sorted(self.refs)))


def _row_scope(*values):
    scope = _Scope()
    scope.step(*values)
    return scope.finalize()


def _check_deadline(deadline):
    if time.monotonic() >= deadline:
        raise ValueError("Read-only analytics exceeded the time budget.")


def _paise(value):
    if value is None:
        return None
    match = re.fullmatch(r"([+-]?)(\d{1,16})(?:\.(\d{1,2})0*)?", str(value))
    if not match:
        raise ValueError("INR amounts must be finite rupees with at most two meaningful fractional digits")
    amount = int(match[2]) * 100 + int((match[3] or "").ljust(2, "0"))
    return -amount if match[1] == "-" else amount


class _Rupees:
    def __init__(self):
        self.total = None
        self.seen = {}

    def step(self, *values):
        amount = _paise(values[-1])
        if len(values) == 2:
            key = values[0]
            if key is None:
                raise ValueError("Missing deduplication key")
            if key in self.seen:
                if self.seen[key] != amount:
                    raise ValueError("Conflicting amounts for one transaction key")
                return
            self.seen[key] = amount
        if amount is not None:
            self.total = (self.total or 0) + amount

    def finalize(self):
        if self.total is None:
            return None
        whole, cents = divmod(abs(self.total), 100)
        return f"{'-' if self.total < 0 else ''}{whole}.{cents:02d}"


def _guard(conn, names, deadline):
    def authorize(action, first, second, database, source):
        allowed = (action == sqlite3.SQLITE_SELECT
                   or action == sqlite3.SQLITE_READ and database == "temp" and first.casefold() in names
                   or action == sqlite3.SQLITE_FUNCTION and second.lower() in _FUNCTIONS)
        return sqlite3.SQLITE_OK if allowed else sqlite3.SQLITE_DENY

    conn.create_function("__nx_row", -1, _row_scope)
    conn.create_aggregate("__nx_group", -1, _Scope)
    conn.create_function("inr_paise", 1, _paise)
    conn.create_aggregate("inr_sum", 1, _Rupees)
    conn.create_aggregate("inr_sum_by", 2, _Rupees)
    conn.execute("PRAGMA query_only=ON")
    conn.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2_000_000)
    conn.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 80)
    conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 128)
    conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
    conn.set_authorizer(authorize)


def query(store_path: Path, sql: str, params=(), *, limit: int = 100, timeout: float = 5.0):
    """Return named values, per-row source IDs and a deduplicated source register."""
    if not 1 <= limit <= 500 or not 0 < timeout <= 10:
        raise ValueError("Choose a row limit of 1–500 and timeout of at most 10 seconds")
    if (not isinstance(params, (tuple, list)) or len(params) > 128
            or any(v is not None and not isinstance(v, (int, float, str)) for v in params)
            or any(isinstance(v, str) and len(v) > 8192 for v in params)):
        raise ValueError("Supply up to 128 bounded scalar positional parameters")
    tree = _parse(sql)
    deadline = time.monotonic() + timeout
    with open_store(Path(store_path)) as conn:
        conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        info = catalog(conn)
        _check_deadline(deadline)
        statement, used = _compile(tree, info["tables"])
        conn.execute("PRAGMA temp_store=MEMORY")
        for name in sorted(used):
            _check_deadline(deadline)
            materialize(conn, info["tables"][name])
        _check_deadline(deadline)
        _guard(conn, used, deadline)
        try:
            cur = conn.execute(statement, tuple(params))
            columns = [d[0] for d in cur.description[:-1]]
            result = []
            total_bytes = 0
            for row in cur:
                _check_deadline(deadline)
                total_bytes += sum(len(v.encode("utf-8")) for v in row if isinstance(v, str))
                if total_bytes > 8_000_000:
                    raise ValueError("Result exceeds the byte budget. Narrow the projection or scope.")
                if any(isinstance(v, bytes) or isinstance(v, float) and not math.isfinite(v) for v in row):
                    raise ValueError("Result contains a non-JSON numeric or binary value")
                result.append(row)
                if len(result) > limit:
                    break
            cur.close()
        except (sqlite3.Error, OverflowError) as exc:
            raise ValueError(f"Read-only query failed: {exc}") from exc
        finally:
            conn.set_authorizer(None)
            conn.set_progress_handler(None, 0)
        rows, all_refs = [], set()
        for row in result[:limit]:
            refs = [int(v) for v in row[-1].split(",")] if row[-1] else []
            all_refs.update(refs)
            rows.append({"values": dict(zip(columns, row[:-1], strict=True)), "evidence_ids": refs})
        if len(all_refs) > _MAX_REFS:
            raise ValueError("Source scope exceeds the citation budget; narrow the query")
        # Only this trusted lookup may read the internal evidence table.
        register = {}
        for item in conn.execute("""
            SELECT id,evidence_id,citation,source_path,locator FROM main.evidence
            WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id
        """, (json.dumps(sorted(all_refs)),)):
            register[item["id"]] = {"evidence_id": item["evidence_id"], "citation": item["citation"],
                                    "source_path": item["source_path"], "locator": json.loads(item["locator"])}
        for row in rows:
            row["evidence_ids"] = [register[i]["evidence_id"] for i in row["evidence_ids"]]
        return {"sql": sql, "params": list(params), "dataset_revision": info["dataset_revision"],
                "content_sha256": info["content_sha256"], "columns": columns, "rows": rows,
                "row_count": len(rows), "truncated": len(result) > limit, "sources": list(register.values()),
                "provenance_scope": "All source rows in each returned row or aggregate group after joins and filters"}
