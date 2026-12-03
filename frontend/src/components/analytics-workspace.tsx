"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import type { AnalyticsCatalog, Calculation, Json } from "@/lib/contracts";
import { count } from "@/lib/presentation";
import { CalculationView } from "./investigation-result";
import { Alert, PageHeading } from "./ui";

type Relation = AnalyticsCatalog["tables"][string];
const quoted = (value: string) => `"${value.replaceAll('"', '""')}"`;

function example(table: Relation) {
  return `SELECT * FROM ${quoted(table.name)}${table.primary_key.length ? ` ORDER BY ${table.primary_key.map(quoted).join(", ")}` : ""}`;
}

export function AnalyticsWorkspace() {
  const [catalog, setCatalog] = useState<AnalyticsCatalog>();
  const [catalogError, setCatalogError] = useState("");
  const [source, setSource] = useState<"sql" | "log">("sql");
  const [relation, setRelation] = useState("");
  const [sql, setSql] = useState("");
  const [params, setParams] = useState("[]");
  const [filter, setFilter] = useState("");
  const [state, setState] = useState<{ result?: Calculation; failure?: string; loading?: boolean }>({});
  const request = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void api.catalog(controller.signal).then(setCatalog).catch((error: Error) => {
      if (!controller.signal.aborted) setCatalogError(error.message);
    });
    return () => { controller.abort(); request.current?.abort(); };
  }, []);

  async function run(event: FormEvent) {
    event.preventDefault();
    let values: Json[];
    try {
      values = JSON.parse(params);
      if (!Array.isArray(values) || values.some((item) => item !== null && typeof item === "object")) throw new Error();
    } catch {
      setState({ failure: "Enter positional parameters as a JSON array of scalar values." });
      return;
    }
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setState({ loading: true });
    setFilter("");
    try {
      const result = await api.query(sql, values, controller.signal);
      if (!controller.signal.aborted) setState({ result });
    } catch (error) {
      if (!controller.signal.aborted) setState({ failure: error instanceof Error ? error.message : "Query failed." });
    }
  }

  const { result } = state;
  const matching = result?.rows?.filter((row) => !filter || Object.values(row.values).some((value) =>
    String(value).toLowerCase().includes(filter.toLowerCase())));

  return <>
    <PageHeading title="Structured analytics" description="Run a bounded read-only query against the active SQL and log relations." />
    {catalogError && <Alert>{catalogError}</Alert>}
    <form className="panel analytics-panel" onSubmit={(event) => void run(event)}>
      <div className="analytics-controls">
        <div><label htmlFor="relation-source">Source family</label><select id="relation-source" value={source} onChange={(event) => {
          setSource(event.target.value as typeof source); setRelation("");
        }}><option value="sql">SQL records</option><option value="log">System logs</option></select></div>
        <div><label htmlFor="analytics-relation">Verified relation</label><select id="analytics-relation" value={relation}
          onChange={(event) => { const name = event.target.value; setRelation(name);
            if (catalog?.tables[name]) { setSql(example(catalog.tables[name])); setParams("[]"); }
          }}>
          <option value="">{catalog ? "Choose a relation" : "Loading catalog"}</option>
          {Object.entries(catalog?.tables ?? {}).filter(([, table]) => table.source_type === source).map(([key, table]) =>
            <option key={key} value={key}>{table.name} · {count.format(table.row_count)} records</option>)}
        </select></div>
      </div>
      {relation && catalog?.tables[relation] && <details className="detail-block"><summary>Available columns</summary>
        <div className="detail-content mono">{Object.keys(catalog.tables[relation].columns).join(", ")}</div></details>}
      <label htmlFor="analytics-sql">Read-only SQL</label>
      <textarea id="analytics-sql" className="mono" rows={5} value={sql} maxLength={8192} onChange={(event) => setSql(event.target.value)} required />
      <label htmlFor="analytics-params">Positional parameters</label>
      <textarea id="analytics-params" className="mono analytics-params" rows={1} value={params} maxLength={16_384}
        onChange={(event) => setParams(event.target.value)} />
      <button type="submit" className="button button-primary" disabled={!sql.trim() || state.loading}>Run query</button>
    </form>
    {state.failure && <Alert>{state.failure}</Alert>}
    {state.loading && <p className="panel loading" role="status">Running the local read-only query…</p>}
    {result && <section className="panel analytics-panel" aria-label="Query results">
      <div className="section-heading"><div><h2>Query results</h2><p>{matching?.length ?? 0} of {result.row_count ?? 0} returned rows</p></div></div>
      {Boolean(result.rows?.length) && <><label htmlFor="analytics-filter">Filter returned rows</label>
        <div className="input-icon"><input id="analytics-filter" type="search" value={filter} onChange={(event) => setFilter(event.target.value)} /></div></>}
      {!matching?.length && <p className="panel-note">No rows in this view.</p>}
      <CalculationView calculation={{ ...result, rows: matching }} register={new Map((result.sources ?? []).map((ref) => [ref.evidence_id, ref]))} />
    </section>}
  </>;
}
