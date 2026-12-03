"use client";

import { Activity, Clock3, RefreshCw, ScanSearch } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { MODES, PROVIDER_LABELS } from "@/lib/config";
import type { ProviderName } from "@/lib/contracts";
import { statuses } from "@/lib/presentation";
import { Alert, Empty, PageHeading, Status } from "./ui";
import { useWorkspace } from "./workspace-context";

export function History() {
  const { turns, openTurn, startNew } = useWorkspace();
  return <>
    <PageHeading title="Investigation history" description="Reopen questions and findings from this browser session." actions={
      <Link href="/investigate" className="button button-primary" onClick={() => startNew()}><ScanSearch size={17} aria-hidden="true" /> New investigation</Link>
    } />
    {turns.length ? <section className="panel history" aria-label="Investigation history entries">
      <ul>{[...turns].reverse().map((turn) => {
        const state = turn.result?.status ?? (turn.state === "complete" ? "answered" : turn.state);
        return <li key={turn.id}><Link href="/investigate" onClick={() => openTurn(turn)}>
          <span className="icon-tile"><Clock3 size={18} aria-hidden="true" /></span>
          <span className="history-question"><strong>{turn.question}</strong>
            <small>{MODES[turn.mode].label} · <time dateTime={new Date(turn.created).toISOString()}>{new Date(turn.created).toLocaleString()}</time></small></span>
          <Status tone={state === "answered" ? "good" : state === "failed" || state === "error" ? "bad" : state === "partial" ? "warn" : "neutral"}>{statuses[state]}</Status>
        </Link></li>;
      })}</ul>
    </section> : <div className="panel"><Empty title="No investigations in this session" icon={Clock3}>
      <p>Submitted questions appear here with their results and citations.</p>
    </Empty></div>}
  </>;
}

export function Settings() {
  const { service, refresh, provider } = useWorkspace();
  const health = service.health;
  const check = useRef<AbortController | null>(null);
  const [probe, setProbe] = useState<{ name: ProviderName; message?: string; error?: boolean }>();
  useEffect(() => () => check.current?.abort(), []);
  async function checkModel(name: ProviderName) {
    check.current?.abort();
    const controller = new AbortController();
    check.current = controller;
    setProbe({ name });
    try {
      const { model } = await api.checkProvider(name, controller.signal);
      if (!controller.signal.aborted) setProbe({ name, message: `Model access confirmed for ${model}.` });
    } catch (error) {
      if (!controller.signal.aborted) setProbe({ name, error: true, message: error instanceof Error ? error.message : "Provider access check failed." });
    }
  }
  const indexStatus = (available?: boolean) => available === undefined ? <span className="muted">Unknown</span>
    : <Status tone={available ? "good" : "warn"}>{available ? "Available" : "Unavailable"}</Status>;
  return <>
    <PageHeading title="Settings & service status" description="Check the local API, dataset revision and index availability." actions={
      <button className="button button-secondary" onClick={() => void refresh()} disabled={service.loading}><RefreshCw size={17} aria-hidden="true" />Refresh status</button>
    } />
    {service.healthError && <Alert>{service.healthError}</Alert>}
    <section className="panel settings-panel" aria-label="Service configuration" aria-busy={service.loading}>
      <div className="section-heading"><div><h2><Activity size={19} aria-hidden="true" /> Local evidence service</h2><p>Workspace requests use the same-origin loopback proxy.</p></div></div>
      <dl className="settings-list">
        <div><dt>API health</dt><dd><Status tone={health?.status === "ok" ? "good" : health ? "warn" : service.loading ? "neutral" : "bad"}>
          {health?.status === "ok" ? "Ready" : health ? "Degraded" : service.loading ? "Checking" : "Offline"}</Status></dd></div>
        <div><dt>Dataset revision</dt><dd className="mono">{health?.dataset_revision ?? "Unavailable"}</dd></div>
        <div><dt>Semantic index</dt><dd>{indexStatus(health?.semantic_index_available)}</dd></div>
        <div><dt>Graph index</dt><dd>{indexStatus(health?.graph_index_available)}</dd></div>
        <div><dt>Workspace provider</dt><dd>{PROVIDER_LABELS[provider]}</dd></div>
        <div><dt>Backend default provider</dt><dd>{health?.provider
          ? `${PROVIDER_LABELS[health.provider as ProviderName] ?? health.provider}${health.provider_model ? ` · ${health.provider_model}` : ""}`
          : "Unknown"}</dd></div>
      </dl>
    </section>
    <section className="panel settings-panel" aria-label="Hosted provider status">
      <div className="section-heading"><div><h2>Hosted provider status</h2><p>{service.providers?.hosted_enabled
        ? "Configured models can be selected per investigation." : "Hosted requests require server-side workspace opt-in. Local investigations are available."}</p></div></div>
      {service.providers?.warning && <Alert>{service.providers.warning}</Alert>}
      <dl className="settings-list">{service.providers?.options.filter((item) => item.name !== "local").map((item) => <div key={item.name}>
        <dt>{PROVIDER_LABELS[item.name]}</dt><dd>
          <p>{item.available ? `Configured · ${item.model}` : item.detail ?? "Unavailable"}</p>
          {item.available && service.providers?.hosted_enabled && <button className="text-button" type="button"
            disabled={probe?.name === item.name && !probe.message} onClick={() => void checkModel(item.name)}>Check model access</button>}
          {probe?.name === item.name && <p role={probe.error ? "alert" : "status"}>{probe.message ?? "Checking model access…"}</p>}
        </dd>
      </div>)}</dl>
    </section>
    <section className="panel settings-panel"><div className="section-heading"><div><h2>Workspace preferences</h2></div></div>
      <dl className="settings-list"><div><dt>Backend connection</dt><dd>Server environment · <code>NEXUSTRACE_BACKEND_URL</code></dd></div>
        <div><dt>Investigation history</dt><dd>Up to 30 questions while this workspace is open</dd></div>
        <div><dt>Evidence preview</dt><dd>Up to 8,000 characters per cited unit</dd></div></dl>
    </section>
  </>;
}
