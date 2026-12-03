"use client";

import { Check, Clipboard, FileSearch, Link2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { PROVIDER_LABELS, sourceLabel } from "@/lib/config";
import type { Calculation, CitationRef, EvidenceRef, InvestigationResult } from "@/lib/contracts";
import { evidenceRegister, field, label, revisionOf, statuses } from "@/lib/presentation";
import { formatPaise, reportLimits } from "@/lib/report";
import { Citation, FieldList } from "./evidence-drawer";
import { Alert, Status } from "./ui";
import { IncidentTimeline } from "./incident-timeline";
import { ReportExports } from "./report-exports";

type Register = ReturnType<typeof evidenceRegister>;

function EvidenceLinks({ ids, register, revision }: { ids: string[]; register: Register; revision?: string }) {
  const [limit, setLimit] = useState(8);
  const uniqueIds = [...new Set(ids)];
  if (!uniqueIds.length) return null;
  return <div className="citation-row">
    {uniqueIds.slice(0, limit).map((id) => {
      const ref = register.get(id);
      return ref ? <Citation key={id} reference={ref} revision={revision} /> : <span key={id} className="muted">Source unavailable</span>;
    })}
    {uniqueIds.length > limit && <button type="button" className="text-button" onClick={() => setLimit(limit + 16)}>
      Show more sources ({uniqueIds.length - limit})
    </button>}
  </div>;
}

function CitedText({ text, register, revision }: { text: string; register: Register; revision?: string }) {
  const byCitation = new Map<string, CitationRef | undefined>();
  for (const ref of register.values()) byCitation.set(ref.citation, byCitation.has(ref.citation) ? undefined : ref);
  return <>{text.split(/(\[(?:DOC|SQL|LOG|EMAIL|SLACK|SLACK_USER|SLACK_CHANNEL): [^\]\r\n]+\])/g).map((part, index) => {
    const ref = byCitation.get(part);
    return ref ? <Citation key={index} reference={ref} revision={revision} /> : part;
  })}</>;
}

function Detail({ title, children }: { title: string; children: ReactNode }) {
  return <details className="detail-block"><summary>{title}</summary><div className="detail-content">{children}</div></details>;
}

export function CalculationView({ calculation, register, revision }: { calculation: Calculation; register: Register; revision?: string }) {
  const { columns, rows, sql, params, truncated, grain, provenance_scope: provenance } = calculation;
  const hasRows = Boolean(columns?.length && rows?.length);
  if (!sql && !grain && !hasRows) return null;
  const provenanceRevision = calculation.dataset_revision ?? revision;
  return <div className="calculation">
    {hasRows && columns && rows && <div className="table-scroll" tabIndex={0} aria-label="Calculated records">
      <table><thead><tr>{columns.map((column) => <th key={column} scope="col">{label(column)}</th>)}<th scope="col">Contributing evidence</th></tr></thead>
        <tbody>{rows.map((row, index) => <tr key={index}>{columns.map((column) => <td key={column}>
          {column in row.values ? field(row.values[column]) : "—"}</td>)}
          <td><EvidenceLinks ids={row.evidence_ids} register={register} revision={provenanceRevision} /></td></tr>)}</tbody>
      </table>
    </div>}
    {provenance && <p className="panel-note">{provenance}</p>}
    {truncated && <p className="panel-note">The backend limited the number of result rows.</p>}
    {sql && <Detail title="Read-only SQL and parameters"><pre className="source-excerpt">{sql}</pre>
      {params && <pre className="source-excerpt">{JSON.stringify(params, null, 2)}</pre>}</Detail>}
    {grain && <Detail title="Calculation scope"><FieldList fields={grain} /></Detail>}
  </div>;
}

function EvidenceRegister({ refs, revision }: { refs: EvidenceRef[]; revision?: string }) {
  const [limit, setLimit] = useState(12);
  return <Detail title={`Evidence register (${refs.length})`}>
    <ul className="register-list">{refs.slice(0, limit).map((ref) => <li key={ref.evidence_id}>
      <span>{sourceLabel(ref.source_type)} · {ref.source_id ?? ref.source_path}</span><Citation reference={ref} revision={revision} />
    </li>)}</ul>
    {refs.length > limit && <button className="text-button" type="button" onClick={() => setLimit(limit + 12)}>Show more evidence ({refs.length - limit})</button>}
  </Detail>;
}

