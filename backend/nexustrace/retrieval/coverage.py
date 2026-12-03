"""Bounded source allocation and one exact-reference expansion for compound questions."""

from collections import Counter, defaultdict
from pathlib import Path
import json
import re

from ..model import IDENTIFIER
from ..store import open_store, manifest_for


# Business vocabulary maps to observed relation types. All record keys and
# policy titles used in lookups must come from the query or retrieved sources.
_RELATIONS = {
    "payouts": r"payout|disburs|settlement|remitt",
    "transactions": r"transaction|gateway|capture|webhook",
    "incidents": r"incident|expos|breach|outage|bucket",
    "projects": r"project|milestone",
    "dmca_strikes": r"strike|claimant",
    "fraud_overrides": r"override",
}
_POLICY = re.compile(r"standard|policy|requirement|violat|prerequisite|compliance|rule", re.I)
_QUESTION = re.compile(r"\b(?:who|whose|what|which|when|why|where|how)\b", re.I)


def clauses(question):
    parts = [part.strip(" ,?.") for part in re.split(
        r"\?\s*|[,;]\s*(?=(?:and\s+)?(?:who|what|which|when|why|where|how)\b)|"
        r"\s+and\s+(?=(?:who|what|which|when|why|where|how|also\s+(?:list|show|identify|explain|calculate))\b)|"
        r"[.;]\s*(?=(?:also\s+)?(?:list|show|identify|explain|calculate)\b)", question, flags=re.I)
        if part.strip(" ,?.")]
    if (len(parts) > 1 and IDENTIFIER.search(parts[0])
            and not re.search(r"\b(?:who|what|which|when|why|where|how)\b", parts[0], re.I)):
        parts[1] = parts[0] + " " + parts[1]
        parts.pop(0)
    return parts


def compound(question):
    return len(clauses(question)) > 1 or bool(_QUESTION.search(question) and
        re.search(r"\band (?:its |their |the )?(?:owner|status|deadline|amount|approver|files|severity|department)\b", question, re.I)) or \
        bool(re.search(r"\b(?:which|what)\b.*\b(?:registry (?:record|entry)|incident (?:record|entry))\b",
                       question, re.I))


def relation(question):
    matches = [(m.start(), table) for table, pattern in _RELATIONS.items()
               if (m := re.search(pattern, question, re.I))]
    return min(matches)[1] if matches else None


def _hit(row, role, revision, **details):
    text = row["text"]
    return {k:row[k] for k in ("evidence_id","source_id","source_path","source_type","citation","timestamp_utc")} | {
        "locator": json.loads(row["locator"]), "dataset_revision": revision, "excerpt": text[:2200],
        "char_span": [0,min(2200,len(text))], "scores": {"coverage_role": role, **details}}


def _rows_for_ids(conn, ids):
    if not ids:
        return []
    return conn.execute("""SELECT e.* FROM exact x JOIN evidence e ON e.id=x.item
        WHERE x.identifier IN (SELECT value FROM json_each(?)) AND e.source_type='sql'
        AND e.source_id=x.identifier ORDER BY e.id""", (json.dumps(sorted(ids)),)).fetchall()


