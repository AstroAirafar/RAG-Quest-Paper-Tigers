import type { CitationRef, InvestigationResult } from "./contracts";
import { evidenceRegister, label, revisionOf, statuses } from "./presentation";

export interface ReportEntry { text: string; refs?: CitationRef[] }
export interface ReportSection { title: string; entries: ReportEntry[] }

export const reportLimits = [
  "Automated source checks verify citation provenance and selected claim constraints. Material interpretations require review.",
  "Policy comparisons flag evidence for review. A violation finding requires an applicable provision and evidence of the action.",
];

export function formatPaise(value: number) {
  const rupees = Math.trunc(Math.abs(value) / 100);
  return `INR ${value < 0 ? "−" : ""}${rupees.toLocaleString("en-US")}.${String(Math.abs(value) % 100).padStart(2, "0")}`;
}

export function reportSections(result: InvestigationResult): ReportSection[] {
  const register = evidenceRegister(result);
  const refs = (ids: string[]) => ids.flatMap((id) => { const item = register.get(id); return item ? [item] : []; });
  const list = (values?: string[]) => (values ?? []).map((text) => ({ text }));
  const claims = result.claims ?? [];
  const primary = result.primary_answer ?? (typeof result.answer === "string" ? result.answer : JSON.stringify(result.answer));
  const timeline = (result.timeline ?? []).map((item) => ({
    text: `${item.timestamp_utc ?? item.timestamp_raw ?? "Undated"} · ${label(item.time_quality ?? "recorded_timestamp")} · ${label(item.category ?? item.source_type ?? "record")} · ${item.description}${item.entities?.length ? ` · Referenced entities ${item.entities.join(", ")}` : ""}`,
    refs: refs([item.evidence_id]),
  }));
  const summary = result.aggregate;
  const financial: ReportEntry[] = summary ? [{
    text: `${summary.total_paise === null ? "Complete monetary total unresolved" : formatPaise(summary.total_paise)} · ${summary.transaction_count} distinct transactions · ${summary.event_count} gateway events · ${summary.basis}`,
    refs: result.calculations?.[0]?.sources,
  }] : [];
  if (summary?.ledger_total_paise !== undefined) financial.push({
    text: `Ledger-labelled principal ${formatPaise(summary.ledger_total_paise)} across ${summary.ledger_transaction_count} transactions · ${summary.ledger_only_count} without a matching failed gateway event in this scope`,
    refs: result.calculations?.[1]?.sources,
  });
  financial.push(...(result.financial_impact ?? []).map((item) => ({
    text: `Gross ${item.gross} · Platform fee ${item.platform_fee} · Recorded net ${item.net} · Gross less fee ${item.gross_minus_fee} · ${item.reconciles ? "Reconciles" : "Discrepancy"}`,
    refs: refs(item.evidence_ids),
  })));
  return [
    { title: "Executive summary", entries: [{ text: primary, refs: refs(claims.find((claim) => claim.text === primary)?.evidence_ids ?? []) }] },
    { title: "Scope and status", entries: list([result.question, statuses[result.status],
      `Dataset revision ${revisionOf(result) ?? "unavailable"}`, ...(result.classification?.components ?? [])]) },
    { title: "Structured findings", entries: claims.map((claim) => ({ text: claim.text, refs: refs(claim.evidence_ids) })) },
    { title: "Incident timeline", entries: timeline },
    { title: "Financial impact", entries: financial },
    { title: "Policy findings and review", entries: (result.policy_assessments ?? []).map((item) => ({
      text: [label(item.status), item.finding ?? item.reason, item.requirement && `Policy source · ${item.requirement.excerpt}`,
        item.recorded_action && `Recorded action · ${item.recorded_action.excerpt}`].filter(Boolean).join("\n"),
      refs: refs([item.requirement?.evidence_id, item.recorded_action?.evidence_id].filter((id): id is string => Boolean(id))),
    })) },
    { title: "Accountability and approval chains", entries: (result.accountability ?? []).map((item) => ({
      text: `${item.subject} · ${label(item.predicate)} · ${item.object} · ${label(item.relationship_type)}`, refs: refs(item.evidence_ids),
    })) },
    { title: "Contradictions", entries: (result.contradictions ?? []).map((item) => ({
      text: `${item.identifier} · ${item.amounts_paise.map(formatPaise).join(" / ")}`, refs: refs(item.evidence_ids),
    })) },
    { title: "Unresolved questions", entries: list(result.unresolved ?? result.missing) },
    { title: "Limitations", entries: list([...reportLimits, ...(result.limitations ?? []), ...(result.provider_warning ? [result.provider_warning] : [])]) },
    { title: "Recommendations", entries: list(result.recommendations) },
    { title: "Calculations and provenance", entries: [result.calculation, ...(result.calculations ?? [])].flatMap((item) => item ? [
      { text: [item.provenance_scope, item.grain && JSON.stringify(item.grain), item.sql,
        item.params && `Positional parameters ${JSON.stringify(item.params)}`, item.truncated && "Returned rows were limited."].filter(Boolean).join("\n") },
      ...(item.rows ?? []).map((row) => ({ text: Object.entries(row.values).map(([key, value]) => `${key} = ${JSON.stringify(value)}`).join(" · "), refs: refs(row.evidence_ids) })),
    ] : []) },
    { title: "Evidence register", entries: [...register.values()].map((item) => ({
      text: `${item.source_path} · ${JSON.stringify(item.locator)}\n${item.evidence_id}`, refs: [item],
    })) },
  ];
}

function markdownText(value: string) {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replace(/[\\`*_{}\[\]|]/g, "\\$&").replace(/^(\s*)([#>+!\-]|\d+\.)/gm, "$1\\$2");
}

export function markdownReport(sections: ReportSection[]) {
  return ["# NexusTrace investigation report", ...sections.map(({ title, entries }) => [
    `## ${title}`,
    ...(!entries.length ? ["No entries in the investigation response."] : entries.map(({ text, refs }) =>
      [markdownText(text), refs?.map((ref) => `\`${ref.citation.replaceAll("`", "'")}\``).join(" ")].filter(Boolean).join("\n\n"))),
  ].join("\n\n"))].join("\n\n") + "\n";
}
