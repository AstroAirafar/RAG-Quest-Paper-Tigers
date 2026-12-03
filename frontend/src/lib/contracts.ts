import type { MODES, SOURCES } from "./config";

export type Mode = keyof typeof MODES;
export type SourceType = keyof typeof SOURCES;
export type ProviderName = "local" | "openai" | "anthropic" | "gemini";
export type Json = string | number | boolean | null | Json[] | { [key: string]: Json };
export type Fields = Record<string, Json>;

export interface Health {
  status: "ok" | "degraded";
  dataset_revision: string;
  semantic_index_available: boolean;
  graph_index_available: boolean;
  provider: string;
  provider_model?: string | null;
  provider_configuration_warning?: string | null;
}

export interface Providers {
  hosted_enabled: boolean;
  options: { name: ProviderName; available: boolean; model: string | null; detail?: string }[];
  default: ProviderName;
  warning?: string | null;
}

export interface Stats {
  dataset_revision: string;
  indexed_records: number;
  source_files: number;
  identifier_links: number;
  sources: { source_type: SourceType; records: number; files: number }[];
}

export interface CitationRef {
  evidence_id: string;
  citation: string;
}

export interface EvidenceRef extends CitationRef {
  source_path: string;
  source_type?: SourceType;
  source_id?: string;
  locator: Fields;
  timestamp_utc?: string | null;
  dataset_revision?: string;
  excerpt?: string;
  truncated?: boolean;
}

export interface EvidenceDetail extends EvidenceRef {
  source_type: SourceType;
  source_id: string;
  dataset_revision: string;
  excerpt: string;
  original_verified: boolean;
  source_sha256?: string;
  source_verification?: string;
  timestamp_raw: string | null;
  fields: Fields;
}

export interface Claim {
  text: string;
  kind?: string;
  verification?: string;
  citations: string[];
  evidence_ids: string[];
}

export interface Calculation {
  sql?: string;
  params?: Json[];
  dataset_revision?: string;
  row_count?: number;
  columns?: string[];
  rows?: { values: Fields; evidence_ids: string[] }[];
  sources?: EvidenceRef[];
  grain?: Fields;
  truncated?: boolean;
  provenance_scope?: string;
}

export interface AnalyticsCatalog {
  dataset_revision: string;
  tables: Record<string, { name: string; source_type: "sql" | "log"; columns: Record<string, string>; row_count: number; primary_key: string[] }>;
}

export interface GraphNode { id: string; kind: string; label: string }
export interface GraphEdge extends CitationRef {
  subject: string;
  object: string;
  predicate: string;
  raw_object: string | null;
  source_type: SourceType;
  alias_evidence_id?: string | null;
  alias_citation?: string | null;
}
export interface Neighborhood {
  dataset_revision: string;
  seed?: string;
  candidates: { entity_id: string; kind: string; label: string; matched_alias?: string }[];
  nodes: GraphNode[];
  edges: GraphEdge[];
  predicates: string[];
  truncated: boolean;
}

export interface TimelineEvent extends CitationRef {
  timestamp_utc: string | null;
  timestamp_raw?: string | null;
  event_time_basis?: string;
  time_quality?: "document_date" | "unplaced" | "explicit_utc" | "conflicting";
  description: string;
  category?: string;
  entities?: string[];
  source_type?: SourceType;
}

type PolicyComparison = {
  status: string;
  reason?: string;
  finding?: string;
  requirement?: CitationRef & { excerpt: string };
  recorded_action?: CitationRef & { excerpt: string };
};

export interface InvestigationResult {
  question: string;
  mode: Mode;
  status: "answered" | "partial" | "insufficient" | "excerpts" | "error";
  answer: string | Fields[];
  primary_answer?: string;
  provider_requested?: ProviderName;
  provider_used?: ProviderName;
  provider_model?: string | null;
  provider_warning?: string;
  dataset_revision?: string;
  evidence?: EvidenceRef[];
  sources?: EvidenceRef[];
  claims?: Claim[];
  missing?: string[];
  unresolved?: string[];
  classification?: { domains: string[]; components: string[] };
  component_coverage?: { component: string; claim_supported: boolean; evidence_ids: string[] }[];
  verification?: { verified_claims: number; rejected_claims: { reason: string }[] };
  calculation?: Calculation;
  calculations?: Calculation[];
  timeline?: TimelineEvent[];
  financial_impact?: {
    gross: string; platform_fee: string; net: string; gross_minus_fee: string;
    reconciles: boolean; evidence_ids: string[];
  }[];
  policy_assessments?: PolicyComparison[];
  accountability?: {
    subject: string; predicate: string; object: string; relationship_type: string; evidence_ids: string[];
  }[];
  contradictions?: { identifier: string; amounts_paise: number[]; evidence_ids: string[] }[];
  aggregate?: { total_paise: number | null; transaction_count: number; event_count: number; first_event_utc: string | null;
    last_event_utc: string | null; basis: string; ledger_transaction_count?: number; ledger_total_paise?: number; ledger_only_count?: number };
  limitations?: string[];
  recommendations?: string[];
  iterations?: number;
  elapsed_seconds?: number;
  tool_calls?: number;
  stop_reason?: string;
  tool_failures?: { tool: string; error?: string; reason?: string }[];
  cache?: "hit" | "miss";
}

export interface Turn {
  id: string;
  threadId: string;
  question: string;
  context?: string;
  mode: Mode;
  created: number;
  result?: InvestigationResult;
  state: "pending" | "canceled" | "failed" | "complete";
  error?: string;
}