def _policy_page(conn, question, texts, revision, linked_text):
    """Match references to actual document stems, optionally to a numbered clause."""
    combined = "\n".join(texts)
    terms = {s.lower() for s in re.findall(r"[A-Za-z]{3,}", question + " " + combined) if len(s) > 3}
    candidates = []
    for row in conn.execute("SELECT * FROM evidence WHERE source_type='document' ORDER BY id"):
        stem = Path(row["source_path"]).stem
        refs = list(re.finditer(re.escape(stem) + r"(?:\.\w+)?", combined, re.I))
        if not refs:
            continue
        mentioned_sections = set()
        for ref in refs:
            adjacent = combined[ref.end():ref.end()+28]
            match = re.match(r"[\s`*(,]*(?:§|section\s*)\s*(\d+(?:\.\d+)+)", adjacent, re.I)
            if match:
                mentioned_sections.add(match[1])
        if not re.search(r"policy|standard|guideline|sop|playbook|agreement", stem, re.I):
            continue
        for match in re.finditer(r"[^\n]+(?:\n(?!\s*\d+\.|[A-Z][^\n:]{1,45}:)[^\n]+){0,3}", row["text"]):
            passage = match[0].strip()
            if not re.search(r"\b(must|never|may not|required|prohibit\w*|forbid\w*|constitutes|shall|violates)\b", passage, re.I):
                continue
            sec = next((s for s in sorted(mentioned_sections) if re.search(r"(?<!\d)"+re.escape(s)+r"(?!\d)", passage)), None)
            score = (30 if sec else 0) + (18 if stem.casefold() in linked_text.casefold() else 0)
            score += min(4,len(refs)) + len(terms & set(re.findall(r"[a-z]{4,}",passage.lower()))) / 4
            if "revision history" in row["text"][:160].lower():
                score -= 8
            # Rank numeric/eligibility controls by shared field values and topic,
            # keeping the underlying passage and actual document address.
            score += 2 * len(set(re.findall(r"\b[A-Z]{2,}\b", passage)) & set(re.findall(r"\b[A-Z]{2,}\b", combined)))
            candidates.append((score, row, passage, sec))
    if candidates:
        _, row, passage, sec = max(candidates,key=lambda x:x[0])
        return _hit(row, "policy", revision, policy_passage=passage, section=sec)
    return None


