"use client";

import { Background, Controls, MarkerType, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Network, Search } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { sourceLabel } from "@/lib/config";
import type { Neighborhood } from "@/lib/contracts";
import { label } from "@/lib/presentation";
import { Citation } from "./evidence-drawer";
import { Alert, Empty, PageHeading } from "./ui";

function layout(graph: Neighborhood, selected: string): { nodes: Node[]; edges: Edge[] } {
  const others = graph.nodes.filter((node) => node.id !== graph.seed);
  const radius = Math.max(250, others.length * 26);
  const nodes: Node[] = graph.nodes.map((node) => {
    const angle = (others.indexOf(node) / Math.max(1, others.length)) * 2 * Math.PI - Math.PI / 2;
    const centered = node.id === graph.seed;
    return {
      id: node.id, selected: node.id === selected,
      position: centered ? { x: 0, y: 0 } : { x: radius * Math.cos(angle), y: radius * .66 * Math.sin(angle) },
      data: { label: <><strong>{node.label}</strong><small>{label(node.kind)}</small></> },
      ariaLabel: `${node.label}, ${label(node.kind)}`,
      className: centered ? "entity-node entity-seed" : "entity-node",
    };
  });
  const distinct = new Map(graph.edges.map((edge) => {
    const key = JSON.stringify([edge.subject, edge.predicate, edge.object]);
    return [key, { id: key, source: edge.subject, target: edge.object, label: label(edge.predicate),
      markerEnd: { type: MarkerType.ArrowClosed }, style: { stroke: "#4e7482" } }] as const;
  }));
  return { nodes, edges: [...distinct.values()] };
}

export function EntityGraph() {
  const [value, setValue] = useState("");
  const [selected, setSelected] = useState("");
  const [predicate, setPredicate] = useState("");
  const [state, setState] = useState<{ data?: Neighborhood; error?: string; loading?: boolean }>({});
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);

  async function load(seed: string, byId = false, filter = "") {
    if (!seed.trim()) return;
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    setPredicate(filter);
    setState((previous) => ({ data: previous.data, loading: true }));
    try {
      const data = await api.graph(seed.trim(), byId, filter || undefined, controller.signal);
      if (!controller.signal.aborted) {
        setSelected(data.seed ?? "");
        setState({ data });
      }
    } catch (error) {
      if (!controller.signal.aborted) setState({ error: error instanceof Error ? error.message : "Could not load the graph." });
    }
  }

  function search(event: FormEvent) { event.preventDefault(); void load(value); }
  const graph = state.data;
  const focus = graph?.nodes.find((node) => node.id === selected);
  const links = graph?.edges.filter((edge) => edge.subject === selected || edge.object === selected) ?? [];
  const shape = graph?.seed ? layout(graph, selected) : undefined;

  return <>
    <PageHeading title="Entity graph" description="Expand an exact name or identifier and inspect the records behind each relationship." />
    <form className="panel entity-search" onSubmit={search}>
      <label htmlFor="entity-query">Entity name or identifier</label>
      <div className="input-icon"><Search size={18} aria-hidden="true" /><input id="entity-query" type="search" value={value} maxLength={240}
        placeholder="Employee, creator, payout, incident, project or another recorded entity" onChange={(event) => setValue(event.target.value)} /></div>
      <button className="button button-primary" type="submit" disabled={!value.trim()}>Find entity</button>
    </form>
    {state.error && <Alert>{state.error}</Alert>}
    {state.loading && <p className="panel-note" role="status">Loading the local graph neighborhood…</p>}
    {!graph && !state.loading && !state.error && <div className="panel"><Empty icon={Network} title="Find a recorded entity"><p>Search by a native ID or an exact alias.</p></Empty></div>}
    {graph && !graph.seed && <div className="panel graph-panel">
      <h2>{graph.candidates.length ? "Choose the matching entity" : "Entity not found"}</h2>
      {graph.candidates.map((candidate) => <div className="graph-candidate" key={candidate.entity_id}>
        <button type="button" className="button button-secondary" onClick={() => void load(candidate.entity_id, true)}>
          {candidate.label} · {label(candidate.kind)} · {candidate.entity_id}</button>
      </div>)}
    </div>}
    {graph?.seed && shape && <div className="graph-layout" aria-busy={state.loading}>
      <section className="panel graph-panel" aria-label="Interactive relationship graph">
        <div className="graph-controls"><label htmlFor="predicate">Relationship type</label>
          <select id="predicate" value={predicate} onChange={(event) => void load(graph.seed!, true, event.target.value)}>
            <option value="">All relationships</option>
            {graph.predicates.map((name) => <option key={name} value={name}>{label(name)}</option>)}
          </select>
          {graph.truncated && <p className="panel-note">Showing the first {graph.edges.length} source-backed relationships. Filter by type to narrow the view.</p>}
        </div>
        <div className="graph-canvas"><ReactFlow key={`${graph.seed}-${predicate}`} nodes={shape.nodes} edges={shape.edges}
          nodesDraggable={false} nodesConnectable={false} onNodeClick={(_, node) => setSelected(node.id)}
          onNodeDoubleClick={(_, node) => void load(node.id, true)} fitView fitViewOptions={{ padding: .2, maxZoom: 1.2 }} minZoom={.18}>
          <Background gap={20} size={1} /><Controls showInteractive={false} />
        </ReactFlow></div>
      </section>
      <section className="panel graph-panel" aria-label="Selected entity and relationship evidence">
        <label htmlFor="graph-node">Selected entity</label>
        <select id="graph-node" value={selected} onChange={(event) => setSelected(event.target.value)}>
          {graph.nodes.map((node) => <option key={node.id} value={node.id}>{node.label} · {label(node.kind)}</option>)}
        </select>
        {focus && <><p className="panel-note mono">{focus.id}</p><button type="button" className="button button-secondary button-small"
          onClick={() => void load(focus.id, true)} disabled={focus.id === graph.seed && !predicate}>Expand this entity</button></>}
        <h2 className="graph-side-heading">Relationship evidence</h2>
        {links.length === 0 && <p className="panel-note">No relationships match this view.</p>}
        <ul className="report-list">{links.map((edge) => <li key={JSON.stringify([edge.subject, edge.predicate, edge.object, edge.evidence_id])}>
          <strong>{graph.nodes.find((node) => node.id === edge.subject)?.label} · {label(edge.predicate)} · {graph.nodes.find((node) => node.id === edge.object)?.label}</strong>
          <p className="panel-note">{edge.source_type === "sql" ? "Structured source relationship" : sourceLabel(edge.source_type)}</p>
          <Citation reference={edge} revision={graph.dataset_revision} />
          {edge.alias_evidence_id && edge.alias_citation && <div className="citation-row"><span className="panel-note">Identity basis</span>
            <Citation reference={{ evidence_id: edge.alias_evidence_id, citation: edge.alias_citation }} revision={graph.dataset_revision} /></div>}
        </li>)}</ul>
      </section>
    </div>}
  </>;
}