function CaseReport({ result, register, revision }: { result: InvestigationResult; register: Register; revision?: string }) {
  return <section className="case-sections" aria-label="Case report detail">
    {result.financial_impact?.length ? <Detail title="Financial reconciliation"><ul className="report-list">
      {result.financial_impact.map((item, index) => <li key={index}><Status tone={item.reconciles ? "good" : "warn"}>
        {item.reconciles ? "Reconciles" : "Discrepancy"}</Status><FieldList fields={{ gross: item.gross, platform_fee: item.platform_fee,
          recorded_net: item.net, gross_minus_fee: item.gross_minus_fee }} />
        <EvidenceLinks ids={item.evidence_ids} register={register} revision={revision} /></li>)}
    </ul></Detail> : null}
    {result.policy_assessments?.length ? <Detail title="Policy comparisons"><ul className="report-list">
      {result.policy_assessments.map((item, index) => <li key={index}>
        <strong>{item.status === "requires_human_review" ? "Requires human review" : "Not assessed"}</strong>
        <p>{item.finding ?? item.reason}</p>
        {[item.requirement, item.recorded_action].map((ref, index) => ref && <div className="comparison-source" key={index}>
          <p>{index === 0 ? "Policy source" : "Recorded action"}</p><p>{ref.excerpt}</p>
          <EvidenceLinks ids={[ref.evidence_id]} register={register} revision={revision} />
        </div>)}
      </li>)}
    </ul></Detail> : null}
    {result.accountability?.length ? <Detail title="Recorded and related parties"><ul className="report-list">
      {result.accountability.map((item, index) => <li key={index}><strong>{item.subject} · {label(item.predicate)} · {item.object}</strong>
        <p className="muted">{label(item.relationship_type)}</p><EvidenceLinks ids={item.evidence_ids} register={register} revision={revision} />
      </li>)}
    </ul></Detail> : null}
    {result.contradictions?.length ? <Detail title="Conflicting source values"><ul className="report-list">
      {result.contradictions.map((item) => <li key={item.identifier}><strong>{item.identifier}</strong>
        <p>Amounts in paise: {item.amounts_paise.join(", ")}</p><EvidenceLinks ids={item.evidence_ids} register={register} revision={revision} /></li>)}
    </ul></Detail> : null}
    {result.recommendations?.length ? <Detail title="Recommendations"><ul className="plain-list">{result.recommendations.map((item) => <li key={item}>{item}</li>)}</ul></Detail> : null}
    <Detail title="Limitations"><ul className="plain-list">{[...reportLimits, ...(result.limitations ?? [])].map((item) => <li key={item}>{item}</li>)}</ul></Detail>
  </section>;
}

function AggregateSummary({ result }: { result: InvestigationResult }) {
  const summary = result.aggregate;
  if (!summary) return null;
  const points = (result.calculations?.[0]?.rows ?? []).flatMap(({ values }) =>
    typeof values.txn_id === "string" && typeof values.ledger_paise === "number" && values.min_paise === values.ledger_paise && values.max_paise === values.ledger_paise
      ? [{ id: values.txn_id, amount: values.ledger_paise }] : []);
  const largest = Math.max(1, ...points.map((point) => Math.abs(point.amount)));
  return <section className="aggregate-summary" aria-label="Calculated financial impact">
    <h4>Calculated financial impact</h4><p>{summary.transaction_count} distinct transactions · {summary.event_count} recorded gateway events</p>
    {summary.ledger_total_paise !== undefined && <p>Ledger-labelled principal · <strong>{formatPaise(summary.ledger_total_paise)}</strong>
      {` across ${summary.ledger_transaction_count} transactions.`}</p>}
    {result.limitations?.map((note) => <p className="panel-note" key={note}>{note}</p>)}
    {summary.total_paise !== null && points.length > 0 && <Detail title="Verified principal by transaction">
      <div className="financial-chart" aria-label="Verified principal by transaction">{points.map(({ id, amount }) => <div key={id}>
        <span className="mono">{id}</span><meter aria-label={`${id} absolute principal`} max={largest} value={Math.abs(amount)} />
        <strong>{formatPaise(amount)}</strong>
      </div>)}</div>
    </Detail>}
  </section>;
}

