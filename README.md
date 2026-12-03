# NexusTrace

NexusTrace v0.3.0 searches the MWI enterprise dataset, answers questions with citations, runs read-only analytics and performs bounded multi-source investigations. The Phase 1 evidence store contains **44 files and 52,389 records**. Phase 2 adds local neural retrieval, an evidence-backed graph, and SQL and log tools. Phase 3 adds iterative investigation, claim checks and a loopback-only API. Local functions work without provider credentials after the initial dependency and model downloads.

## Start the Phase 2 foundation

From the repository root in PowerShell, upgrade the environment and fetch the pinned CPU models. A completed Phase 1 store is reusable. On a fresh checkout, use `-FetchDataset` with setup and run `ingest` once before building either index.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
$python = '.\.venv\Scripts\python.exe'
& $python -m scripts.fetch_models
& $python -m backend.nexustrace index-dense
& $python -m backend.nexustrace graph-build
& $python -m backend.nexustrace retrieve "monthly uptime credits" --source-type document --limit 3
& $python -m backend.nexustrace retrieve "self-service agency reporting" --source-type email --thread-context
& $python -m backend.nexustrace ask "Who leads project PRJ-12?"
& $python -m backend.nexustrace text-to-sql "How many projects are there where status is DELAYED?"
& $python -m backend.nexustrace log-query "SELECT txn_id, event_type, line_number FROM log_payment_gateway ORDER BY line_number LIMIT 3"
& $python -m backend.nexustrace entity "U-011"
& $python -m backend.nexustrace expand "PRJ-12" --limit 5
```

`schema` lists the discovered SQL and log relations. `sql` and `log-query` accept positional parameters as a JSON array with `--params`. `ask` returns a structured calculation for supported numerical and direct lookup questions. For narrative questions it returns cited local excerpts, or synthesizes an answer when a hosted provider is explicitly selected. For provider selection, SQL examples, local question grammar and provenance details, see the [Phase 2 technical guide](docs/phase-2.md).

## Run an investigation

The bounded investigator decomposes questions, searches across source families, follows evidence-backed graph and SQL links, checks claim citations and returns coverage gaps. It supports `deep`, `case_report` and `quick` modes:

```powershell
& $python -m backend.nexustrace investigate "Which creator received a major Q3 payout despite failing mandatory onboarding requirements? How much was paid, and who approved it?" --mode deep
& $python -m backend.nexustrace investigate "Which bucket caused the PII and SDK exposure, what files were inside, and which security standard did it violate?" --mode case_report
& $python -m backend.nexustrace serve
```

The unauthenticated API binds to loopback only. It exposes `/health`, `POST /api/ask`, `POST /api/investigations`, `POST /api/evidence/search` and `GET /api/evidence/{evidence_id}`. See the [Phase 3 guide](docs/phase-3.md) before exposing evidence or selecting a hosted provider.

## Start the local investigation workspace

Part 4.1 uses Node.js 22 or later and the existing Python 3.12 environment, ingested dataset, pinned CPU models, semantic index and graph index. For a fresh checkout, run Phase 1 setup with `-FetchDataset`, then `ingest` and the Phase 2 model and index commands in this README. Initial dependency and model downloads need network access. The running workspace uses the local engine and requires no hosted credentials.

From the repository root, start FastAPI in one PowerShell terminal.

```powershell
$env:NEXUSTRACE_PROVIDER = 'local'
& .\.venv\Scripts\python.exe -m backend.nexustrace serve --host 127.0.0.1 --port 8000
```

In a second PowerShell terminal, start Next.js.

```powershell
Set-Location .\frontend
npm.cmd ci
npm.cmd run dev
```

Open [the local NexusTrace workspace](http://127.0.0.1:3000). Use `npm.cmd run build` followed by `npm.cmd run start` to run the production build. Stop each service with `Ctrl+C`. Both commands bind the frontend to `127.0.0.1`.

Set `$env:NEXUSTRACE_BACKEND_URL = 'http://127.0.0.1:8001'` before launching Next.js if FastAPI is listening on port `8001`. The proxy accepts a literal loopback HTTP origin. It forwards an allowlist of routes, including `GET /api/stats` for the dashboard. Questions, answers and evidence previews stay in tab memory and expire when the workspace reloads. Canceling a request stops the browser from waiting. The backend run can continue within its existing limits.

Run the frontend checks from `frontend`. On Windows the browser suite uses installed Microsoft Edge, starts its own production frontend and FastAPI on ports `3011` and `8011`, and reads the same local data. On other platforms install Playwright Chromium with `npx playwright install chromium`.

```powershell
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run build
npm.cmd run test:e2e
```

See the [Phase 4 handover](docs/phase-4-progress.md) for current results, architecture and limits.

## Advanced investigation tools

The Entity graph searches exact identifiers or aliases and expands the current revision's recorded relationships. Analytics runs bounded read-only SQL over the discovered source and log relations with positional JSON parameters and cited result rows. Case Report shows the incident timeline, calculations, policy review and accountability evidence. Its PDF and Markdown downloads include the evidence register, unresolved items and limitations.

The workspace starts in local mode. OpenAI and Claude remain optional API-key providers. Gemini uses the official Google Gen AI Python SDK with Vertex AI and Application Default Credentials (ADC); it does not use a Gemini API key. The initial Vertex model is `gemini-3.5-flash`.

```powershell
# Run once only if local ADC is not already configured.
gcloud auth application-default login

