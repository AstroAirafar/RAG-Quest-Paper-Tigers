"use client";

import { Activity, Database, Files, Fingerprint, ScanSearch, SquarePen } from "lucide-react";
import Link from "next/link";
import { MODES, SUGGESTIONS, sourceLabel } from "@/lib/config";
import { count } from "@/lib/presentation";
import { Alert, PageHeading, SourceIcon } from "./ui";
import { useWorkspace } from "./workspace-context";

export function Dashboard() {
  const { service, startNew, refresh } = useWorkspace();
  const stats = service.stats;
  const metrics = [
    { label: "Indexed evidence", value: stats?.indexed_records, description: "Addressable records", icon: Database },
    { label: "Source files", value: stats?.source_files, description: "Files in the source snapshot", icon: Files },
    { label: "Source categories", value: stats?.sources.length, description: "Indexed evidence types", icon: Activity },
    { label: "Identifier links", value: stats?.identifier_links, description: "Exact reference matches", icon: Fingerprint },
  ];

  return <>
    <PageHeading title="Investigation overview" description="Search the enterprise corpus and trace findings back to their source." />
    <section className="dashboard-hero" aria-labelledby="dashboard-start">
      <div className="hero-inner"><span className="hero-icon"><ScanSearch size={23} aria-hidden="true" /></span>
        <h2 id="dashboard-start">Start with a question.</h2>
        <p>Investigate across records, communications, documents and operational logs.</p>
        <div className="hero-actions">
          <Link className="button button-accent" href="/investigate" onClick={() => startNew()}><SquarePen size={17} aria-hidden="true" /> New investigation</Link>
          <Link className="button button-dark" href="/evidence">Explore evidence</Link>
        </div>
      </div>
      <div className="hero-snapshot">
        <span className="hero-snapshot-label"><Database size={16} aria-hidden="true" /> Active evidence snapshot</span>
        <strong>{stats ? stats.dataset_revision.slice(0, 12) : service.loading ? "Checking snapshot" : "Snapshot unavailable"}</strong>
        <p>{stats ? "Pinned dataset revision" : "Connect to the local evidence service"}</p>
      </div>
    </section>

    {service.statsError && <Alert><p>{service.statsError}</p><button className="text-button" onClick={() => void refresh()}>Refresh statistics</button></Alert>}
    <section className="metric-grid" aria-label="Snapshot statistics" aria-busy={service.loading}>
      {metrics.map(({ label, value, description, icon: Icon }) => <div className="panel metric" key={label}>
        <div className="metric-heading"><span>{label}</span><Icon size={18} aria-hidden="true" /></div>
        <strong>{value === undefined ? "—" : count.format(value)}</strong><small>{description}</small>
      </div>)}
    </section>
    <div className="dashboard-grid">
      <section className="panel dashboard-section" aria-labelledby="source-breakdown">
        <div className="section-heading"><div><h2 id="source-breakdown">Source inventory</h2><p>Recorded units by evidence type</p></div>
          <Link href="/evidence" className="text-button">Open explorer</Link></div>
        <div className="inventory-header"><span>Evidence type</span><span>Records</span></div>
        {stats ? <ul className="inventory">{[...stats.sources].sort((a, b) => b.records - a.records).map((source) => <li key={source.source_type}>
          <span><SourceIcon type={source.source_type} />{sourceLabel(source.source_type)}</span><strong>{count.format(source.records)}</strong>
        </li>)}</ul> : <p className="panel-note">{service.loading ? "Loading source inventory…" : "Source inventory is unavailable."}</p>}
      </section>
      <section className="panel dashboard-section" aria-labelledby="example-questions">
        <div className="section-heading"><div><h2 id="example-questions">Suggested investigations</h2><p>Choose a question to load it into the workspace.</p></div></div>
        <ul className="suggestion-list">{SUGGESTIONS.map((item) => <li key={item.topic}>
          <Link href="/investigate" onClick={() => startNew(item.question, item.mode)}>
            <span className="suggestion-topic">{item.topic}<small>{MODES[item.mode].label}</small></span>
            <span>{item.question}</span>
          </Link>
        </li>)}</ul>
      </section>
    </div>
  </>;
}
