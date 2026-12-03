"""Scoped payment-event aggregates with a gateway-to-ledger reconciliation."""

import calendar
from datetime import date
import json
import re
import time

from .engine import query
from .. import store


_EVENTS = {
    "chargeback reversal": "CHARGEBACK_REVERSAL",
    "payment capture": "PAYMENT_CAPTURED",
    "refund initiation": "REFUND_INIT",
}
_MONTHS = {name.casefold(): index for index, name in enumerate(calendar.month_name) if name}
_WHEN = re.compile(r"\b(" + "|".join(_MONTHS) + r")\s+(20\d{2})\b", re.I)
_TOTAL = re.compile(r"\b(?:total|sum|aggregate|combined|how much|how many|count)\b", re.I)
_MONEY_TOTAL = re.compile(r"\b(?:amount|principal|money|paid|exposure|cost|loss|value|value of|revenue)\b", re.I)
_REPORTED = re.compile(r"\b(?:report(?:ed|s)?|according to|quoted|described|said)\b", re.I)


def requests_total(text):
    return bool(_TOTAL.search(text) or re.search(r"\b(?:financial|monetary) exposure\b", text, re.I))


def attributed_total(text):
    return bool(_REPORTED.search(text))


def plan(question):
    from ..retrieval.coverage import clauses

    if not requests_total(question) or attributed_total(question) or len(clauses(question)) != 1:
        return None
    text = question.casefold().strip(" ?.!").replace("gateway-recorded", "gateway recorded")
    event = next(((name, code) for name, code in _EVENTS.items()
                  if re.search(rf"\b{name}s?\b", text)), None)
    if event is None:
        return None
    name, code = event
    statuses = re.findall(r"\b(?:failed|successful|succeeded)\b", text)
    if len(set(statuses)) > 1 or re.search(r"\b(?:net|lost|loss|unrecovered|outstanding|realized|unsettled)\b", text):
        return None
    status = "FAILED" if "failed" in statuses else "SUCCESS" if statuses else None
    month = _WHEN.search(text)
    errors = re.findall(r"\bpg_err_\d+\b", text)
    if len(set(errors)) > 1:
        return None
    remaining = re.sub(rf"\b{name}s?\b", " ", text)
    remaining = re.sub(_WHEN, " ", remaining)
    remaining = re.sub(r"\b(?:pg_err_\d+|mwi_gems|gems)\b", " ", remaining)
    words = set(re.findall(r"[\w-]+", remaining))
    if words - set("what was is were the a an total sum aggregate combined amount principal financial monetary "
                   "money exposure cost value how much many count number of for from in during all across "
                   "recorded gateway payment events event failed successful succeeded disputes transactions "
                   "transaction with error code due to associated and calculate compute gross disputed".split()):
        return None
    conditions = ["g.event_type=?"]
    params = [code]
    if status:
        conditions.append("g.status=?")
        params.append(status)
    if errors:
        conditions.append("g.error_code=?")
        params.append(errors[0].upper())
    if re.search(r"\b(?:mwi_gems|gems)\b", text):
        # A missing ledger row could belong to this item type. Include it so the aggregate becomes partial.
        conditions.append("(t.item_type=? OR t.txn_id IS NULL OR t.item_type IS NULL)")
        params.append("MWI_GEMS")
        item_type = "MWI_GEMS"
    else:
        item_type = None
    bounds = None
    if month:
        year, number = int(month[2]), _MONTHS[month[1].casefold()]
        first = date(year, number, 1)
        following = date(year + (number == 12), number % 12 + 1, 1)
        conditions.append("g.event_utc>=? AND g.event_utc<?")
        bounds = [first.isoformat(), following.isoformat()]
        params.extend(bounds)
    description = f"{status.lower() + ' ' if status else ''}{name}"
    if month:
        description += f" in {calendar.month_name[number]} {year} UTC"
    count_only = bool(re.search(r"\b(?:how many|count|number of)\b", text)) and not _MONEY_TOTAL.search(text)
    return {"conditions": conditions, "params": params, "description": description, "count_only": count_only,
            "status": status, "event": code, "item_type": item_type, "bounds": bounds,
            "compare_ledger": code == "CHARGEBACK_REVERSAL" and status == "FAILED" and "gateway" not in words and not errors}


