# Phase 4 development handover

## Part 4.2 · Advanced intelligence and application features

Part 4.2 is complete for the locally verifiable acceptance scope and ready for a separate Part 4.3 handoff.

Work started on the uncommitted Part 4.1 workspace at `3345402`. The Part 4.1 production browser suite passed 7/7 before the extension. Verification used the unchanged dataset and index snapshot at `3cfed5eebc228d1e5873160a139c9e3eee271046`.

- Independently reconciled the original payment gateway CSV, read-only SQLite transaction ledger and October communications. The gateway export covers October 1 to November 25 UTC and contains seven failed `CHARGEBACK_REVERSAL` events for seven distinct transactions, totaling 50,150,000 paise. All seven agree with their ledger rows. The full ledger flags 43 transactions totaling 60,228,800 paise. Only seven have an event match under the failed reversal filter. There are 31 October ledger rows totaling 56,489,200 paise using the ledger creation timestamp. The populations and date bases are presented separately.
- Reproduced the original response in 9.078 seconds on the local CPU. A stored dense window for the relevant email ended at character 1,250, inside the `INR 5,01,500` literal spanning characters 1,245–1,257. Substring verification accepted the clipped amount, and lexical component coverage did not require computed lineage. The new checkout keeps stored index offsets and repairs excerpts while resolving original evidence. The broader question is partial because final recovery and comparable exposure across the two populations remain unresolved.
- Implemented INR boundary and completeness checks, scoped gateway-to-ledger aggregation, the revision-bound graph, interactive timeline, SQL/log workbench, case report exports and explicit hosted-provider configuration and fallback. The PDF and Markdown exporters consume the same structured report sections.
- Latest verification passed 92 backend tests, lint, type checking, the production build, all five focused source-checked questions and the standalone verifier for 44 original files and 52,389 records. Both official questions passed in Edge with 35 claim links resolved and six target originals opened.
- Completed browser verification in production Edge runs. All seven core workflows passed, including both official questions. All three advanced workflows passed after adjusting the SQL test to the actual 43-row ledger result and scoping timeline and graph selectors to the intended evidence. The final build regenerated both exports successfully. The 11-page PDF was parsed for both amounts, citations and limitations, and every page was rendered and visually inspected.
- Provider status: Gemini now uses the official Google Gen AI SDK, Vertex AI and ADC. No Gemini API key is used. Live model metadata access and selected live investigation paths are verified below; reliability is not yet confirmed for every hosted request.
- The project owner confirmed permission for the bounded, redacted competition-evidence processing. No cloud API, IAM, billing or other Google Cloud resource was changed.
- Comprehensive evaluation and release preparation remain separate Part 4.3 work. Do not start them as part of this integration.

### Part 4.2 decisions and measured checks

- The payment planner accepts bounded gateway event, status, month, item-type and error-code scopes. The validated query groups gateway retries by `txn_id`, reconciles each contributing transaction against the ledger and adds a separate ledger projection for a broad failed-reversal request. Conflicting values and incomparable populations are explicit coverage gaps. Figures represent principal with distinct evidence populations.
- The verifier checks complete monetary literals against the original source, requires calculation evidence for aggregate coverage and checks structured field and identity bindings. Hosted synthesis accepts cited verbatim findings within byte and output-token budgets and uses the same verifier. General semantic entailment, policy adjudication and contradiction discovery remain limited to the checks described here.
- The React Flow graph queries one revision-bound neighborhood at a time and links edge and alias evidence to the existing drawer. The timeline filters explicit UTC events by category and date, and keeps document dates, unzoned values and detected conflicts outside the ordered events. The analytics workspace uses the existing read-only SQL validator for both SQL and log relations.
- Case exports are generated on demand in the browser. Markdown and pdfmake use the same report sections, including full contributing evidence, exact rendered amounts, coverage gaps and the dataset revision. The workspace uses native meters for verified financial points and loads the PDF engine on demand.
- The audit of the broad chargeback question measured 0.941 seconds on one uncached local run and 0.003 seconds on a same-process repeat. The old response took 9.078 seconds in its reproduction. These are individual timings on one Windows CPU, not a latency benchmark. Schema discovery is reused by content fingerprint and pipeline version, and source indexes were reused without a rebuild.
- The Phase 2 retrieval comparison selected `rerank24`. Recall@10 and Recall@20 were 1.00 on the development, holdout and official sets. MRR@10 was 1.00, 0.722 and 1.00 respectively. The pinned encoder revision is `ea104dacec62c0de699686887e3f920caeb4f3e3`. The pinned reranker revision is `a09144355adeed5f58c8ed011d209bf8ee5a1fec`. These are retrieval metrics and measure target discovery separately from answer quality.
- The existing independent investigation benchmark remained 10/10 complete. It found 16/16 target citations and resolved 35/35 claim links, with zero rejected candidates. The five new checks covered a scoped financial aggregate and security, fraud, compliance and operations lookups. Their independently checked values and citations all matched.

