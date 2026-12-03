"""Metadata-filtered lexical, exact and semantic candidates with auditable fusion scores."""

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import re

from ..model import utc
from ..store import manifest_for, open_store
from .index import DEFAULT_INDEX, attach
from .models import DEFAULT_MODELS, ENCODER, QUERY_PREFIX, RERANKER, infer


_STOP = frozenset("a an the is are were was be been as at of to and or who whom whose what which how when by "
                  "for from in into it did do does this that with about give show find me identify under its it".split())
_TOKEN = re.compile(r"[\w@#][\w.@#/+_-]*")
_PUBLIC = "e.evidence_id,e.source_type,e.source_path,e.source_id,e.locator,e.timestamp_utc,e.citation"
DEFAULT_RRF_K = 20
DEFAULT_RERANK_COUNT = 24


@dataclass(frozen=True)
class Filters:
    source_type: str | None = None
    source_path: str | None = None
    start_utc: str | None = None
    end_utc: str | None = None
    identifier: str | None = None

    def where(self):
        clauses, values = [], []
        for col in ("source_type", "source_path"):
            val = getattr(self, col)
            if val is not None:
                clauses.append(f"e.{col}=?")
                values.append(val)
        lower, upper = utc(self.start_utc), utc(self.end_utc)
        for original, date, op in ((self.start_utc, lower, ">="), (self.end_utc, upper, "<=")):
            if original is not None:
                if date is None:
                    raise ValueError("Time filters require an ISO timestamp with an explicit timezone")
                clauses.append(f"julianday(e.timestamp_utc){op}julianday(?)")
                values.append(date)
        if lower and upper:
            from datetime import datetime
            if datetime.fromisoformat(lower) > datetime.fromisoformat(upper):
                raise ValueError("Time filter start is after end")
        if self.identifier is not None:
            clauses.append("EXISTS(SELECT 1 FROM exact x WHERE x.item=e.id AND x.identifier=?)")
            values.append(self.identifier)
        return "".join(f" AND {c}" for c in clauses), values


def _tokens(query):
    return list(dict.fromkeys(t.rstrip(".") for t in _TOKEN.findall(query) if t.rstrip(".")))[:64]


def _lexical(conn, tokens, where, params, count):
    terms = [t for t in tokens if t.lower() not in _STOP] or tokens
    if not terms:
        return []
    # Each token becomes an escaped FTS phrase. OR supports natural-language questions.
    expr = " OR ".join('"' + t.replace('"', '""') + '"' for t in terms)
    sql = ("SELECT e.evidence_id,bm25(words,1,1.5,0.5) score FROM words JOIN evidence e ON e.id=words.rowid "
           f"WHERE words MATCH ? {where} ORDER BY score,e.id LIMIT ?")
    return [(row[0], {"bm25": row[1]}) for row in conn.execute(sql, (expr, *params, count))]


def _exact(conn, keys, where, params, count, offset=0):
    marks = ",".join("?" for _ in keys)
    sql = ("SELECT e.evidence_id,count(*) hits,max(e.source_id=x.identifier) direct "
           "FROM exact x JOIN evidence e ON e.id=x.item "
           f"WHERE x.identifier IN ({marks}) {where} GROUP BY e.id ORDER BY direct DESC,hits DESC,e.id LIMIT ? OFFSET ?")
    return [(row[0], {"exact_matches": row[1], "native_id": bool(row[2])})
            for row in conn.execute(sql, (*keys, *params, count, offset))]


def _dense(conn, query, where, params, count, model_dir):
    import numpy as np

    vector = infer(ENCODER, [QUERY_PREFIX + query], model_dir)[0]
    cursor = conn.execute("SELECT c.eid,c.start,c.end,c.vector FROM semantic.chunks c "
                          f"JOIN evidence e ON e.evidence_id=c.eid WHERE 1 {where}", params)
    best = {}
    while rows := cursor.fetchmany(1024):
        matrix = np.frombuffer(b"".join(r[3] for r in rows), dtype="<f4").reshape(len(rows), 384)
        # einsum avoids spinning up a BLAS thread pool for a small matrix-vector product.
        for (eid, start, end, _), score in zip(rows, np.einsum("ij,j->i", matrix, vector), strict=True):
            if eid not in best or score > best[eid][0]:
                best[eid] = (float(score), start, end)
    ordered = sorted(best.items(), key=lambda t: (-t[1][0], t[0]))[:count]
    return [(eid, {"cosine": value, "char_span": [start, end]}) for eid, (value, start, end) in ordered]


