import { EVIDENCE_ID, RESPONSE_TIMEOUT_MS } from "./config";
import type { AnalyticsCatalog, Calculation, EvidenceDetail, EvidenceRef, Health, InvestigationResult, Json, Mode,
  Neighborhood, ProviderName, Providers, SourceType, Stats } from "./contracts";

async function request<T>(path: string, signal: AbortSignal, data?: object): Promise<T> {
  const timeout = AbortSignal.timeout(RESPONSE_TIMEOUT_MS + 5_000);
  try {
    const response = await fetch(`/api/local/${path}`, {
      cache: "no-store",
      signal: AbortSignal.any([signal, timeout]),
      ...(data ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) } : {}),
    });
    const result = await response.json();
    if (!response.ok) {
      const detail = result.detail;
      if (typeof detail === "string") throw new Error(detail);
      if (Array.isArray(detail)) {
        const messages = detail.map((item) => item.msg).filter((msg) => typeof msg === "string");
        if (messages.length) throw new Error(messages.join(". "));
      }
      throw new Error(`The local service returned HTTP ${response.status}.`);
    }
    return result as T;
  } catch (error) {
    if (timeout.aborted) throw new Error("The request timed out. Try a narrower question or retry when the service is ready.");
    if (error instanceof TypeError || error instanceof SyntaxError) {
      throw new Error("The workspace could not read the local service response.");
    }
    throw error;
  }
}

export const api = {
  health: (signal: AbortSignal) => request<Health>("health", signal),
  stats: (signal: AbortSignal) => request<Stats>("stats", signal),
  providers: (signal: AbortSignal) => request<Providers>("providers", signal),
  checkProvider: (provider: ProviderName, signal: AbortSignal) => request<{ access: string; model: string }>("providers/check", signal, { provider }),
  graph: (value: string, by_id: boolean, predicate: string | undefined, signal: AbortSignal) =>
    request<Neighborhood>("graph/neighborhood", signal, { value, by_id, predicate }),
  catalog: (signal: AbortSignal) => request<AnalyticsCatalog>("analytics/schema", signal),
  query: (sql: string, params: Json[], signal: AbortSignal) => request<Calculation>("analytics/query", signal, { sql, params, limit: 100 }),
  investigate: (question: string, mode: Mode, provider: ProviderName, signal: AbortSignal) => request<InvestigationResult>(
    mode === "quick" ? "ask" : "investigations", signal, { question, mode, provider },
  ),
  search: (query: string, source: SourceType | "", signal: AbortSignal) => request<{ hits: EvidenceRef[] }>(
    "evidence/search", signal, { query, ...(source ? { source_type: source } : {}), limit: 20 },
  ),
  evidence: (id: string, signal: AbortSignal) => {
    if (!EVIDENCE_ID.test(id)) throw new Error("Evidence ID not found.");
    return request<EvidenceDetail>(`evidence/${id}`, signal);
  },
};