### Part 4.2 files

| Files or directories | Change |
| --- | --- |
| `backend/nexustrace/money.py`, `backend/nexustrace/analytics/payment.py` | Complete INR token checks, grouped payment queries and two-scope reconciliation |
| `backend/nexustrace/investigation.py`, `answers.py`, `qa.py`, `retrieval/coverage.py`, `retrieval/search.py` | Field bindings, conservative component coverage, bounded synthesis, deduplication and safe excerpt boundaries |
| `backend/nexustrace/api.py`, `providers.py`, `graph.py`, `analytics/catalog.py` | Local graph and analytics routes, provider checks and fallback, and snapshot-bound catalog reuse |
| `frontend/src/components/`, `frontend/src/lib/`, `frontend/src/app/` and frontend npm manifests | Graph, timeline, analytics, structured reports, PDF and Markdown exports, provider controls and same-origin integration |
| `frontend/tests/advanced.spec.ts`, `tests/test_phase42.py`, `tests/test_api.py`, `evaluation/phase42_smoke.py` | Advanced UI, financial correctness, provider contracts and source-checked questions |
| `.env.example`, `README.md`, `AGENTS.md`, `docs/phase-3.md`, `docs/phase-4-progress.md` | Provider setup, API documents, project rules and handover |

### Part 4.2 verification commands

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m unittest discover -s tests
& $python -m evaluation.phase42_smoke
& $python -m evaluation.compare --out data/evaluation/phase42-retrieval.json
& $python -m evaluation.investigation_compare --split independent --out data/evaluation/phase42-independent.json
& $python -m scripts.verify_dataset
Set-Location .\frontend
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run build
npm.cmd run test:e2e -- tests/workspace.spec.ts
npm.cmd run test:e2e -- tests/advanced.spec.ts
```

The advanced suite writes `chargeback.pdf` and `chargeback.md` under `frontend/test-results`. The PDF acceptance check additionally used the Python environment's `pdfplumber` to extract text and `pypdfium2` to render all 11 pages. The financial scope and source check used the original gateway CSV, read-only SQLite database and cited communications.

### Vertex AI Gemini follow-up

The provider is configured for Vertex project `nexustrace-rag-quest`, location `global`, and model `gemini-3.5-flash`. Generation uses the pinned official SDK, ADC, JSON-schema output, a 4,000-token output cap, bounded retries and per-request/investigation deadlines. The Gemini planner may select only existing allowlisted local tools; SQL execution, graph retrieval and financial totals remain local. Generated claims must quote retrieved evidence and cite IDs from the active dataset revision. The local service remains the default.

The user confirmed hosted evidence processing is authorized for the competition dataset. The backend sends the question for planning and up to 12 selected excerpts, each capped at 1,200 characters and 24 KB total, after email, formatted-phone and credential redaction. Source paths, row metadata and citation labels are excluded. This does not grant data redistribution rights. ADC remained backend-only.

#### Live results

The bounded end-to-end smoke used provider timeout 30 seconds, zero retries, investigation timeout 180 seconds, one investigation iteration, 12 local tool calls and 24 evidence rows. Results are reported only when `provider_used=gemini`, `planner=gemini` and the expected provider-call count were present.

| Case | Result |
| --- | --- |
| Official creator payout question | Gemini planner and synthesis completed in 34.43 seconds. All 3 target citations were present, with 14 verified claims and zero rejected claims. Overall status was `partial`; it was not presented as fully resolved. |
| Official bucket/security question | No successful answer. A generated quote failed exact-source validation, so the claim was rejected and the investigation returned an explicit provider error rather than a Gemini success or silent local fallback. |
| Failed chargeback reversal total | Gemini planner and synthesis completed in 16.49 seconds. The deterministic gateway total was 50,150,000 paise across 7 distinct transactions; the ledger total was 60,228,800 paise, with 36 ledger-only rows. Row-sum and evidence-lineage checks matched. Status correctly remained `partial` because the source populations differ and final recovery is unresolved. |
| Unseen holdout incident question | Vertex returned HTTP 504. No answer or citation result was reported. |
| Local fallback | With a simulated Vertex HTTP 503, the API executed the actual local investigation engine. It returned `provider_used=local`, an explicit warning, an answered status and 5 verified local claims. |
| Model metadata | Confirmed access to `gemini-3.5-flash` in `global`; the metadata request contained no question or evidence. |

#### Focused verification and reproduction

Final focused backend checks passed: `test_phase42.py` 10/10, `test_qa.py` 19/19 and `test_api.py` 10/10. These are targeted suites only; the full backend suite, full browser suite and benchmarks were not rerun. Earlier frontend lint and typecheck results remain from the Part 4.2 work.

```powershell
$python = '.\.venv\Scripts\python.exe'
$env:NEXUSTRACE_VERTEX_PROJECT = 'nexustrace-rag-quest'
$env:NEXUSTRACE_VERTEX_LOCATION = 'global'
$env:NEXUSTRACE_GEMINI_MODEL = 'gemini-3.5-flash'
$env:NEXUSTRACE_PROVIDER_TIMEOUT = '30'
$env:NEXUSTRACE_PROVIDER_RETRIES = '0'
$env:NEXUSTRACE_INVESTIGATION_TIMEOUT = '180'
& $python -c "from backend.nexustrace.providers import configured; configured('gemini').probe(); print('Vertex model access confirmed')"
& $python -m unittest discover -s tests -p 'test_phase42.py' -v
& $python -m unittest discover -s tests -p 'test_qa.py' -v
& $python -m unittest discover -s tests -p 'test_api.py' -v
```

For regular local startup, keep `NEXUSTRACE_PROVIDER=local` and start the backend/frontend using the commands in [README.md](../README.md#advanced-investigation-tools). For a hosted run, explicitly select Gemini in the workspace or set the backend provider to `gemini`; set `NEXUSTRACE_ALLOW_HOSTED=1` in the frontend process. The metadata probe does not test text generation. If the owner encounters an API-disabled or permission error, the README contains the exact owner-executed `gcloud services enable` and `gcloud projects add-iam-policy-binding` commands; no such change was necessary during this work.

#### Remaining limitations and next action

One official answer failed strict quote validation and one unseen request hit a transient Vertex 504. The local fallback is explicit and verified, but a full-quality Gemini result for those two paths is still unverified. The live smoke used stricter iteration/tool limits than the normal service configuration; the default multi-iteration hosted workload was not live-verified. Keep local mode as the default. The next action is for the owner to decide whether to authorize a narrowly scoped follow-up on those provider failures; stop here and leave comprehensive evaluation, deployment and Part 4.3 for a separate request.

## Part 4.1 · Core frontend and backend integration

Part 4.1 is complete and meets its acceptance criteria. Implementation started from `3345402` (`v0.3.0`). The active raw checkout and evidence store use revision `3cfed5eebc228d1e5873160a139c9e3eee271046`.

## Implementation

- Completed the responsive workspace with dashboard, investigation modes, evidence explorer, in-tab history, and settings and service status. The dashboard displays the active store's 52,389 indexed records, 44 source files, nine evidence categories and 200,504 exact identifier links.
- Integrated Quick Answer, Deep Investigation and Case Report with the existing offline engine. The workspace shows actual processing state, structured findings, unresolved items, completed tool activity and backend errors. Follow-ups can carry a cited native identifier, prioritizing one named in the preceding question.
- Made claim citations and contributing SQL rows interactive. The original-source drawer checks the ID, citation and revision. It presents the physical locator, original excerpt, source fields where available and snapshot provenance. The explorer searches and filters through the existing retrieval API.
- Part 4.1 verification is finished. Advanced graph and timeline interaction, report export, major provider changes and the 60-question evaluation are pending for subsequent parts.

## Architecture decisions

- The Next.js App Router workspace uses TypeScript, Tailwind, Lucide, semantic HTML controls and native dialogs. The root client provider owns service state, active conversation, recent questions and the current citation. The frontend uses system fonts and disables Next.js telemetry.
- Browser requests use the Next.js same-origin relay. The relay allows specific methods and paths, checks loopback Host and browser Origin, requires JSON for posts, limits bodies to 64 KiB and applies a 150-second upstream deadline. FastAPI keeps its own request guards. Workspace investigations explicitly select the local provider.
- `GET /api/stats` reads the committed evidence snapshot. `GET /api/evidence/{evidence_id}?include_fields=true` adds original timestamps and native row, message or log fields. The existing detail response stays compatible when that option is omitted. Evidence IDs and original citation labels remain unchanged.
- History holds the latest 30 questions and their results in memory while the tab is open. Questions, results and original-source excerpts are absent from browser persistence. The evidence preview shows up to 8,000 characters of excerpt text, plus physical source coordinates and recorded fields.

## Verification

Verified on Windows with Node.js `26.13.0`, the existing Python 3.12 environment and headless Microsoft Edge. The Windows execution sandbox denied the fixture suite's temporary-directory access and the Next.js build worker. The equivalent commands passed with the required execution approvals.

| Check | Result |
| --- | --- |
| Python unittest discovery | 84 passed, including the original 82 and two added endpoint tests |
| Windows lockfile install | `npm.cmd ci --offline --no-audit` passed using the populated npm cache. npm emitted an ESLint 9 deprecation notice. |
| Frontend lint and TypeScript | Passed |
| Next.js production build | Passed, including five frontend paths and the local API relay |
| Playwright on production Next.js and real FastAPI | 7 passed in 1.3 minutes |
| Actual dataset verifier | 44 files and 52,389 records matched the original sources |
| Layout | 390 px browser viewport checked for page-level overflow. Desktop capture inspected at 1,440 × 1,000. |

The browser suite exercised all three modes, clipboard, context references, restored history, source-type filters, a missing-evidence response, cancellation and the loopback proxy guards. It opened seven originals through the UI across document, SQL, email, Slack and log sources.

| Official question | Mode | Supported components | Claim links resolved against the response register | Expected originals opened | Backend time |
| --- | --- | ---: | ---: | ---: | ---: |
| Q3 creator payout | Deep Investigation | 3/3 | 21/21 | 3/3 | 25.83 s |
| PII and SDK exposure | Case Report | 3/3 | 15/15 | 3/3 | 24.25 s |

Both answers had zero unresolved components. The browser checks assert expected finding text and open all six target citations against the original sources. These measurements cover answer components and citation resolution. Semantic support remains a separate review task.

## Known limits

- No blocking defects were observed in the verified workflows. The backend returns a synchronous result, so the UI shows server processing followed by completed tool activity. Cancellation ends the browser wait while bounded backend work may finish.
- History resets when the page reloads. Original document evidence is shown as an excerpt with its source path and physical page or section. The UI uses backend-reported policy comparisons as review signals.
- Verification reused the prepared offline backend and dataset. Hosted providers and a fresh Python setup were outside this part's verification.

## Exact Windows commands

From the repository root, use one PowerShell terminal for FastAPI.

```powershell
$env:NEXUSTRACE_PROVIDER = 'local'
& .\.venv\Scripts\python.exe -m backend.nexustrace serve --host 127.0.0.1 --port 8000
```

From the repository root in another PowerShell terminal, start Next.js and open `http://127.0.0.1:3000`.