def assemble(conn, question, global_hits, families):
    revision = manifest_for(conn)["dataset_revision"]
    table = relation(question)
    question_ids = set(IDENTIFIER.findall(question))
    votes = Counter()
    evidence = defaultdict(list)
    for family, hits in families.items():
        if family not in {"email","slack"}:
            continue
        for rank, hit in enumerate(hits, 1):
            row = conn.execute("SELECT text FROM evidence WHERE evidence_id=?", (hit["evidence_id"],)).fetchone()
            for key in set(IDENTIFIER.findall(row[0])):
                votes[key] += 1/(rank + 1)
                evidence[key].append((rank, hit, row[0]))
    for key in question_ids:
        votes[key] += 100
    global_sql = []
    for hit in global_hits[:5]:
        locator = hit["locator"]
        locator = json.loads(locator) if isinstance(locator, str) else locator
        if hit["source_type"] == "sql" and table and locator["table"] == table:
            global_sql.append(hit)
    if not votes and len(global_sql) == 1:
        votes[global_sql[0]["source_id"]] = 1
    records = [r for r in _rows_for_ids(conn, votes) if json.loads(r["locator"])["table"] == table]
    records.sort(key=lambda r: -votes[r["source_id"]])
    reserved = []
    if records:
        primary = records[0]
        key = primary["source_id"]
        mentions = sorted(evidence[key], key=lambda item: item[0])
        # An implicit subject needs independent source families and an unambiguous
        # lead. A globally high-ranked, unrelated SQL record cannot anchor an answer.
        families_found = {hit["source_type"] for _,hit,_ in mentions}
        direct_in_global = any(h["source_id"]==key and h["source_type"]=="sql" for h in global_hits[:5])
        confirmed = key in question_ids or ((len(families_found) >= 2 or (mentions and direct_in_global) or
                    (not mentions and len(global_sql) == 1 and global_sql[0]["source_id"] == key)) and
                    (len(records)==1 or votes[key] > votes[records[1]["source_id"]]))
        reserved.append(_hit(primary,"primary",revision,anchor=key,corroborated=confirmed))
        messages = []
        for family in ("email","slack"):
            match = next(((hit,tx) for _,hit,tx in mentions if hit["source_type"]==family),None)
            if match:
                hit, tx = match
                messages.append(tx)
                reserved.append({**hit, "scores":{**hit["scores"], "coverage_role":"communication","anchor":key}})
        # Include original document references in candidate communications/checklists.
        texts = [tx for _,_,tx in mentions] + [h["excerpt"] for h in families.get("document",[])]
        if _POLICY.search(question) and (policy := _policy_page(conn,question,texts,revision,"\n".join(messages))):
            reserved.append(policy)
        values = json.loads(primary["metadata"])["row"]
        related = {v for v in values.values() if isinstance(v,str) and IDENTIFIER.fullmatch(v) and v != key}
        for row in _rows_for_ids(conn, related):
            if json.loads(row["locator"])["table"] != "channel_status":
                reserved.append(_hit(row,"related_row",revision,anchor=key))
        if table == "incidents":
            # Require a literal object name and its bucket in the same narrative,
            # then a successful object read addressing both coordinates.
            objects = set()
            for tx in messages:
                buckets = sorted(set(re.findall(r"s3://([a-z0-9.-]+)",tx)))
                ips = sorted(set(re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b",tx)))
                dates = sorted(set(re.findall(r"\b\d{4}-\d{2}-\d{2}(?=T)",tx)))
                for bucket in buckets:
                    filenames = sorted(set(re.findall(r"\b[\w-]+(?:\.[\w-]+)*\.(?:csv|zip|gz|parquet|pdf|json)\b",tx,re.I)))
                    for filename in filenames:
                        uri = f"s3://{bucket.rstrip('.')}/{filename}"
                        if uri in objects:
                            continue
                        row = conn.execute("""SELECT e.* FROM exact x JOIN evidence e ON e.id=x.item
                            WHERE x.identifier=? AND e.source_type='log'
                            AND json_extract(e.metadata,'$.fields.resource')=?
                            AND json_extract(e.metadata,'$.fields.action')='GET_OBJECT'
                            AND json_extract(e.metadata,'$.fields.status')='SUCCESS'
                            AND (?='[]' OR json_extract(e.metadata,'$.fields.actor_ip') IN (SELECT value FROM json_each(?)))
                            AND (?='[]' OR substr(e.timestamp_utc,1,10) IN (SELECT value FROM json_each(?)))
                            ORDER BY e.id LIMIT 1""",(uri,uri,json.dumps(ips),json.dumps(ips),
                                                     json.dumps(dates),json.dumps(dates))).fetchone()
                        if row:
                            objects.add(uri)
                            reserved.append(_hit(row,"object_read",revision,anchor=key,resource=uri))
        elif table == "transactions":
            for row in conn.execute("""SELECT e.* FROM exact x JOIN evidence e ON e.id=x.item
                    WHERE x.identifier=? AND e.source_type='log' AND json_extract(e.metadata,'$.fields.txn_id')=?
                    ORDER BY e.timestamp_utc,e.id LIMIT 4""",(key,key)):
                reserved.append(_hit(row,"transaction_event",revision,anchor=key))
    # Preserve all native matches to query-supplied IDs at the head of the result.
    selected = {}
    for hit in [*(h for h in global_hits if h["source_id"] in question_ids and
                 not any(r["evidence_id"] == h["evidence_id"] for r in reserved)),
                *reserved, *global_hits, *(h for group in families.values() for h in group)]:
        selected.setdefault(hit["evidence_id"],hit)
    return list(selected.values())


def retrieve_compound(store_path, question, global_hits, limit, options):
    from .search import Filters, retrieve
    table = relation(question)
    keys = set(IDENTIFIER.findall(question))
    # A named row supplies its fields and declared references directly. Policy,
    # causal and documentary questions still require source-specific retrieval.
    if len(keys) == 1 and table and not re.search(
        r"policy|standard|requirement|sla|window|why did|containment|\bbucket\b|\bfiles?\b",
        question, re.I,
    ):
        with open_store(store_path) as conn:
            if any(json.loads(row["locator"])["table"] == table for row in _rows_for_ids(conn, keys)):
                return assemble(conn, question, global_hits, {})[:limit]
    first = clauses(question)[0]
    families = {}
    for source_type in ("email","slack","document"):
        # Keep the subject clause attached to the domain query. A pronoun-only
        # follow-up ("who approved it?") is a poor independent semantic query.
        query = first if source_type=="document" and not _POLICY.search(question) else question
        families[source_type] = retrieve(store_path,query,filters=Filters(source_type=source_type),
                                         limit=6,coverage=False,**options)
    with open_store(store_path) as conn:
        return assemble(conn,question,global_hits,families)[:limit]