export function InvestigationResultView({ result }: { result: InvestigationResult }) {
  const [copyState, setCopyState] = useState<"idle" | "copied" | "error">("idle");
  const register = evidenceRegister(result);
  const revision = revisionOf(result);
  const claims = result.claims ?? [];
  const gaps = result.unresolved ?? result.missing ?? [];
  const isReport = result.mode === "case_report";
  const primary = result.primary_answer;
  const primaryClaim = primary && claims.find((claim) => claim.text === primary);
  const details = primaryClaim ? claims.filter((claim) => claim !== primaryClaim) : claims;

  async function copy() {
    const text = typeof result.answer === "string" ? result.answer : [
      JSON.stringify(result.answer, null, 2), ...(result.calculation?.sources ?? []).map((source) => source.citation),
    ].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopyState("copied");
    } catch {
      setCopyState("error");
    }
  }

  return <div className="investigation-result">
    <div className="result-heading"><div><h3>{isReport ? "Case report" : "Findings"}</h3>
      <Status tone={result.status === "answered" ? "good" : result.status === "error" ? "bad" : result.status === "partial" ? "warn" : "neutral"}>
        {statuses[result.status] ?? result.status}
      </Status></div>
      <button className="button button-secondary button-small" type="button" onClick={() => void copy()}>{copyState === "copied" ? <Check size={16} /> : <Clipboard size={16} />}
        {copyState === "copied" ? "Copied" : "Copy answer"}</button></div>
    <span role="status" className="sr-only">{copyState === "copied" ? "Answer copied to clipboard." : ""}</span>
    {copyState === "error" && <Alert>Clipboard access failed. Select the answer text to copy it.</Alert>}
    {result.status === "error" && <Alert>The investigation could not finish. Review the reported tool failures below.</Alert>}
    {result.provider_warning && <Alert>{PROVIDER_LABELS[result.provider_requested ?? "local"]} could not complete. This result uses the local engine. {result.provider_warning}</Alert>}
    {result.provider_used && <p className="panel-note result-provider">Answer engine · {PROVIDER_LABELS[result.provider_used]}
      {result.provider_model ? ` · ${result.provider_model}` : ""}</p>}
    {isReport && <ReportExports result={result} />}
    <div className="claim-list">
    {primary && <section className="primary-answer"><h4>{isReport ? "Executive summary" : "Primary answer"}</h4>
      <p><CitedText text={primary} register={register} revision={revision} /></p>
      {primaryClaim && <EvidenceLinks ids={primaryClaim.evidence_ids} register={register} revision={revision} />}
    </section>}
    {isReport && result.classification && <section className="case-scope"><h4>Scope</h4>
      <p>{result.classification.domains.map(label).join(" · ")}</p></section>}
    {claims.length ? <ul>{details.map((claim, index) => <li key={index}>
      {claim.verification && <span className="claim-kind">{claim.verification.includes("lineage") ? "Calculation · row lineage checked" : "Source text checked"}</span>}
      <p>{claim.text}</p><EvidenceLinks ids={claim.evidence_ids.filter((id) => {
        const ref = register.get(id);
        return ref && claim.citations.includes(ref.citation);
      })} register={register} revision={revision} />
    </li>)}</ul> : !primary && typeof result.answer === "string" && <p className="answer-text"><CitedText text={result.answer} register={register} revision={revision} /></p>}
    </div>
    {result.calculation && <CalculationView calculation={result.calculation} register={register} revision={revision} />}
    {Array.isArray(result.answer) && !result.calculation?.rows?.length && <pre className="source-excerpt">{JSON.stringify(result.answer, null, 2)}</pre>}
    {gaps.length > 0 && <section className="gaps"><h4>Unresolved components</h4><ul className="plain-list">{gaps.map((gap) => <li key={gap}>{gap}</li>)}</ul></section>}
    {result.verification && <p className="verification-note"><Link2 size={15} aria-hidden="true" />
      <span>{result.verification.verified_claims} claims passed automated citation and source checks. Semantic support requires review.{result.verification.rejected_claims.length > 0 && ` ${result.verification.rejected_claims.length} candidates were omitted.`}</span></p>}
    {isReport && <CaseReport result={result} register={register} revision={revision} />}
    <AggregateSummary result={result} />
    {result.timeline?.length ? <Detail title={`Incident timeline (${result.timeline.length})`}>
      <IncidentTimeline events={result.timeline} revision={revision} />
    </Detail> : null}
    {result.calculations?.length ? <Detail title="Calculation details">
      {result.calculations.map((calculation, index) => <CalculationView key={index} calculation={calculation} register={register} revision={revision} />)}
    </Detail> : null}
    {register.size > 0 && <EvidenceRegister refs={[...register.values()]} revision={revision} />}
    {result.tool_calls !== undefined && <Detail title="Coverage and completed tool activity">
      <p>{result.cache === "hit" ? "Cached result · Original run: " : ""}{result.tool_calls} tool calls · {result.iterations} iterations · {result.elapsed_seconds?.toFixed(1)} seconds</p>
      {result.stop_reason && <p className="muted">Stop reason: {label(result.stop_reason)}</p>}
      {result.component_coverage?.length ? <ul className="report-list">{result.component_coverage.map((item, index) => <li key={index}>
        <strong>{item.component}</strong><p>{item.claim_supported ? "Supported by emitted claims" : "Unresolved"}</p>
        <EvidenceLinks ids={item.evidence_ids} register={register} revision={revision} />
      </li>)}</ul> : null}
      {result.tool_failures?.length ? <ul className="plain-list">{result.tool_failures.map((failure, index) => <li key={index}>
        {label(failure.tool)}: {failure.error ?? failure.reason ?? "Tool failed"}
      </li>)}</ul> : null}
    </Detail>}
    {revision && <p className="result-revision"><FileSearch size={14} aria-hidden="true" /> Snapshot <code>{revision}</code></p>}
  </div>;
}