```powershell
Set-Location .\frontend
npm.cmd ci
npm.cmd run dev
```

Use `npm.cmd run build` and `npm.cmd run start` for production mode. Set `NEXUSTRACE_BACKEND_URL` to the intended literal loopback HTTP origin in the frontend terminal if the backend uses a different port. Follow the preparation commands in [README.md](../README.md) if the dataset or indexes are absent.

```powershell
# From the repository root
& .\.venv\Scripts\python.exe -m unittest discover -s tests
& .\.venv\Scripts\python.exe -m scripts.verify_dataset
Set-Location .\frontend
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run build
npm.cmd run test:e2e
```

## Files changed

| Paths | Purpose |
| --- | --- |
| `frontend/src/app/`, `frontend/src/components/` | Routed workspace, local relay entry point, dashboard, investigation and report views, evidence UI, history and settings |
| `frontend/src/lib/` | API contracts, client, formatting, environment defaults and controlled upstream forwarding |
| `frontend/package.json`, `frontend/package-lock.json`, `frontend/next.config.ts`, `frontend/tsconfig.json`, `frontend/eslint.config.mjs`, `frontend/postcss.config.mjs` | Locked frontend toolchain and configuration |
| `frontend/playwright.config.ts`, `frontend/tests/workspace.spec.ts` | Production browser and proxy integration checks against local data |
| `backend/nexustrace/api.py`, `tests/test_api.py` | Snapshot statistics, opt-in original fields and API coverage |
| `README.md`, `AGENTS.md`, `.gitignore`, `docs/phase-4-progress.md` | Startup, project rules, ignored outputs and handover |

## Historical handoff

The Part 4.1 browser suite and investigation response served as the integration baseline for Part 4.2.
