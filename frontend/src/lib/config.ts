export const QUERY_LIMIT = 2000;
export const REQUEST_BODY_LIMIT = 64 * 1024;
export const RESPONSE_TIMEOUT_MS = 150_000;
export const HISTORY_LIMIT = 30;
export const PROVIDER_LABELS = { local: "Local engine", openai: "GPT (OpenAI)", anthropic: "Claude (Anthropic)", gemini: "Gemini (Vertex AI)" };
export const EVIDENCE_ID = /^ev_[a-f0-9]{64}$/;

export const MODES = {
  quick: { label: "Quick Answer", description: "Look up a fact or source" },
  deep: { label: "Deep Investigation", description: "Connect evidence across sources" },
  case_report: { label: "Case Report", description: "Organize findings for review" },
} as const;

export const SOURCES = {
  document: "Documents",
  sql: "SQL records",
  email: "Email",
  slack: "Slack messages",
  log: "System logs",
  attachment: "Attachments",
  slack_user: "Slack users",
  slack_channel: "Slack channels",
  dataset_readme: "Dataset guide",
} as const;

export const SUGGESTIONS = [
  { topic: "Project ownership", question: "Who leads project PRJ-05?", mode: "quick" },
  { topic: "Content moderation", question: "What is the workflow for reviewing an appealed content strike?", mode: "deep" },
  { topic: "Service reliability", question: "What does the evidence say about the chat service incident INC-2026-012?", mode: "case_report" },
] as const;

export function sourceLabel(type?: string) {
  return type ? SOURCES[type as keyof typeof SOURCES] ?? type : "Evidence";
}