# Backend terminal, from the repository root.
$env:NEXUSTRACE_VERTEX_PROJECT = 'nexustrace-rag-quest'
$env:NEXUSTRACE_VERTEX_LOCATION = 'global'
$env:NEXUSTRACE_GEMINI_MODEL = 'gemini-3.5-flash'
$env:NEXUSTRACE_PROVIDER = 'gemini'
$env:NEXUSTRACE_PROVIDER_TIMEOUT = '45'
$env:NEXUSTRACE_PROVIDER_RETRIES = '1'
$env:NEXUSTRACE_INVESTIGATION_TIMEOUT = '180'
& .\.venv\Scripts\python.exe -c "from backend.nexustrace.providers import configured; configured('gemini').probe(); print('Vertex model access confirmed')"
& .\.venv\Scripts\python.exe -m backend.nexustrace serve --host 127.0.0.1 --port 8000
```

The SDK uses ADC on the backend; no credential file or access token is stored in this repository. The Vertex project and model are passed explicitly, so changing `gcloud config set project` is unnecessary. In the **frontend** terminal, enable hosted selection and start the workspace:

```powershell
$env:NEXUSTRACE_ALLOW_HOSTED = '1'
Set-Location .\frontend
npm.cmd run dev
```

In **Settings → Hosted provider status**, **Check model access** performs a metadata-only request with no question or evidence. Select Gemini under **Investigate** to run a hosted investigation. Gemini plans the question, decomposition, search scope and allowlisted tool selection before local retrieval and analysis. It then synthesizes from a bounded set of relevant excerpts. SQL, graph expansion and financial calculations remain local and deterministic. The answer displays the actual provider and model; any local fallback is explicitly labelled.

The backend sends the question for planning and up to 12 selected evidence excerpts (at most 1,200 characters each and 24 KB total) for synthesis. Email addresses, formatted phone numbers and obvious credential values are redacted; source paths, row metadata and citation labels are not sent. Gemini output is schema-constrained, capped at 4,000 output tokens and checked against the exact retrieved passages before any claim is accepted. The owner confirmed competition permission for this bounded, redacted hosted evidence processing. The dataset README has no license file or explicit redistribution grant; this confirmation does not grant redistribution rights.

**Vertex verification status:** model metadata access was confirmed for `nexustrace-rag-quest` / `global` / `gemini-3.5-flash`. The bounded live smoke used a 180-second investigation deadline, one iteration, at most 12 local tool calls, a 30-second provider deadline and zero retries. One official investigation completed with all 3 target citations and 14 verified claims (overall status: partial). The failed-chargeback investigation completed with deterministic total 50,150,000 paise across 7 gateway transactions; the wider ledger population totaled 60,228,800 paise, with 36 ledger-only rows, so the result correctly remained partial. The second official question's generated quote failed exact-source validation, and one unseen holdout request received Vertex HTTP 504; neither was reported as a successful Gemini answer. An explicit simulated-503 API test ran the real local engine and returned 5 verified claims with `provider_used=local` and a visible warning. Live success is therefore confirmed for the planner, one official question and the financial path, but not for every hosted request.

Focused checks, from the repository root:

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m unittest discover -s tests -p 'test_phase42.py' -v
& $python -m unittest discover -s tests -p 'test_qa.py' -v
& $python -m unittest discover -s tests -p 'test_api.py' -v
```

