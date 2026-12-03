"use client";

import { ChevronDown, Database, Search } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { QUERY_LIMIT, SOURCES, sourceLabel } from "@/lib/config";
import type { EvidenceRef, SourceType } from "@/lib/contracts";
import { Citation } from "./evidence-drawer";
import { Alert, Empty, PageHeading, SourceIcon } from "./ui";

export function EvidenceExplorer() {
  const [query, setQuery] = useState("");
  const [source, setSource] = useState<SourceType | "">("");
  const [state, setState] = useState<{ hits?: EvidenceRef[]; query?: string; error?: string; loading?: boolean }>({});
  const request = useRef<AbortController | null>(null);

  useEffect(() => () => request.current?.abort(), []);

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!query.trim()) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const term = query.trim();
    setState({ loading: true, query: term });
    try {
      const { hits } = await api.search(term, source, controller.signal);
      if (!controller.signal.aborted) setState({ hits, query: term });
    } catch (error) {
      if (!controller.signal.aborted) setState({ error: error instanceof Error ? error.message : "Evidence search failed." });
    }
  }

  return <>
    <PageHeading title="Evidence explorer" description="Find source material by topic, phrase or native identifier." />
    <form className="panel evidence-search" onSubmit={(event) => void search(event)}>
      <div className="search-control"><label htmlFor="evidence-search">Evidence query</label>
        <div className="input-icon"><Search size={18} aria-hidden="true" /><input id="evidence-search" type="search"
          value={query} maxLength={QUERY_LIMIT} onChange={(event) => setQuery(event.target.value)} placeholder="Search records and identifiers" required /></div>
      </div>
      <div><label htmlFor="source-type">Source type</label><div className="select-wrap">
        <select id="source-type" value={source} onChange={(event) => setSource(event.target.value as SourceType | "")}>
          <option value="">All source types</option>
          {Object.entries(SOURCES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select><ChevronDown size={16} aria-hidden="true" />
      </div></div>
      <button className="button button-primary" type="submit" disabled={!query.trim()}><Search size={17} aria-hidden="true" /> Search</button>
    </form>

    <section className="explorer-results" aria-label="Evidence results" aria-busy={state.loading}>
      {state.error && <Alert>{state.error}</Alert>}
      {state.loading && <p className="panel loading" role="status">Searching the local evidence index…</p>}
      {state.hits?.length ? <>
        <p className="panel-note" role="status">{state.hits.length} result{state.hits.length === 1 ? "" : "s"} for “{state.query}”</p>
        <ul className="result-list">{state.hits.map((hit) => <li className="panel evidence-hit" key={hit.evidence_id}>
          <span className="icon-tile"><SourceIcon type={hit.source_type} /></span><div>
            <span className="evidence-category">{sourceLabel(hit.source_type)}</span>
            <h2>{hit.source_id ?? hit.source_path}</h2>
            <p className="source-path">{hit.source_path}</p>
            {hit.excerpt && <p className="hit-excerpt">{hit.excerpt}</p>}
            <Citation reference={hit} revision={hit.dataset_revision} />
          </div>
        </li>)}</ul>
      </> : state.hits ? <div className="panel"><Empty title="No matching evidence" icon={Search}><p>Try a broader query or choose a different source type.</p></Empty></div>
        : !state.loading && !state.error && <div className="panel"><Empty title="Search the evidence snapshot" icon={Database}>
          <p>Results open the original document page, database row, message or log line.</p></Empty></div>}
    </section>
  </>;
}