def _ledger_scope(store_path, spec, timeout):
    conditions = ["status=?"]
    params = ["FAILED_REVERSAL"]
    if spec["bounds"]:
        conditions.append("created_at>=? AND created_at<?")
        params.extend(spec["bounds"])
    if spec["item_type"]:
        conditions.append("item_type=?")
        params.append(spec["item_type"])
    sql = ("SELECT txn_id,created_at,item_type,INR_PAISE(amount_inr) AS recorded_principal_paise "
           "FROM transactions WHERE " + " AND ".join(conditions) + " ORDER BY txn_id")
    result = query(store_path, sql, params, limit=500, timeout=timeout)
    result["grain"] = {"deduplicate_by": "declared transaction primary key", "scope": "ledger rows labelled FAILED_REVERSAL",
                       "date_basis": "ledger creation timestamp", "units": "integer paise"}
    return result


def aggregate(store_path, manifest, question, mode, spec, *, tool_budget, time_budget, evidence_budget):
    from ..investigation import Investigator, _rupees

    start = time.monotonic()
    deadline = start + time_budget
    sql = '''SELECT g.txn_id, COUNT(*) AS events, COUNT(g.amount_inr) AS amounts,
        MIN(INR_PAISE(g.amount_inr)) AS min_paise, MAX(INR_PAISE(g.amount_inr)) AS max_paise,
        t.item_type, t.status AS ledger_status, INR_PAISE(t.amount_inr) AS ledger_paise,
        MIN(g.event_utc) AS first_event_utc, MAX(g.event_utc) AS last_event_utc
        FROM log_payment_gateway g LEFT JOIN transactions t ON g.txn_id=t.txn_id
        WHERE ''' + " AND ".join(spec["conditions"]) + '''
        GROUP BY g.txn_id,t.item_type,t.status,t.amount_inr ORDER BY g.txn_id'''
    calc = query(store_path, sql, spec["params"], limit=500, timeout=min(5, time_budget))
    revision = manifest["dataset_revision"]
    remaining = min(5, deadline - time.monotonic())
    ledger = (_ledger_scope(store_path, spec, remaining)
              if spec["compare_ledger"] and tool_budget >= 2 and remaining > 0 else None)
    calculations = [calc, *([ledger] if ledger is not None else [])]
    if any(item["content_sha256"] != manifest["content_sha256"] or item["dataset_revision"] != revision
           for item in calculations):
        raise ValueError("The payment calculation crossed evidence snapshots. Retry the investigation.")
    calc["grain"] = {"deduplicate_by": "gateway transaction ID", "scope": spec["description"],
                     "units": "integer paise", "amount_basis": "matched gateway principal and transaction ledger"}
    observed = [row["values"] for row in calc["rows"]]
    seen = set()
    invalid_ids = []
    total = 0
    issues = []
    contradictions = []
    for row in calc["rows"]:
        values = row["values"]
        txn = values["txn_id"]
        if not txn or txn in seen:
            issues.append("A matched event has a missing or ambiguous transaction ID.")
            continue
        seen.add(txn)
        if spec["count_only"]:
            continue
        amounts = [values[key] for key in ("min_paise", "max_paise", "ledger_paise")]
        if len({amount for amount in amounts if amount is not None}) > 1:
            contradictions.append({"identifier": txn, "amounts_paise": sorted({a for a in amounts if a is not None}),
                                   "evidence_ids": row["evidence_ids"], "status": "source_values_conflict"})
        if (None in amounts or len(set(amounts)) != 1 or values["events"] != values["amounts"]
                or (spec["event"] == "CHARGEBACK_REVERSAL" and spec["status"] == "FAILED"
                    and values["ledger_status"] != "FAILED_REVERSAL")):
            invalid_ids.append(txn)
            continue
        total += amounts[0]
    if invalid_ids:
        issues.append(f"Unable to reconcile gateway and ledger amounts or status for {', '.join(invalid_ids)}.")
    if calc["truncated"]:
        issues.append("The result exceeded the transaction budget. Narrow the date or error-code scope.")
    if not observed:
        issues.append("No matching events were found in the indexed gateway export.")
    with store.open_store(store_path) as conn:
        if store.manifest_for(conn) != manifest:
            raise ValueError("The payment calculation crossed evidence snapshots. Retry the investigation.")
        rows = conn.execute("SELECT * FROM evidence WHERE evidence_id IN (SELECT value FROM json_each(?)) ORDER BY id",
                            (json.dumps([item["evidence_id"] for item in calc["sources"][:evidence_budget]]),))
        evidence = [{**dict(row), "locator": json.loads(row["locator"]), "metadata": json.loads(row["metadata"]),
                     "passage": row["text"]} for row in rows]
        first, last = conn.execute("SELECT min(timestamp_utc), max(timestamp_utc) FROM evidence "
                                   "WHERE source_type='log' AND source_path=?",
                                   ("logs/payment_gateway.csv",)).fetchone()
    complete = not issues
    noun = "transaction" if len(seen) == 1 else "transactions"
    if complete and spec["count_only"]:
        primary = f"{len(seen)} distinct {noun} had a recorded {spec['description']} event."
    elif complete:
        primary = (f"Gateway-recorded disputed principal was {_rupees(total)} across {len(seen)} distinct {noun}"
                   f" with a recorded {spec['description']} event.")
        if spec["event"] != "CHARGEBACK_REVERSAL":
            primary = primary.replace("disputed principal", "transaction principal")
    else:
        primary = "The available rows do not establish a complete total for this scope."
    ids = [source["evidence_id"] for source in calc["sources"]]
    citations = [source["citation"] for source in calc["sources"]]
    claims = [{"text": primary, "evidence_ids": ids, "citations": citations,
               "verification": "deterministic_integer_paise_and_row_lineage"}] if complete else []
    if spec["compare_ledger"] and ledger is None:
        issues.append("The investigation budget did not allow a separate ledger-wide comparison.")
    scope_note = (f"Gateway export observation window (UTC): {first} through {last}." if first and last
                  else "The gateway export's UTC observation window is unavailable.")
    if spec["event"] == "CHARGEBACK_REVERSAL":
        scope_note += " Disputed principal describes the underlying transaction amounts. Subsequent recovery and realized loss are unresolved."
    earliest = min((row["first_event_utc"] for row in observed if row["first_event_utc"]), default=None)
    latest = max((row["last_event_utc"] for row in observed if row["last_event_utc"]), default=None)
    summary = {"transaction_count": len(seen), "event_count": sum(row["events"] for row in observed),
               "total_paise": total if complete and not spec["count_only"] else None,
               "first_event_utc": earliest, "last_event_utc": latest, "basis": calc["grain"]["amount_basis"]}
    if ledger is not None:
        ledger_rows = [row["values"] for row in ledger["rows"]]
        ledger_keys = {row["txn_id"] for row in ledger_rows if row["txn_id"]}
        principals = [row["recorded_principal_paise"] for row in ledger_rows]
        if ledger["truncated"] or len(ledger_keys) != len(ledger_rows) or None in principals:
            issues.append("The selected ledger principal cannot be totaled completely from the returned rows.")
        elif ledger_rows:
            ledger_total = sum(principals)
            ledger_only = len(ledger_keys - seen)
            summary.update(ledger_transaction_count=len(ledger_keys), ledger_total_paise=ledger_total,
                           ledger_only_count=ledger_only)
            scope = " using the ledger creation date for the requested month" if spec["bounds"] else ""
            text = (f"The transaction ledger labels {len(ledger_keys)} transactions as failed reversals{scope}. "
                    f"Their recorded principal totals {_rupees(ledger_total)}. "
                    f"{ledger_only} lack a matching failed reversal event in the selected gateway rows.")
            claims.append({"text": text, "evidence_ids": [item["evidence_id"] for item in ledger["sources"]],
                           "citations": [item["citation"] for item in ledger["sources"]],
                           "verification": "deterministic_integer_paise_and_row_lineage"})
            if ledger_only or seen - ledger_keys:
                issues.append("The gateway and ledger populations differ. The full disputed exposure and final recovery cannot be established across both scopes.")
    answer = "\n".join([*(item["text"] + " " + " ".join(item["citations"]) for item in claims), scope_note,
                         *(issues if claims else [primary, *issues])])
    status = "answered" if complete and not issues else "partial" if observed or claims else "insufficient"
    return {"question": question, "mode": mode, "status": status, "dataset_revision": revision, "provider_used": "local",
            "primary_answer": primary, "answer": answer,
            "classification": {"domains": ["finance"], "components": [question]},
            "component_coverage": [{"component": question, "claim_supported": complete and not issues,
                                    "evidence_ids": list(dict.fromkeys(eid for claim in claims for eid in claim["evidence_ids"]))}],
            "verification": {"verified_claims": len(claims), "rejected_claims": []}, "claims": claims,
            "evidence": [Investigator._public_evidence(row) for row in evidence], "calculations": calculations,
            "aggregate": summary, "timeline": Investigator._timeline(evidence), "contradictions": contradictions,
            "unresolved": list(dict.fromkeys(issues)), "limitations": [scope_note], "tool_calls": len(calculations), "iterations": 1,
            "stop_reason": "deterministic_calculation", "elapsed_seconds": round(time.monotonic() - start, 3)}