For a bounded live investigation smoke in PowerShell, after setting the Vertex variables above:

```powershell
$env:NEXUSTRACE_PROVIDER_TIMEOUT = '30'
$env:NEXUSTRACE_PROVIDER_RETRIES = '0'
& $python -c "from backend.nexustrace.investigation import Investigator; from backend.nexustrace.providers import configured; r=Investigator(provider=configured('gemini'), timeout_seconds=180, max_iterations=1, max_tool_calls=12, max_evidence=24, cache_ttl_seconds=0).run('Which creator received a major Q3 payout despite failing mandatory onboarding requirements? How much was paid, and who approved it?', mode='deep'); print(r['provider_used'], r['provider_model'], r['status'], r['provider_calls'])"
```

The bounded smoke settings above are verification limits, not the workspace defaults. A provider validation failure or timeout remains an explicit upstream error unless the request opts into offline fallback; a fallback response identifies the local engine and includes its warning.

If Vertex reports that its API is disabled, a project administrator can enable it:

```powershell
gcloud services enable aiplatform.googleapis.com --project=nexustrace-rag-quest
```

If credentials lack access, an authorized administrator can grant `roles/aiplatform.user` to the local ADC user or the Cloud Run runtime service account (replace the principal with the intended identity):

```powershell
gcloud projects add-iam-policy-binding nexustrace-rag-quest --member="user:YOUR_GOOGLE_ACCOUNT_EMAIL" --role="roles/aiplatform.user"
gcloud projects add-iam-policy-binding nexustrace-rag-quest --member="serviceAccount:YOUR_CLOUD_RUN_SERVICE_ACCOUNT" --role="roles/aiplatform.user"
```

These are owner-executed recovery commands; NexusTrace does not enable APIs, change IAM, or create cloud resources. For OpenAI use `OPENAI_API_KEY` and `NEXUSTRACE_OPENAI_MODEL`; for Claude use `ANTHROPIC_API_KEY` and `NEXUSTRACE_ANTHROPIC_MODEL`.

Part 4.2 verification and the focused cross-domain smoke command are documented in the [Phase 4 handover](docs/phase-4-progress.md).

Run `& $python -m unittest discover -s tests` for regression tests, `& $python -m evaluation.compare` for retrieval metrics, `& $python -m evaluation.answer_compare` for baseline Q&A, and `& $python -m evaluation.investigation_compare` for investigation completeness, citation recall and abstention. The [Phase 2 report](docs/phase-2-report.md) and [Phase 3 report](docs/phase-3-report.md) record measured results and limitations.

## Phase 1 setup and source inspection

