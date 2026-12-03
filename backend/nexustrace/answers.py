"""Render requested source fields, supported joins and explicit coverage gaps in one pass."""

from decimal import Decimal
import json
import re

from . import analytics
from .analytics.catalog import quote
from .model import IDENTIFIER
from .retrieval.coverage import clauses


# A question facet denotes a field or an evidence role. Only facets available
# for the current source schema can be filled. Null values remain unresolved.
_FIELDS = {
    "creator_id": r"creator|payee|recipient",
    "emp_id": r"\bemployee\b|\bstaff\b|grantee|holder",
    "approved_by": r"approv|authoriz",
    "net_inr": r"\bnet\b|how much|amount paid|amount disbursed",
    "gross_inr": r"gross",
    "platform_fee_inr": r"platform fee",
    "amount_inr": r"amount|how much|value",
    "lead_emp_id": r"lead|owner|in charge",
    "owner_id": r"owner|owns|responsible",
    "analyst_id": r"analyst|reviewer",
    "department": r"department|which team",
    "target_date": r"deadline|target date|due date",
    "status": r"\bstatus\b|\bstate\b",
    "severity": r"severity|priority",
    "detected_at": r"detect",
    "notified_at": r"notif",
    "revoked_at": r"revok\w*|revocation",
    "paid_at": r"when .*paid|payment date|disbursement date",
    "claimant": r"claimant|who filed",
    "content_reference": r"recording|content|which work",
    "item_type": r"item type|item category",
    "reason": r"reason|why",
}
_EXTRA = {
    "objects": r"\bbucket\b|\bfiles?\b|\bobjects?\b",
    "policy": r"policy|standard|rule|mandatory|requirement|prerequisite",
    "eligibility": r"fail\w*.*(?:onboard|eligib|requirement)|\bkyc\b",
    "events": r"gateway event|gateway stage|payment event",
}


def _claim(text, *hits):
    evidence = {h["evidence_id"]:h["citation"] for h in hits}
    return {"text":text, "evidence_ids":list(evidence), "citations":list(evidence.values())}


def _kyc_observation(text):
    match = re.search(r"\bKYC status at ([\w -]{1,30}):\s*([A-Z]{2,})\b", text, re.I)
    if match:
        return match[1].lower(), match[2].upper()
    match = re.search(r"\bKYC\b(?:(?![.!?\n]).){0,45}?\b(?:says|is|was|remains|shows)\s+([A-Z][A-Z_-]{1,})\b",
                      text, re.I)
    return (None, match[1].upper()) if match and match[1].casefold() not in {"not", "never", "no"} else None


def _money(store_path, record, table, primary, fields):
    # Compare integer paise from exactly one ledger key. Keeping the returned
    # calculation also retains its SQL, parameters, source register and grain.
    columns = list(fields)
    check = {"net_inr","gross_inr","platform_fee_inr"} <= record.keys() and "net_inr" in fields
    if check:
        columns = list(dict.fromkeys([*columns,"gross_inr","platform_fee_inr"]))
    projection = ", ".join(f"INR_PAISE({quote(col)}) AS {quote(col)}" for col in columns)
    where = " AND ".join(f"{quote(col)}=?" for col in primary)
    result = analytics.query(store_path, f"SELECT {projection} FROM {quote(table)} WHERE {where}", list(primary.values()))
    if len(result["rows"]) != 1:
        raise ValueError("Ledger key did not resolve uniquely")
    values = result["rows"][0]["values"]
    reconciled = not check or (all(values[c] is not None for c in ("gross_inr","platform_fee_inr","net_inr"))
                              and values["gross_inr"] - values["platform_fee_inr"] == values["net_inr"])
    result["grain"] = {"table":table, "primary_key":primary}
    if check:
        result["gross_minus_fee_equals_net"] = reconciled
    return values, reconciled, result


