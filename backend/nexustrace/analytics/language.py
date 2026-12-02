"""Schema-grounded local question grammar, with an optional hosted SQL planner."""

import re

from .catalog import quote, schema
from .engine import query


class UnsupportedQuestion(ValueError):
    pass


def _name(value):
    return " ".join(value.casefold().replace("_", " ").split())


def _table(tables, words):
    phrase = _name(words)
    for name, meta in tables.items():
        plural = _name(name)
        singular = plural[:-3] + "y" if plural.endswith("ies") else plural.removesuffix("s")
        if phrase in {plural, singular}:
            return meta
    raise UnsupportedQuestion(f"Unknown or ambiguous table phrase: {words}")


def _column(table, words):
    matches = [name for name in table["columns"] if _name(name) == _name(words)]
    if len(matches) != 1:
        raise UnsupportedQuestion(f"Unknown field {words!r} for {table['name']}")
    return matches[0]


def local_plan(question, info):
    text = question.strip().rstrip("?.").strip()
    tables = info["tables"]
    owner = re.fullmatch(r"who (leads|led|approved|owns) (?:the )?([\w ]+?) ([\w-]+)", text, re.I)
    if owner:
        table = _table(tables, owner[2])
        field = {"leads": "lead_emp_id", "led": "lead_emp_id", "approved": "approved_by", "owns": "owner_id"}[owner[1].lower()]
        fks = [fk for fk in table["foreign_keys"] if fk["from"] == field]
        if len(fks) != 1 or len(table["primary_key"]) != 1:
            raise UnsupportedQuestion("The schema does not declare that relationship.")
        fk = fks[0]
        target = tables[fk["table"].casefold()]
        label = _column(target, "name")
        sql = (f"SELECT a.{quote(table['primary_key'][0])}, a.{quote(field)}, b.{quote(label)} "
               f"FROM {quote(table['name'])} a JOIN {quote(target['name'])} b ON a.{quote(field)}=b.{quote(fk['to'])} "
               f"WHERE a.{quote(table['primary_key'][0])}=?")
        return {"sql": sql, "params": [owner[3]]}
    predicate = ""
    params = []
    parts = re.split(r"\s+(?:where|with)\s+", text, maxsplit=1, flags=re.I)
    base = parts[0]
    count = re.fullmatch(r"(?:how many|count(?: the)?) ([\w ]+?)(?: are there| are recorded| exist)?", base, re.I)
    summary = re.fullmatch(r"(?:(?:what is|calculate|compute) (?:the )?)?(total|sum|average|minimum|maximum) "
                           r"([\w ]+?) (?:for|of|in) (?:the )?([\w ]+)", base, re.I)
    field = re.fullmatch(r"what is (?:the )?([\w ]+?) (?:for|of) (?:the )?([\w ]+?) ([\w-]+)", base, re.I)
    if count:
        table = _table(tables, count[1])
        expression = "COUNT(*) AS row_count"
    elif summary:
        table = _table(tables, summary[3])
        column = _column(table, summary[2])
        op = {"total":"SUM","sum":"SUM","average":"AVG","minimum":"MIN","maximum":"MAX"}[summary[1].lower()]
        if column.endswith("_inr"):
            if op == "SUM":
                expression = f"INR_SUM({quote(column)}) AS total_inr"
            else:
                # Money stays in integer paise. A mean is a ratio with exact operands.
                if op == "AVG":
                    expression = f"SUM(INR_PAISE({quote(column)})) AS total_paise, COUNT({quote(column)}) AS divisor"
                else:
                    expression = f"{op}(INR_PAISE({quote(column)})) AS {op.lower()}_paise"
        elif table["columns"][column].upper() in {"REAL","INTEGER","NUMERIC"}:
            expression = f"{op}({quote(column)}) AS result"
        else:
            raise UnsupportedQuestion("This calculation requires a numeric field with a known type.")
    elif field:
        table = _table(tables, field[2])
        column = _column(table, field[1])
        if len(table["primary_key"]) != 1:
            raise UnsupportedQuestion("This lookup requires a single-column primary key.")
        expression = quote(column)
        predicate = f" WHERE {quote(table['primary_key'][0])}=?"
        params = [field[3]]
    else:
        raise UnsupportedQuestion("Use a count, numeric summary, named field lookup or declared owner/lead/approver "
                                  "question, or supply SQL or a configured model for a broader question.")
    if len(parts) == 2:
        condition = re.fullmatch(r"([\w ]+?)\s*(>=|<=|!=|=|>|<|\bis\b)\s*(.+)", parts[1], re.I)
        if not condition or predicate or re.search(r"\s(?:and|or)\s", condition[3], re.I):
            raise UnsupportedQuestion("The local question grammar accepts one field comparison.")
        column = _column(table, condition[1])
        operator = "=" if condition[2].lower() == "is" else condition[2]
        value = condition[3].strip()
        if value.startswith(('"', "'")) and value.endswith(value[0]):
            value = value[1:-1]
        if operator not in {"=","!="} and table["columns"][column] == "TEXT" and column.endswith("_inr"):
            raise UnsupportedQuestion("Use INR_PAISE in SQL for a currency range comparison.")
        if operator in {"=", "!="} and table["columns"][column].upper() == "TEXT" and not column.endswith("_inr"):
            predicate = f" WHERE LOWER({quote(column)}) {operator} LOWER(?)"
        else:
            predicate = f" WHERE {quote(column)} {operator} ?"
        params = [value]
    return {"sql": f"SELECT {expression} FROM {quote(table['name'])}{predicate}", "params": params}


def text_to_sql(store_path, question, *, planner=None, limit=100):
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 2000:
        raise ValueError("Question must contain 1–2000 characters.")
    info = schema(store_path)
    plan = (planner or local_plan)(question, info)
    result = query(store_path, plan["sql"], plan["params"], limit=limit)
    if result["content_sha256"] != info["content_sha256"] or result["dataset_revision"] != info["dataset_revision"]:
        raise ValueError("Snapshot changed between schema discovery and execution.")
    return {**result, "question": question, "planner": "hosted" if planner else "local-schema-grammar"}