Use 64-bit CPython 3.12 with the Windows Python launcher, Git and PowerShell. Run from the repository root, including in the VS Code terminal. Setup installs pinned parser dependencies and checks SQLite FTS5 support. The optional dataset step reuses a matching clean checkout or clones the pinned revision into `data/raw/mwi_dataset`.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -FetchDataset
$python = '.\.venv\Scripts\python.exe'
& $python -m backend.nexustrace audit
& $python -m backend.nexustrace ingest
& $python -m backend.nexustrace search "escalation" --limit 5
& $python -m backend.nexustrace lookup "PRJ-05" --limit 5
$hits = & $python -m backend.nexustrace lookup "PRJ-05" --limit 1 | ConvertFrom-Json
& $python -m backend.nexustrace inspect $hits[0].evidence_id
```

In VS Code, select `.venv\Scripts\python.exe` as the project interpreter. On another platform, create a Python 3.12 virtual environment, install `requirements.txt`, and run the same Python modules. The verified setup is Windows x64. The package also defines a `nexustrace` console entry point for users who install the project itself.

## Evidence foundation commands

| Command | Output and behavior |
| --- | --- |
| `audit` | Reads every dataset file, validates records and writes `data/processed/audit.json` and `data/processed/data-dictionary.json`. Includes sizes, SHA-256, per-file counts, timestamp bounds, issues, actual SQL DDL, key/index definitions and storage-class profiles. |
| `ingest` | Performs one complete transactional rebuild, validates the index and publishes `data/indexes/evidence.sqlite3` and `data/processed/ingestion-manifest.json`. Repeating it on identical inputs produces identical evidence. |
| `search "two terms"` | Bounded, ranked SQLite FTS5 results. Space-separated terms are combined with AND. Each term is literal, including hyphenated sequences. |
| `lookup "identifier"` | Case-sensitive exact lookup with direct source-ID hits first, followed by records containing that identifier. Use `--limit` and `--offset` to page either search command. |
| `inspect ev_…` | Verifies the raw checkout and reopens the original locator. Returns full text, citation, relative path, checksum, identifiers, metadata, source timestamp and dataset revision. |

Commands print JSON to standard output. A successful empty search returns `[]`. Errors have a nonzero exit code. On a rejected ingest, inspect `data/processed/rejected-ingestion.json` for filenames, row locators and reasons. The previous successful snapshot remains available.

For alternate locations, supply `--dataset`, `--store` or `--reports` **after** the applicable subcommand. Each subcommand lists its options with `--help`. The corresponding environment variables are `NEXUSTRACE_DATASET`, `NEXUSTRACE_STORE` and `NEXUSTRACE_REPORTS`. PowerShell reads assignments such as `$env:NEXUSTRACE_STORE='D:\indexes\evidence.sqlite3'`. The .env example documents these names. The CLI reads the process environment. Output paths must be outside the dataset.

## Validation

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pip check
& $python -m unittest discover -s tests -v
& $python -m scripts.verify_dataset
```

The fixture suite covers parsers, search, exact boundaries, failures, rollback, idempotence and original-source previews. The release verifier requires an ingested copy of the pinned dataset. It checks all indexed locators against original bytes, JSON objects, PDF pages, DOCX parts or SQLite rows and emits a digest of the logical evidence. Running ingest and the verifier twice lets you compare independent builds. Digests reflect the local raw checkout and parser versions.

## Documentation

- [Dataset inventory and checksums](docs/dataset-inventory.md)
- [Architecture, schema and citation contract](docs/architecture.md)
- [Project conventions and phase boundaries](AGENTS.md)

Run `audit` to generate the machine-readable SQLite data dictionary and per-file source profiles in `data/processed`.

The source is pinned to `3cfed5eebc228d1e5873160a139c9e3eee271046`. The pinned tree contains no license file or explicit redistribution grant in its README. Keep raw files, excerpts containing personal data, generated reports and indexes local. Obtain the data directly from the [official repository](https://github.com/Application-Club-MNNIT/mwi_dataset/tree/3cfed5eebc228d1e5873160a139c9e3eee271046).