def fuse(channels, k=60):
    combined = {}
    for name, candidates in channels.items():
        for rank, (eid, info) in enumerate(candidates, 1):
            item = combined.setdefault(eid, {"rrf": 0.0})
            item.update(info)
            item[f"{name}_rank"] = rank
            item["rrf"] += 1 / (k + rank)
    return sorted(combined.items(), key=lambda pair: (-pair[1]["rrf"], pair[0]))


def _snippet(text, tokens, span=None, cap=2200):
    from ..money import MONEY

    start, end = span or (0, len(text))
    if end - start > cap:
        # Use a matching continuous excerpt. Offsets always address the original parent.
        terms = {s.casefold() for s in tokens if s.lower() not in _STOP}
        options = range(start, end, cap // 2)
        start = max(options, key=lambda pos: len(terms & {s.casefold() for s in _TOKEN.findall(text[pos:min(end,pos + cap)])}))
        end = min(start + cap, end)
    if start or end < len(text):
        for amount in MONEY.finditer(text):
            if amount.start() < start < amount.end():
                start = amount.end()
            if amount.start() < end < amount.end():
                end = amount.start()
    return text[start:end], [start, end]


def _context(conn, hit, where, params):
    if hit["source_type"] not in ("email", "slack"):
        return []
    meta = json.loads(conn.execute("SELECT metadata FROM evidence WHERE evidence_id=?",
                                   (hit["evidence_id"],)).fetchone()[0])
    raw = meta["raw"]
    if hit["source_type"] == "email":
        key = raw["thread_id"]
        predicate = "json_extract(e.metadata,'$.raw.thread_id')=?"
        values = [key]
        parent = None
    else:
        parent = meta["context"]["parent_message_id"]
        key = parent or hit["source_id"]
        predicate = "(e.source_id=? OR json_extract(e.metadata,'$.context.parent_message_id')=?)"
        values = [key, key]
    sql = (f"SELECT {_PUBLIC},e.text FROM exact x JOIN evidence e ON e.id=x.item WHERE x.identifier=? "
           f"AND e.source_type=? AND e.evidence_id!=? AND {predicate} {where} "
           "ORDER BY (e.source_id=?) DESC,abs(julianday(e.timestamp_utc)-julianday(?)),e.evidence_id LIMIT 3")
    rows = []
    for row in conn.execute(sql, (key, hit["source_type"], hit["evidence_id"], *values, *params, parent, hit["timestamp_utc"])):
        item = dict(row)
        item["locator"] = json.loads(item["locator"])
        item["excerpt"] = item.pop("text")[:1500]
        item["relation"] = "parent" if item["source_id"] == parent else "same_thread"
        rows.append(item)
    return sorted(rows, key=lambda item: (item["timestamp_utc"] or "", item["source_id"]))


def _select(hits, limit):
    # Keep native exact IDs, or one exact literal match if no native row exists.
    native = [r for r in hits if r["scores"].get("native_id")]
    pinned = native or [r for r in hits if r["scores"].get("exact_rank") == 1]
    selected = pinned[:limit]
    used = {r["evidence_id"] for r in selected}
    counts = Counter(r["source_type"] for r in selected)
    available = [r for r in hits if r["evidence_id"] not in used]
    while available and len(selected) < limit:
        # A new family can move ahead of up to two adjacent same-family results.
        i = min(range(min(3, len(available))), key=lambda j: j + min(3, counts[available[j]["source_type"]]))
        item = available.pop(i)
        selected.append(item)
        counts[item["source_type"]] += 1
    return selected


def retrieve(store_path: Path, query: str, *, index_path=DEFAULT_INDEX, model_dir=DEFAULT_MODELS,
             mode="hybrid", limit=10, filters=None, thread_context=False, rerank=True,
             candidates=30, rerank_count=DEFAULT_RERANK_COUNT, rrf_k=DEFAULT_RRF_K, offset=0, coverage=True):
    if mode not in {"bm25", "dense", "exact", "hybrid"}:
        raise ValueError("Unknown retrieval mode")
    if not 1 <= limit <= 100 or not 1 <= candidates <= 200 or not 1 <= rerank_count <= 200 or rrf_k < 1:
        raise ValueError("Limit must be 1–100, candidate counts 1–200, and RRF k positive")
    if offset < 0 or (offset and mode != "exact"):
        raise ValueError("Nonnegative offsets are supported by exact retrieval")
    query = query.strip()
    if not query or len(query) > 2000:
        raise ValueError("Enter a query between 1 and 2000 characters")
    tokens = _tokens(query)
    if not tokens:
        raise ValueError("Enter at least one search term")
    where, params = (filters or Filters()).where()
    with open_store(Path(store_path)) as conn:
        manifest = manifest_for(conn)
        channels = {}
        depth = max(limit, candidates)
        if mode in {"exact", "hybrid"}:
            keys = [query]
            if mode == "hybrid":
                keys.extend(t for t in tokens if any(c in t for c in "-._@#/") or any(c.isdigit() for c in t))
            channels["exact"] = _exact(conn, list(dict.fromkeys(keys)), where, params, depth, offset)
        if mode in {"bm25", "hybrid"}:
            channels["lexical"] = _lexical(conn, tokens, where, params, depth)
        if mode in {"dense", "hybrid"}:
            attach(conn, index_path, manifest)
            channels["dense"] = _dense(conn, query, where, params, depth, model_dir)
        ordered = fuse(channels, rrf_k)
        if mode == "hybrid":
            # Reserve a candidate slot for native identifiers even at a tight rerank budget.
            priority = [pair for pair in ordered if pair[1].get("native_id") or pair[1].get("exact_rank") == 1]
            priority_ids = {key for key, _ in priority}
            ordered = (priority + [pair for pair in ordered if pair[0] not in priority_ids])[:max(limit, rerank_count)]
        else:
            ordered = ordered[:limit]
        hits = []
        for eid, scores in ordered:
            row = conn.execute(f"SELECT {_PUBLIC},e.text FROM evidence e WHERE e.evidence_id=?", (eid,)).fetchone()
            hit = dict(row)
            hit["locator"] = json.loads(hit["locator"])
            hit["excerpt"], hit["char_span"] = _snippet(hit.pop("text"), tokens, scores.pop("char_span", None))
            hit.update(scores=scores, dataset_revision=manifest["dataset_revision"])
            hits.append(hit)
        if mode == "hybrid" and rerank:
            for pos in range(0, len(hits), 8):
                group = hits[pos:pos + 8]
                pairs = [(query, f"{Path(h['source_path']).stem.replace('_', ' ')}\n{h['excerpt']}") for h in group]
                for hit, score in zip(group, infer(RERANKER, pairs, model_dir), strict=True):
                    hit["scores"]["cross_encoder"] = float(score)
            hits.sort(key=lambda h: (-h["scores"]["cross_encoder"], -h["scores"]["rrf"], h["evidence_id"]))
        if mode == "hybrid":
            hits = _select(hits, limit)
        if thread_context:
            for hit in hits:
                hit["context"] = _context(conn, hit, where, params)
    if coverage and mode == "hybrid" and filters in (None, Filters()):
        from .coverage import compound, retrieve_compound
        if compound(query):
            hits = retrieve_compound(Path(store_path), query, hits, limit, dict(index_path=index_path,
                model_dir=model_dir, rerank=rerank, candidates=candidates, rerank_count=rerank_count, rrf_k=rrf_k))
            if thread_context:
                with open_store(Path(store_path)) as conn:
                    for hit in hits:
                        hit["context"] = _context(conn, hit, where, params)
    return hits
