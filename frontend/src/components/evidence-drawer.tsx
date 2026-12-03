"use client";

import { FileSearch, PanelRightOpen, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { sourceLabel } from "@/lib/config";
import type { CitationRef, EvidenceDetail, Fields } from "@/lib/contracts";
import { field, label } from "@/lib/presentation";
import { Alert, SourceIcon, Status } from "./ui";
import { type EvidenceSelection, useWorkspace } from "./workspace-context";

export function Citation({ reference, revision }: { reference: CitationRef; revision?: string }) {
  const { setEvidence } = useWorkspace();
  return <button type="button" className="citation" onClick={() => setEvidence({ ...reference, revision })}>
    <span>{reference.citation}</span><PanelRightOpen size={12} aria-hidden="true" />
  </button>;
}

export function FieldList({ fields }: { fields: Fields }) {
  return <dl className="field-list">{Object.entries(fields).map(([key, value]) => <div key={key}>
    <dt>{label(key)}</dt><dd>{field(value)}</dd>
  </div>)}</dl>;
}

export function EvidenceDrawer({ selection }: { selection: EvidenceSelection }) {
  const { setEvidence } = useWorkspace();
  const dialog = useRef<HTMLDialogElement>(null);
  const [state, setState] = useState<{ item?: EvidenceDetail; error?: string }>({});
  const [attempt, setAttempt] = useState(0);

  function close() {
    dialog.current?.close();
    setEvidence(undefined);
  }

  useEffect(() => {
    const modal = dialog.current;
    modal?.showModal();
    return () => modal?.close();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const item = await api.evidence(selection.evidence_id, controller.signal);
        if (controller.signal.aborted) return;
        if (item.evidence_id !== selection.evidence_id || item.citation !== selection.citation ||
            (selection.revision && item.dataset_revision !== selection.revision)) {
          throw new Error("This citation does not match the active evidence snapshot.");
        }
        setState({ item });
      } catch (error) {
        if (!controller.signal.aborted) setState({ error: error instanceof Error ? error.message : "Could not open evidence." });
      }
    })();
    return () => controller.abort();
  }, [attempt, selection]);

  const { item, error } = state;
  return <dialog ref={dialog} className="drawer" aria-labelledby="drawer-title" onCancel={(event) => {
    event.preventDefault();
    close();
  }} onClick={(event) => { if (event.target === event.currentTarget) close(); }}>
    <div className="drawer-body">
      <header className="drawer-header"><span className="icon-tile"><FileSearch size={20} aria-hidden="true" /></span>
        <div><h2 id="drawer-title">Evidence inspection</h2><p>{selection.citation}</p></div>
        <button className="icon-button" type="button" onClick={close} aria-label="Close evidence inspection"><X size={21} aria-hidden="true" /></button>
      </header>
      <div className="drawer-scroll" aria-busy={!item && !error}>
        {!item && !error && <p className="loading" role="status">Checking the cited evidence…</p>}
        {error && <Alert><p>{error}</p><button className="text-button" onClick={() => { setState({}); setAttempt(attempt + 1); }}>Retry inspection</button></Alert>}
        {item && <>
          <div className="drawer-source"><span className="source-label"><SourceIcon type={item.source_type} />{sourceLabel(item.source_type)}</span>
            <Status tone={item.original_verified ? "good" : "warn"}>{item.original_verified ? "Original verified" : "Indexed excerpt"}</Status></div>
          {item.source_verification && <p className="panel-note">{item.source_verification}</p>}
          <section className="drawer-section"><h3>Source location</h3><FieldList fields={{
            source_path: item.source_path, native_identifier: item.source_id, ...item.locator,
            ...(item.timestamp_raw !== null ? { recorded_timestamp: item.timestamp_raw } : {}),
            ...(item.timestamp_utc ? { timestamp_UTC: item.timestamp_utc } : {}),
          }} /></section>
          <section className="drawer-section"><h3>{item.original_verified ? "Original excerpt" : "Snapshot excerpt"}</h3>
            <pre className="source-excerpt">{item.excerpt}</pre>
            {item.truncated && <p className="panel-note">Preview capped at 8,000 characters. Use the source path and locator for the full record.</p>}
          </section>
          {Object.keys(item.fields).length > 0 && <section className="drawer-section"><h3>Recorded fields</h3><FieldList fields={item.fields} /></section>}
          <details className="detail-block"><summary>Snapshot provenance</summary><FieldList fields={{
            dataset_revision: item.dataset_revision, evidence_ID: item.evidence_id,
            ...(item.source_sha256 ? { source_SHA_256: item.source_sha256 } : {}),
          }} /></details>
        </>}
      </div>
    </div>
  </dialog>;
}
