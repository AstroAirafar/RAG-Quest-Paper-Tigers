# Phase 3: Agentic Investigation and Evidence Verification

Phase 3 adds bounded investigation over the existing Phase 1 evidence snapshot and Phase 2 retrieval, analytics, graph and Q&A components. It is a deterministic state machine rather than a free-running agent: each iteration chooses the next evidence family from the question plan and unresolved components, and every tool call uses an existing local interface.

## Investigation workflow

1. Classify the question into domains and split compound requests into bounded components.
2. Select relevant source families and tools. Start with hybrid retrieval, then rotate through filtered source families when a component remains uncovered.
3. Follow exact identifiers and aliases through the evidence-backed graph. Run only the existing validated read-only analytics interface for supported numerical questions and indexed native-key row lookups.
4. Add evidence only when its ID and citation resolve in the active evidence store and its dataset revision matches the investigation snapshot.
5. Run baseline Q&A to produce supported source-field or calculation claims. When a provider is explicitly configured, send only a bounded set of retrieved evidence for claim synthesis.
6. Validate cited IDs, citation labels, verbatim support where supplied, lexical claim terms and exact SQL/financial lineage. Reject unsupported claims; report unresolved components instead of converting them into facts.
7. Return claims, cited evidence, coverage, trace, failures, calculations and—where applicable—timeline, policy-review candidates, relationships, contradictions and recommendations.

The default limits are five iterations, 24 tool calls, 40 evidence records and a 90-second scheduling deadline. Active synchronous retrieval calls may finish after the scheduling deadline. The bounded in-process cache binds results to the full evidence manifest and investigation settings. A manifest change during a run invalidates the result.

`quick` delegates to Phase 2 baseline Q&A. `deep` performs the bounded investigation. `case_report` returns the deep result with report sections and recommendations for unresolved evidence gaps; it does not assert policy violations. Local operations require no provider credentials.

## CLI

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m backend.nexustrace investigate "Who approved payout PAY-8801?" --mode deep
& $python -m backend.nexustrace investigate "Summarize the incident timeline and policy evidence for INC-2026-019." --mode case_report
& $python -m backend.nexustrace investigate "Who leads project PRJ-12?" --mode quick
```

The host interface accepts `--provider local|openai|anthropic|gemini`, `--model`, `--max-iterations`, `--tool-budget` and `--timeout`. Provider keys remain in the corresponding environment variables. Provider timeouts and retry counts are bounded by `NEXUSTRACE_PROVIDER_TIMEOUT` and `NEXUSTRACE_PROVIDER_RETRIES`. A provider error is returned to the caller; it is not replaced with a successful-looking local result.

## HTTP API

Start the API from the repository root:

```powershell
& .\.venv\Scripts\python.exe -m backend.nexustrace serve
```

The service is unauthenticated and `serve` accepts loopback addresses. Requests require a loopback Host header. Browser Origin headers must match that authority. The API limits concurrent requests to four, and its CLI server disables forwarded-header trust. Public deployments require a separate authorization design.

| Route | Request / response |
| --- | --- |
| `GET /health` | Dataset revision, semantic-index availability, graph-index availability and configured provider. Returns 503 if the evidence snapshot cannot be opened. |
| `POST /api/ask` | `{"question":"...","mode":"quick","provider":"local"}`; modes are `quick`, `deep` or `case_report`. |
| `POST /api/investigations` | Same question/provider fields; modes are `deep` or `case_report`. |
| `POST /api/evidence/search` | `{"query":"...","source_type":"email","limit":10}`. `source_type` is optional and `limit` is 1–30. |
| `GET /api/evidence/{evidence_id}?max_chars=8000` | Resolves an evidence ID and returns its citation, locator, revision and bounded excerpt. When the original dataset is present, the endpoint reopens and verifies the original source; otherwise it marks the response index-only. |

Part 4 exposes additional loopback routes. `GET /api/stats` reads the committed snapshot. `POST /api/graph/neighborhood` accepts `value`, optional `by_id` and optional `predicate`. `GET /api/analytics/schema` lists discovered relations. `POST /api/analytics/query` accepts one validated `sql` statement, positional `params`, and a bounded `limit`. `GET /api/providers` lists local configuration status. `POST /api/providers/check` accepts a hosted `provider` and checks model metadata without sending evidence. Ask and investigation requests can explicitly set `offline_fallback`, which returns the original hosted failure and the provider actually used. The default API failure behavior remains 502 for a failed hosted request. [Workspace setup and opt-in](../README.md)

Request bodies, including chunked bodies, are limited to 64 KiB, questions to 2,000 characters and evidence excerpts to 8,000 characters. Invalid requests return 4xx responses. Unavailable snapshots, saturation and local service failures return 503. Hosted provider failures return 502. Hosted-provider selection is explicit per environment or request, and the request model rejects unknown fields.

## Output and interpretation

The investigation response exposes `status`, `answer`, `claims`, `verification`, `component_coverage`, `unresolved`, `evidence`, `tool_trace`, `tool_failures`, `calculations`, `timeline`, `policy_assessments`, `accountability`, `relationships`, `contradictions` and `recommendations`.

- Evidence references and citations resolve against the original evidence store. Derived vector and graph data never replace original evidence IDs.
- `verbatim_source_and_lexical_support` checks citation resolution and source-term support; it does not prove semantic entailment. Human review remains necessary for material conclusions.
- Deterministic calculations preserve source rows and use integer paise for payout reconciliation.
- Severity-based SLA answers bind the incident's recorded severity to the matching labelled row of a policy table. Different recorded severity values or conflicting table rows leave the requested SLA unresolved.
- Graph accountability is included only when a relationship has a supporting evidence record. A source mention is not automatically a structured relationship.
- Timeline entries use the indexed explicit UTC timestamp and are sorted deterministically.
- Policy comparisons are lexical review candidates; the system does not automatically label a person or event noncompliant.
- Contradiction detection currently covers transaction amount mismatches, not every type of conflicting statement.
- `answered` is an automated completeness signal based on supported component coverage and unresolved gaps. It is not a guarantee of correct interpretation.

## Evaluation and regression

Run fixture tests and the benchmark from the repository root:

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m unittest discover -s tests -v
& $python -m evaluation.investigation_compare
& $python -m evaluation.investigation_compare --split holdout
& $python -m evaluation.investigation_compare --split official
& $python -m evaluation.investigation_compare --split phase3
& $python -m evaluation.investigation_compare --split independent --out data/evaluation/phase3-independent-results.json
```

The evaluator reports component-completion status separately from expected-citation recall and includes fixed unanswerable checks. It reports counts and timings, not answer text. Current measured results and failure limits are in the [Phase 3 verification report](phase-3-report.md).