def compose(store_path, conn, question, hits):
    by_role = {}
    for hit in hits:
        role = hit["scores"].get("coverage_role")
        by_role.setdefault(role, []).append(hit)
    if not by_role.get("primary"):
        return None
    subject = by_role["primary"][0]
    if not subject["scores"]["corroborated"]:
        return {"status":"insufficient","claims":[],"components":[],
                "missing":["A unique source-backed subject for the question."],"calculations":[]}
    def metadata(hit):
        raw = conn.execute("SELECT metadata FROM evidence WHERE evidence_id=?", (hit["evidence_id"],)).fetchone()
        return json.loads(raw[0])
    record = metadata(subject)["row"]
    table = subject["locator"]["table"]
    direct_ids = set(IDENTIFIER.findall(question))
    relevant_ids = {subject["source_id"], *(v for v in record.values() if isinstance(v,str))}
    if direct_ids - relevant_ids:
        return {"status":"insufficient","claims":[],"components":[],
                "missing":["Could not bind every requested identifier to the selected source row."],"calculations":[]}
    linked = {h["source_id"]:(h,metadata(h)["row"]) for h in by_role.get("related_row",[])}
    claims, missing, requested, calculations = [], [], [], []
    for clause in clauses(question):
        matches = [f for f,r in _FIELDS.items() if f in record and re.search(r,clause,re.I)]
        matches += [f for f,r in _EXTRA.items() if re.search(r,clause,re.I)]
        record_lookup = re.search(r"\b(?:which|what)\b.*\b(?:registry|record|entry)\b", clause, re.I)
        if not matches and not record_lookup:
            missing.append(clause)
        requested.extend(matches)
    requested = list(dict.fromkeys(requested))
    label = record.get("title") or record.get("name") or subject["source_id"]
    if label != subject["source_id"]:
        claims.append(_claim(f"{subject['source_id']} — {label}.", subject))
    calculations_values = {}
    monetary = [f for f in requested if f.endswith("_inr")]
    if monetary:
        values, reconciled, result = _money(store_path,record,table,subject["locator"]["primary_key"],monetary)
        if result["dataset_revision"] != subject["dataset_revision"] or result["rows"][0]["evidence_ids"] != [subject["evidence_id"]]:
            raise ValueError("Ledger changed during answer construction.")
        calculations.append(result)
        if reconciled:
            calculations_values = values
        else:
            missing.append("Net amount conflicts with gross less the platform fee.")
    for field in requested:
        if field not in record:
            continue
        value = record[field]
        sources = [subject]
        if field in monetary:
            paise = calculations_values.get(field)
            if paise is None or (field=="net_inr" and re.search(r"paid|disburs", question,re.I)
                                and record.get("status")!="PAID"):
                missing.append(field + " as an actual payment")
                continue
            value = f"INR {Decimal(paise)/100:,.2f}"
        if value is None:
            missing.append(field)
            continue
        if value in linked:
            row, related = linked[value]
            name = related.get("name") or related.get("handle")
            if name:
                value = f"{name} ({value})"
                sources.append(row)
        claim = _claim(f"{field.replace('_inr','').replace('_',' ').capitalize()}: {value}.", *sources)
        claim["record_field"] = field
        claims.append(claim)
    messages = by_role.get("communication",[])
    if "eligibility" in requested:
        observations = []
        for h in messages:
            tx = conn.execute("SELECT text FROM evidence WHERE evidence_id=?", (h["evidence_id"],)).fetchone()[0]
            observation = _kyc_observation(tx)
            if observation and subject["source_id"] in tx:
                observations.append((observation, h))
        states = {observation[1] for observation, _ in observations}
        if len(states) > 1:
            missing.append("Contemporaneous onboarding evidence conflicts on the KYC status.")
        elif observations:
            stage = next((observation[0] for observation, _ in observations if observation[0]), None)
            status = next(iter(states))
            label = f"KYC status at {stage}: {status}." if stage else \
                    f"KYC status reported with {subject['source_id']}: {status}."
            claims.append(_claim(label, *(h for _, h in observations), subject))
        else:
            missing.append("Contemporaneous onboarding or eligibility evidence.")
    if "objects" in requested:
        logs = by_role.get("object_read",[])
        if logs and messages:
            for h in logs:
                claims.append(_claim("Documented object: " + h["scores"]["resource"] + ".", h, messages[0], subject))
        else:
            missing.append("Object names corroborated by a cited event and the incident account.")
    if "policy" in requested:
        policies = by_role.get("policy",[])
        if policies:
            h = policies[0]
            doc = metadata(h).get("document_fields",{})
            section = h["scores"].get("section")
            passage = " ".join(h["scores"]["policy_passage"].split())
            claims.append(_claim(f"{doc.get('Document ID',h['source_id'])}" +
                (f" §{section}" if section else "") + f" — {passage}",h))
        else:
            missing.append("An applicable governing provision linked to the source evidence.")
    if "events" in requested:
        events = by_role.get("transaction_event",[])
        if events:
            claims.append(_claim("Gateway event types: " + ", ".join(metadata(h)["fields"]["event_type"]
                                  for h in events) + ".", *events))
        else:
            missing.append("Gateway events for this transaction.")
    return {"status":("partial" if claims else "insufficient") if missing else ("answered" if claims else "insufficient"),
            "components":requested,"claims":claims,"missing":missing,"calculations":calculations}
