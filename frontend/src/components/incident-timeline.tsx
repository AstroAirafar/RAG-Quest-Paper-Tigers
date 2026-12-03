"use client";

import { useState } from "react";
import { sourceLabel } from "@/lib/config";
import type { TimelineEvent } from "@/lib/contracts";
import { label } from "@/lib/presentation";
import { Citation } from "./evidence-drawer";

export const timeQuality = {
  explicit_utc: "Recorded UTC",
  conflicting: "Conflicting source timestamps",
  document_date: "Document date",
  unplaced: "UTC timestamp unavailable",
};

export function IncidentTimeline({ events, revision }: { events: TimelineEvent[]; revision?: string }) {
  const [category, setCategory] = useState("");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const invalidRange = Boolean(since && until && since > until);
  const typeOf = (event: TimelineEvent) => event.category ?? event.source_type ?? "record";
  const reliable = (event: TimelineEvent) => Boolean(event.timestamp_utc) && (!event.time_quality || event.time_quality === "explicit_utc");
  const chosen = events.filter((event) => !category || typeOf(event) === category);
  const dated = chosen.filter((event) => {
    const date = event.timestamp_utc?.slice(0, 10) ?? "";
    return reliable(event) && !invalidRange && (!since || date >= since) && (!until || date <= until);
  }).sort((a, b) => Date.parse(a.timestamp_utc!) - Date.parse(b.timestamp_utc!) ||
    a.timestamp_utc!.localeCompare(b.timestamp_utc!) || a.evidence_id.localeCompare(b.evidence_id));
  const unplaced = chosen.filter((event) => !reliable(event));

  function eventList(items: TimelineEvent[]) {
    return <ul className="timeline-list">{items.map((event) => <li key={event.evidence_id}>
      <details className="detail-block"><summary>
        <span>{event.timestamp_utc ?? event.timestamp_raw ?? "Undated"}</span>
        <strong>{label(typeOf(event))}</strong>
        <small>{timeQuality[event.time_quality ?? (event.timestamp_utc ? "explicit_utc" : "unplaced")]}</small>
      </summary><div className="detail-content"><p>{event.description}</p>
        <p className="panel-note">{sourceLabel(event.source_type)}{event.event_time_basis ? ` · ${label(event.event_time_basis)}` : ""}</p>
        {event.entities?.length ? <p className="panel-note">Referenced entities · {event.entities.join(", ")}</p> : null}
        <Citation reference={event} revision={revision} />
      </div></details>
    </li>)}</ul>;
  }

  return <div className="timeline">
    <div className="timeline-controls">
      <label>Event category<select value={category} onChange={(event) => setCategory(event.target.value)}>
        <option value="">All categories</option>{[...new Set(events.map(typeOf))].sort().map((value) => <option value={value} key={value}>{label(value)}</option>)}
      </select></label>
      <label>From UTC date<input type="date" value={since} onChange={(event) => setSince(event.target.value)} /></label>
      <label>Through UTC date<input type="date" value={until} onChange={(event) => setUntil(event.target.value)} /></label>
    </div>
    {invalidRange && <p role="alert" className="panel-note">Enter a start date on or before the end date.</p>}
    <p className="panel-note" role="status">{dated.length} dated events</p>
    {eventList(dated)}
    {unplaced.length > 0 && <><h4>Dates outside the event ordering</h4>
      <p className="panel-note">These source dates, unresolved offsets or conflicting timestamps are preserved for review.</p>{eventList(unplaced)}</>}
  </div>;
}
