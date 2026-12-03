import type { InvestigationResult, Json } from "./contracts";

export const count = new Intl.NumberFormat();

export const statuses = {
  answered: "Answered",
  partial: "Partial answer",
  insufficient: "Insufficient evidence",
  excerpts: "Source excerpts",
  error: "Investigation error",
  pending: "Processing",
  canceled: "Canceled",
  failed: "Request failed",
} as const;

export function label(value: string) {
  return value.replaceAll("_", " ");
}

export function field(value: Json) {
  if (value === null) return "null";
  if (value === "") return '""';
  return typeof value === "object" ? JSON.stringify(value, null, 2) : String(value);
}

export function evidenceRegister(result: InvestigationResult) {
  const calculations = [result.calculation, ...(result.calculations ?? [])];
  const refs = [...(result.evidence ?? []), ...(result.sources ?? []), ...calculations.flatMap((item) => item?.sources ?? [])];
  const register = new Map<string, (typeof refs)[number]>();
  for (const ref of refs) {
    if (!register.has(ref.evidence_id)) register.set(ref.evidence_id, ref);
  }
  return register;
}

export function revisionOf(result: InvestigationResult) {
  return result.dataset_revision ?? result.calculation?.dataset_revision;
}

export function followUp(result: InvestigationResult) {
  const register = evidenceRegister(result);
  const ids = result.claims?.flatMap((claim) => claim.evidence_ids) ?? [];
  if (!ids.length) ids.push(...(result.calculation?.rows ?? []).flatMap((row) => row.evidence_ids));
  const anchors = ids.map((id) => {
    const ref = register.get(id);
    const key = ref?.locator.primary_key;
    const values = key && typeof key === "object" && !Array.isArray(key) ? Object.values(key) : [];
    return ref?.source_id ?? (values.length === 1 ? values[0] : undefined);
  }).filter((id): id is string => typeof id === "string" && /^[A-Z][A-Z0-9]*-[A-Za-z0-9-]+$/.test(id));
  const questionIds = new Set(result.question.toUpperCase().match(/\b[A-Z][A-Z0-9]*-[A-Z0-9-]+\b/g));
  const anchor = anchors.find((id) => questionIds.has(id.toUpperCase())) ?? anchors[0];
  if (!anchor) return undefined;
  return { anchor, question: `What does the original record ${anchor} document?` };
}
