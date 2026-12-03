# NexusTrace

## Enterprise Intelligence and Investigation Platform

**Team Paper Tigers** | **RAG Quest 2026, MNNIT Allahabad**<br>
[GitHub repository](https://github.com/AstroAirafar/RAG-Quest-Paper-Tigers) | [Official MWI dataset](https://github.com/Application-Club-MNNIT/mwi_dataset)

**Latest repository tag:** `v1.0.0-rc.1` (release candidate). The Python distribution metadata still reports `0.3.0`, and the frontend package reports `0.4.0`; those package versions have not been synchronized with the latest Git tag.

NexusTrace helps investigators work across structured records, communications, policy documents and operational logs without treating a fluent answer as proof. It combines local hybrid retrieval with bounded investigation, validated read-only analytics, evidence-backed relationships and source-linked claims. Financial totals use deterministic integer-paise calculations with contributing-row lineage.

Unlike a conventional RAG chatbot that retrieves a few passages and paraphrases them, NexusTrace can break a question into components, search multiple source families, follow native identifiers through local tools, report unresolved evidence and link claims back to original records. Its orchestration is bounded rather than autonomous: hosted models cannot execute arbitrary tools or SQL. NexusTrace is a competition project, not a production-certified decision system.

## Contents

- [Prerequisites](#prerequisites)
- [Fresh-clone Quick Start](#fresh-clone-quick-start)
- [Features and verification status](#features-and-verification-status)
- [System architecture](#system-architecture)
- [Technology stack](#technology-stack)
- [Dataset overview](#dataset-overview)
- [AI provider configuration](#ai-provider-configuration)
- [Application usage](#application-usage)
- [CLI reference](#cli-reference)
- [Repository structure](#repository-structure)
- [Testing and evaluation](#testing-and-evaluation)
- [Troubleshooting](#troubleshooting)
- [Security, data use, and limitations](#security-data-use-and-limitations)
- [Team and documentation](#team-and-documentation)

## Prerequisites

### Required for a fresh Windows setup

- 64-bit Windows with PowerShell.
- CPython 3.12 and the Windows Python launcher (`py -3.12`). The setup script creates `.venv`.
- Git, used to clone both repositories and check out the pinned dataset revision.
- Node.js 22 or later with npm. Node.js 26.13.0 was used in the recorded Windows workspace verification.
- Internet access for the initial clone, Python and npm packages, dataset checkout, and pinned model downloads.
- A modern browser. Microsoft Edge was used for the recorded Windows browser tests.

### Optional

- Google Cloud CLI, a Google Cloud project, billing, Vertex AI access and ADC are needed only for Vertex AI Gemini.
- An OpenAI API key or Anthropic API key is needed only for that provider.
- No hosted AI credentials are required for the local engine.

The local application is offline with respect to AI inference after setup. Initial package, dataset and model downloads still require internet access.

## Fresh-clone Quick Start

The following is the complete first-time setup for a Windows laptop. It fetches the pinned public dataset, builds the evidence store and derived indexes, installs frontend dependencies, then runs the workspace in local mode. No API key, Google Cloud project or personal filesystem path is required.

### 1. Clone the project

```powershell
git clone https://github.com/AstroAirafar/RAG-Quest-Paper-Tigers.git
Set-Location .\RAG-Quest-Paper-Tigers
```

### 2. Create the Python environment, install backend dependencies, and fetch the dataset

Run once from the repository root. The script uses Python 3.12, installs pinned requirements, checks SQLite FTS5 and the CPU runtime, and fetches the dataset at its pinned Git revision.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -FetchDataset
```

If PowerShell blocks the script, the command above applies execution-policy bypass only to that process; it does not change the machine-wide policy.

### 3. Audit and ingest the source data

Run once after the dataset is available. Audit writes the source inventory and data dictionary. Ingest builds the versioned SQLite evidence snapshot.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m backend.nexustrace audit
& $python -m backend.nexustrace ingest
```

### 4. Download the pinned local models and build derived indexes

Run once after ingestion. The downloader verifies the pinned model asset digests. The dense search index and graph are derived sidecars; they do not replace the original evidence store.

```powershell
& $python -m scripts.fetch_models
& $python -m backend.nexustrace index-dense
& $python -m backend.nexustrace graph-build
```

### 5. Install frontend dependencies

Run once, from the repository root:

```powershell
Set-Location .\frontend
npm.cmd ci
```

### 6. Start the backend and frontend

Start the backend in one PowerShell terminal, from the repository root:

```powershell
Set-Location .\RAG-Quest-Paper-Tigers
$env:NEXUSTRACE_PROVIDER = 'local'
& .\.venv\Scripts\python.exe -m backend.nexustrace serve --host 127.0.0.1 --port 8000
```

Start the frontend in a second terminal, also from the repository root:

```powershell
Set-Location .\RAG-Quest-Paper-Tigers\frontend
npm.cmd run dev
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000).

### Stop and restart

Press `Ctrl+C` in each terminal to stop its service. Dataset download, audit, ingestion, model download and index creation are one-time setup steps; their output persists locally. To restart later, repeat only the backend and frontend start commands. Re-run ingestion and rebuild affected indexes only after the underlying dataset, parser, schema or model changes.

The backend health endpoint is [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health). The API intentionally has no root page, so `http://127.0.0.1:8000/` may return HTTP 404 while the service is working.

## Features and verification status

| Capability | What it does | Status |
| --- | --- | --- |
| Agentic Hybrid RAG | Runs a bounded investigation plan over existing search and analytics tools; it is not an unrestricted autonomous agent. | Implemented; local workflows have prior verification. |
| Semantic and keyword retrieval | Combines FTS5/BM25, exact identifier candidates and local dense retrieval. | Implemented; pinned CPU assets and prior retrieval evaluations are documented below. |
| Cross-encoder reranking | Reranks a bounded candidate pool with a local MS MARCO cross-encoder. | Implemented and evaluated on the labeled development, holdout and official retrieval sets. |
| Multi-hop investigations | Iteratively covers question components, source families and evidence-linked native identifiers within iteration, tool, evidence and time budgets. | Implemented; broad hosted reliability remains partially verified. |
| Text-to-SQL and structured analytics | Supports a bounded local natural-language grammar and optional hosted schema-to-SQL planning. All generated SQL passes the same read-only validator. | Implemented; SQL execution stays local. |
| Structured log analytics | Exposes discovered log relations with physical line numbers and row-level provenance. | Implemented and covered by local tests. |
| Deterministic financial calculations | Reconciles supported gateway and ledger scopes using integer paise, declared grain and row lineage. Population differences, contradictions and unresolved recovery remain visible. | Implemented; selected calculations were checked against the source snapshot. |
| Evidence-backed knowledge graph | Resolves identifiers and aliases and displays source-backed relationships with their identity basis. | Implemented; graph and evidence remain revision-bound. |
| Interactive incident timelines | Orders explicitly zoned UTC events and keeps date-only, unzoned or conflicting timestamps outside confirmed event order. | Implemented in the workspace. |
| Claim and citation checks | Resolves evidence IDs and citation labels and checks supplied quotations, lexical support and structured calculation lineage. | Implemented; these checks do not prove semantic entailment. |
| Quick Answer, Deep Investigation and Case Report | Selects a direct lookup, bounded cross-source investigation or structured review report. | Implemented in the local workspace. |
| Evidence explorer and interactive citations | Searches the active snapshot, filters by source type and opens a citation- and revision-checked source drawer. | Implemented in the workspace. |
| Financial analytics and report exports | Shows calculation lineage, scope and gaps; exports the same investigation response to PDF or Markdown. | Implemented in the workspace. |
| Vertex AI Gemini | Uses ADC for planning and bounded evidence synthesis; deterministic analytics stays local. | Integrated; metadata and selected live paths verified, with failures and limitations listed in [Testing and evaluation](#testing-and-evaluation). |
| OpenAI and Anthropic | Optional hosted transports selected by explicit provider and model configuration. | Implemented adapters and contract tests; live end-to-end integrations are unverified. |
| Offline local engine | Runs retrieval, analytics, graph exploration and investigations without external AI inference. | Default provider; historical local tests and explicit fallback checks are documented below. |

No answer is guaranteed to be correct for every question. Review original evidence and unresolved components before relying on material findings.

## System architecture

```mermaid
flowchart LR
    subgraph Browser["Browser workspace"]
        UI["Next.js UI<br/>Dashboard, investigations, evidence, graph, analytics"]
        EXPORT["PDF / Markdown report export"]
        UI --> EXPORT
    end

    subgraph Local["Loopback-only local services"]
        PROXY["Next.js same-origin proxy<br/>route allowlist and request bounds"]
        API["FastAPI API<br/>Host / Origin checks"]
        ORCH["Bounded investigation orchestrator"]
        RET["Hybrid retrieval<br/>FTS5 + exact IDs + dense vectors + reranker"]
        SQL["Read-only SQL and log analytics"]
        GRAPH["Revision-bound evidence graph"]
        QA["Local Q&A and deterministic calculations"]
        VERIFY["Evidence / citation / lineage checks"]
        STORE[("SQLite evidence snapshot")]
        SIDE["Derived semantic and graph indexes"]
        UI --> PROXY --> API --> ORCH
        ORCH --> RET
        ORCH --> SQL
        ORCH --> GRAPH
        ORCH --> QA
        RET --> STORE
        RET --> SIDE
        SQL --> STORE
        GRAPH --> SIDE
        GRAPH --> STORE
        QA --> STORE
        RET --> VERIFY
        SQL --> VERIFY
        GRAPH --> VERIFY
        QA --> VERIFY
        VERIFY --> API
        API --> UI
        VERIFY --> EXPORT
    end

    subgraph Optional["Optional hosted inference"]
        PLAN["Question planning and decomposition"]
        SYNTH["Bounded evidence synthesis"]
        GEMINI["Vertex AI Gemini"]
        OPENAI["OpenAI"]
        ANTHROPIC["Anthropic"]
        GEMINI --> PLAN
        OPENAI --> PLAN
        ANTHROPIC --> PLAN
        GEMINI --> SYNTH
        OPENAI --> SYNTH
        ANTHROPIC --> SYNTH
    end
    ORCH -. "only when explicitly selected" .-> PLAN
    ORCH -. "bounded excerpts after local retrieval" .-> SYNTH
    PLAN -. "allowlisted plan; no arbitrary SQL/tools" .-> ORCH
    SYNTH -. "candidate claims checked locally" .-> VERIFY

    RAW["Pinned original dataset<br/>SQL, documents, email, logs, Slack"]
    RAW --> INGEST["Audit and transactional ingestion"]
    INGEST --> STORE
    INGEST --> SIDE
```

The evidence SQLite database is authoritative. Dense vectors and graph tables are rebuildable sidecars tied to the dataset revision. Hosted models do not access the raw dataset or execute tools; only the question and bounded, redacted evidence excerpts needed for the selected request are sent. PDF and Markdown exports are generated in the browser from the same structured investigation response.

## Technology stack

| Area | Technologies |
| --- | --- |
| Frontend | Next.js 16.5, React 19.3, TypeScript 5.9, Tailwind CSS 4.3 |
| Backend | CPython 3.12, FastAPI 0.165, Uvicorn 0.55 |
| AI providers | Official Google Gen AI Python SDK 3.7 with Vertex AI and ADC; optional OpenAI Chat Completions and Anthropic Messages API transports |
| Local retrieval | SQLite FTS5, NumPy, ONNX Runtime 1.22, tokenizers; pinned BGE-small-en-v1.5 encoder and MS MARCO MiniLM-L-6-v2 cross-encoder |
| Database and source parsing | SQLite, SQLGlot, pdfplumber, python-docx |
| Analytics | Validated read-only SQLite queries, positional parameters, source-row lineage and exact integer-paise helpers |
| Visualization and exports | React Flow (`@xyflow/react`), Lucide, pdfmake, browser-generated Markdown |
| Cloud integration | Vertex AI through the Google Gen AI SDK and Application Default Credentials; no Gemini API key |
| Testing | Python `unittest`, FastAPI test client, Playwright, Microsoft Edge on verified Windows runs |

Direct Python dependencies are pinned in [pyproject.toml](pyproject.toml) and [requirements.txt](requirements.txt). Frontend dependencies are locked in [frontend/package-lock.json](frontend/package-lock.json).

## Dataset overview

NexusTrace uses the official [MWI dataset](https://github.com/Application-Club-MNNIT/mwi_dataset) pinned to revision `3cfed5eebc228d1e5873160a139c9e3eee271046`. The recorded inventory verified **44 original files** and **52,389 addressable evidence units**:

| Source family | Files | Indexed evidence units |
| --- | ---: | ---: |
| Documents, including the dataset README | 31 | 165 |
| Enterprise SQLite database | 1 | 3,299 |
| Email and attachments | 3 | 208 |
| Operational logs | 6 | 48,000 |
| Slack messages and directories | 3 | 717 |
| **Total** | **44** | **52,389** |

The active workspace dashboard reads statistics from the selected evidence snapshot. The Part 4 handover records 200,504 exact identifier links and nine indexed evidence types for the verified snapshot. The exact record counts may differ when a user builds a different dataset revision.

The dataset includes sensitive enterprise-like communications and records. Its pinned tree has no license file or explicit redistribution grant. Fetch it directly from the official repository; do not commit or redistribute raw data, personal-data excerpts, generated evidence stores or reports. Anyone enabling hosted inference must independently confirm permission to transmit selected excerpts to that provider. The current integration redacts email addresses, phone patterns and credential-like values, but redaction is not a substitute for authorization.

See the [dataset inventory](docs/dataset-inventory.md) for file-level counts, locators, checksums and data interpretation notes.

## AI provider configuration

The workspace starts with the local engine selected. Hosted providers are optional and require explicit backend configuration. In the UI, set `NEXUSTRACE_ALLOW_HOSTED=1` in the **frontend** process to expose hosted selection; choose the provider in the investigation form. Provider credentials stay in the backend process environment and must not be committed.

| Provider | Credentials | Internet and inference cost | Supported path | Verification status |
| --- | --- | --- | --- | --- |
| Local | None | No external inference; setup/downloads need internet | Local retrieval, investigation, read-only analytics, graph and deterministic calculations | Default provider; historical regression and local fallback checks passed |
| Vertex AI Gemini | ADC, project access and Vertex AI API | Internet; requests use the project's Vertex AI billing | Planning, bounded synthesis and hosted Q&A; tools and calculations remain local | Metadata access confirmed; selected live paths passed, but two live cases did not complete successfully |
| OpenAI | `OPENAI_API_KEY` | Internet; API usage billed separately by OpenAI | Hosted planning/synthesis and supported hosted Q&A / schema planning | Transport contracts tested; live end-to-end use unverified |
| Anthropic | `ANTHROPIC_API_KEY` | Internet; API usage billed separately by Anthropic | Hosted planning/synthesis and supported hosted Q&A / schema planning | Transport contracts tested; live end-to-end use unverified |

ChatGPT, Claude and Copilot subscriptions do not automatically include separate API usage credits. Check each provider's current API billing terms before enabling hosted use.

### Local engine

Local mode requires no API key or external AI inference. It is the default in the workspace and API. For CLI usage, either leave `NEXUSTRACE_PROVIDER` unset or set it to `local`:

```powershell
$env:NEXUSTRACE_PROVIDER = 'local'
& .\.venv\Scripts\python.exe -m backend.nexustrace investigate "Who leads project PRJ-12?" --mode quick
```

The local dense encoder and reranker run on CPU after their one-time downloads. The local language path uses deterministic lookup, calculations, excerpts and bounded rules; it is not a local generative LLM.

### Google Cloud Vertex AI Gemini

The repository currently configures `gemini-3.5-flash`, `global`, and the example project `nexustrace-rag-quest`. The latest live model-metadata check confirmed access to that model. Other users must use their own Google Cloud project or receive appropriate permissions from the owner of the example project.

1. Install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) and sign in to a Google Cloud account.
2. Create or select a project in Google Cloud Console and link an eligible billing account. Vertex usage may incur charges; promotional credits and eligibility depend on the account.
3. Enable the Vertex AI API. A project owner or administrator can run:

   ```powershell
   $project = 'YOUR_GOOGLE_CLOUD_PROJECT_ID'
   gcloud services enable aiplatform.googleapis.com --project=$project
   ```

4. Have an authorized project administrator grant the calling identity `roles/aiplatform.user`. If the project returns a `serviceusage.services.use` permission error, the administrator may also need to grant `roles/serviceusage.serviceUsageConsumer`. Replace the placeholders and run only with project-owner approval:

   ```powershell
   $project = 'YOUR_GOOGLE_CLOUD_PROJECT_ID'
   $member = 'user:YOUR_GOOGLE_ACCOUNT_EMAIL'
   gcloud projects add-iam-policy-binding $project --member=$member --role=roles/aiplatform.user
   gcloud projects add-iam-policy-binding $project --member=$member --role=roles/serviceusage.serviceUsageConsumer
   ```

   For a hosted runtime such as Cloud Run, grant the roles to its runtime service account instead of a user. Do not send or commit ADC JSON files, private keys or personal credentials.

5. Configure local ADC once:

   ```powershell
   gcloud auth application-default login
   ```

6. In the **backend** PowerShell process, configure Vertex. Use your own project ID, an available location, and the model ID enabled for that project:

   ```powershell
   $env:NEXUSTRACE_VERTEX_PROJECT = 'YOUR_GOOGLE_CLOUD_PROJECT_ID'
   $env:NEXUSTRACE_VERTEX_LOCATION = 'global'
   $env:NEXUSTRACE_GEMINI_MODEL = 'gemini-3.5-flash'
   $env:NEXUSTRACE_PROVIDER_TIMEOUT = '45'
   $env:NEXUSTRACE_PROVIDER_RETRIES = '1'
   ```

   `NEXUSTRACE_GEMINI_MODEL` defaults to `gemini-3.5-flash`; `NEXUSTRACE_VERTEX_PROJECT` and `NEXUSTRACE_VERTEX_LOCATION` are required for Gemini. Changing `gcloud config set project` is not required because the SDK receives the project explicitly.

7. Check model metadata. This probe sends no question or evidence:

   ```powershell
   & .\.venv\Scripts\python.exe -c "from backend.nexustrace.providers import configured; configured('gemini').probe(); print('Vertex model access confirmed')"
   ```

8. Start the backend using the [Quick Start](#fresh-clone-quick-start) command. In the separate frontend process, enable hosted selection and start Next.js:

   ```powershell
   $env:NEXUSTRACE_ALLOW_HOSTED = '1'
   Set-Location .\frontend
   npm.cmd run dev
   ```

9. Open Settings and check model access, then select **Gemini (Vertex AI)** in the investigation workspace. The settings probe is metadata-only; it does not verify generation. The result identifies the actual provider and model. A failed hosted call may use the local engine only through the explicit workspace fallback, which displays a warning and `provider_used=local`.

The currently verified example configuration is `nexustrace-rag-quest`; generic setup should use `YOUR_GOOGLE_CLOUD_PROJECT_ID`. The application does not create projects, enable APIs, change IAM, link billing or modify other cloud resources.

### OpenAI

Create an API key in the [OpenAI API platform](https://platform.openai.com/api-keys). API key usage is billed separately from ChatGPT subscriptions. Select a model ID available to your API account.

Set these variables in the **backend** PowerShell process; keep the key out of source control:

```powershell
$env:OPENAI_API_KEY = 'YOUR_OPENAI_API_KEY'
$env:NEXUSTRACE_OPENAI_MODEL = 'YOUR_OPENAI_MODEL_ID'
$env:NEXUSTRACE_PROVIDER = 'openai'
```

Start the backend, set `NEXUSTRACE_ALLOW_HOSTED=1` in the frontend process, start Next.js and select **GPT (OpenAI)** in the UI. **Live end-to-end OpenAI investigation has not been verified** in the project reports.

### Anthropic

Create an API key in the [Anthropic Console](https://console.anthropic.com/settings/keys). API usage is billed separately from Claude subscriptions. Select a model ID enabled for your account.

Set these variables in the **backend** PowerShell process; do not commit the key:

```powershell
$env:ANTHROPIC_API_KEY = 'YOUR_ANTHROPIC_API_KEY'
$env:NEXUSTRACE_ANTHROPIC_MODEL = 'YOUR_ANTHROPIC_MODEL_ID'
$env:NEXUSTRACE_PROVIDER = 'anthropic'
```

Start the backend, enable hosted selection in the frontend process and select **Claude (Anthropic)** in the investigation workspace. **Live end-to-end Anthropic investigation has not been verified** in the project reports.

## Application usage

| Workspace area | How to use it |
| --- | --- |
| Dashboard | Review counts from the active evidence snapshot, source inventory, dataset revision and suggested questions. |
| Investigation workspace | Submit a question, choose Quick Answer, Deep Investigation or Case Report, inspect status and open findings. |
| Quick Answer | Look up a fact, identifier or source. Supported SQL/financial questions use structured local analytics; narrative results may be cited excerpts. |
| Deep Investigation | Connect evidence across source families within the configured iteration, evidence, tool-call and time budgets. |
| Case Report | Organize findings, scope, calculations, timeline, policy-review candidates, accountability and unresolved issues. It does not make an automatic policy-violation finding. |
| Provider selection | The workspace defaults to Local. When hosted selection is enabled and a provider is configured, select it for an individual investigation. The actual provider and model appear with the result. |
| Follow-up questions | Ask a follow-up from a finding; the UI can include the cited native identifier as context. |
| Evidence explorer | Search the active snapshot by topic, phrase or native identifier and filter by source type. |
| Interactive citations | Select a citation to verify the evidence ID, citation label and dataset revision, then inspect the source locator, excerpt and recorded fields. Original verification is distinguished from an indexed preview. |
| Entity graph | Resolve an exact identifier or alias, expand a neighborhood, filter by relationship type and inspect edge and identity-basis evidence. |
| Incident timeline | Filter dated events by category and UTC date. Conflicting timestamps and dates without confirmed UTC remain outside ordered events. |
| Structured analytics | Inspect the discovered SQL/log schema, choose a relation, supply read-only SQL and positional JSON parameters, and review result-row lineage. |
| History | Reopen up to 30 questions and results held in the current browser session. History is not persistent across a page reload. |
| Settings | Inspect API health, revision and indexes, review provider availability, and run metadata-only hosted model checks. |
| Exports | In Case Report, export the current investigation response as PDF or Markdown. |

### Example questions

**Official competition samples**

- Which creator received a major Q3 payout despite failing mandatory onboarding requirements? How much was paid, and who approved it?
- Which bucket caused the PII and SDK exposure, what files were inside, and which security standard did it violate?

**Additional examples from the development and holdout question sets**

- Which service credits apply if a hosting vendor misses monthly uptime commitments?
- What must a legitimate rights-holder notice contain before a copyright complaint can be processed?
- Which project delivery date and department are recorded for PRJ-12?
- What is the response time for a live copyright removal on a moderator shift?
- Which incident registry entry records the Mumbai CDN edge cache miss spike?

These are supported examples, not guarantees. A result may be partial, insufficient or explicitly unresolved.

## CLI reference

Run commands from the repository root with `& $python -m backend.nexustrace <command>`, where `$python = '.\.venv\Scripts\python.exe'`.

| Command | Purpose |
| --- | --- |
| `audit`, `ingest` | Inspect the pinned source tree, write audit/data-dictionary reports and transactionally rebuild the evidence snapshot. |
| `search`, `lookup`, `inspect` | Search literal terms, resolve exact identifiers and reopen original records by evidence ID. |
| `index-dense`, `retrieve` | Build or query the local semantic index; retrieval modes include BM25, exact, dense and hybrid. |
| `schema`, `sql`, `log-query`, `text-to-sql` | Discover SQL/log relations, execute bounded read-only statements or translate supported questions. |
| `graph-build`, `entity`, `expand` | Build the revision-bound graph, resolve an entity and expand source-backed relationships. |
| `ask`, `investigate` | Run baseline Q&A or a Quick, Deep or Case Report workflow. Hosted provider selection is explicit. |
| `serve` | Start the loopback-only FastAPI service used by the workspace. |

Examples:

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m backend.nexustrace retrieve "monthly uptime credits" --source-type document --limit 3
& $python -m backend.nexustrace ask "Who leads project PRJ-12?"
& $python -m backend.nexustrace text-to-sql "How many projects are there where status is DELAYED?"
& $python -m backend.nexustrace log-query "SELECT txn_id, event_type, line_number FROM log_payment_gateway ORDER BY line_number LIMIT 3"
& $python -m backend.nexustrace entity "U-011"
& $python -m backend.nexustrace expand "PRJ-12" --limit 5
& $python -m backend.nexustrace investigate "Who approved payout PAY-8801?" --mode deep --provider local
```

`schema` shows the discovered SQL and log relations. `sql` and `log-query` accept positional values with `--params` as a JSON array. Use each command's `--help` for supported options.

## Repository structure

```text
backend/nexustrace/
  adapters/            Source readers for communications, databases, documents and logs
  analytics/            SQL/log catalog, read-only engine, language planner and finance logic
  retrieval/            Pinned model assets, dense index, hybrid search and CLI
  api.py                Loopback FastAPI routes and explicit provider fallback
  investigation.py      Bounded investigation orchestration and evidence checks
  graph.py              Revision-bound graph construction and queries
  pipeline.py           Audit, ingest, source verification and evidence snapshot building
  providers.py          Local/hosted provider configuration and transports
  qa.py, answers.py     Baseline Q&A and answer composition
  store.py, model.py    Evidence contract and SQLite store
frontend/
  src/app/              Next.js routes and same-origin local API proxy
  src/components/       Dashboard, investigation, evidence, graph, analytics and reports
  tests/                Core and advanced Playwright browser tests
scripts/                PowerShell setup and pinned dataset/model downloaders
evaluation/              Retrieval, answer, investigation and focused smoke evaluators
tests/                   Python unittest fixtures and regression suites
docs/                    Architecture, dataset inventory and phase reports
data/                    Local raw dataset and generated stores (gitignored)
AGENTS.md                Project invariants and development guidance
pyproject.toml           Python package metadata and direct dependencies
requirements.txt         Pinned Windows Python environment
```

Raw data, generated audit reports, evidence stores, semantic/graph indexes, downloaded model assets, virtual environments, npm build artifacts and credentials are excluded from Git by [.gitignore](.gitignore). They are created locally by setup and are not needed in a clone of the source repository.

## Testing and evaluation

The figures below are historical results from their named phase reports; they were not all rerun against the latest tag. Keep retrieval, answer completeness, citation recall, source verification and live provider status as separate measures.

| Snapshot or scope | Recorded verification |
| --- | --- |
| Dataset foundation | The pinned dataset verifier matched 44 original files and 52,389 evidence units. |
| Phase 2 (`v0.2.0`) | 47 automated tests passed and `pip check` passed. The selected `rerank24` retrieval configuration recorded Recall@10 of 1.000 on development, holdout and official sets; MRR@10 was 1.000, 0.722 and 1.000 respectively. The labeled set is small and does not establish general accuracy. |
| Phase 3 (`v0.3.0`) | 82 tests passed. The report recorded 2/2 official cases, 6/6 official target citations, 10/10 independent cases and 3/3 unanswerable abstentions for that evaluated snapshot. |
| Part 4.2 local workspace | The handover records 92 backend tests, lint, typecheck, production build and dataset verification. Seven core and three advanced browser workflows passed. |
| Current Vertex focused tests | `test_phase42.py` 10/10, `test_qa.py` 19/19 and `test_api.py` 10/10 passed as separate focused suites. They are not a newly run full backend suite. |

### Live Gemini checks

The recorded live smoke used a 180-second investigation limit, one iteration, at most 12 local tool calls, 24 evidence rows, a 30-second provider timeout and zero retries.

| Case | Recorded result |
| --- | --- |
| Official creator-payout question | Gemini planner and synthesis completed. All 3 expected citations were present; 14 claims passed automated checks. The answer status was `partial`, not complete. |
| Official bucket/security question | The generated quote did not match the cited source and was rejected. No successful Gemini answer was reported. |
| Failed chargeback reversal | Gemini planning/synthesis ran with deterministic financial calculation. Gateway total was 50,150,000 paise across 7 distinct transactions; ledger total was 60,228,800 paise, with 36 ledger-only rows. The calculation row sum and source lineage matched, and status remained `partial` because the populations differed and recovery remained unresolved. |
| One unseen holdout question | Vertex returned HTTP 504. No answer or citation result was reported. |
| Local fallback | A simulated provider HTTP 503 exercised the API with the real local engine. It returned `provider_used=local`, an explicit warning and 5 verified claims. |
| Model metadata | Access to `gemini-3.5-flash` in `global` was confirmed. The metadata check sends no question or evidence. |

These results verify selected Gemini paths, not all questions or the normal multi-iteration hosted workload. OpenAI and Anthropic live end-to-end use remains unverified. Comprehensive final evaluation and release certification are pending.

### Run the checks

From the repository root:

```powershell
$python = '.\.venv\Scripts\python.exe'

# Backend regression suite and source verification
& $python -m unittest discover -s tests -v
& $python -m scripts.verify_dataset

# Retrieval, answer and investigation evaluations
& $python -m evaluation.compare
& $python -m evaluation.answer_compare
& $python -m evaluation.investigation_compare --split all
& $python -m evaluation.investigation_compare --split independent
& $python -m evaluation.phase42_smoke

# Frontend checks and production browser tests
Set-Location .\frontend
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run build
npm.cmd run test:e2e -- tests/workspace.spec.ts
npm.cmd run test:e2e -- tests/advanced.spec.ts
```

The Playwright configuration starts local FastAPI and the production Next.js server on loopback ports 8011 and 3011. On Windows it uses installed Microsoft Edge. These comprehensive commands are provided for future evaluation; they were not run as part of this README-only update.

## Troubleshooting

| Problem | Resolution |
| --- | --- |
| `py` or Python 3.12 is not recognized | Install 64-bit CPython 3.12 and its Windows launcher. Check `py -0p`, then rerun the setup command from the repository root. |
| Python imports or packages are missing | Run `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1` from the root, then use `.\.venv\Scripts\python.exe`. |
| `node` or `npm` is not recognized | Install Node.js 22 or later, reopen PowerShell and verify `node --version` and `npm.cmd --version`. Use `npm.cmd` in Windows PowerShell. |
| Frontend dependencies are missing | From `frontend`, run `npm.cmd ci`. |
| Dataset not found or wrong revision | From the root, run setup with `-FetchDataset`. The downloader checks the pinned revision and refuses to reuse a modified checkout; inspect local changes rather than deleting them. |
| Evidence store was not generated | Confirm the dataset exists, then run `audit` followed by `ingest`. Read the JSON audit/rejected-ingestion report and CLI error before continuing. |
| Semantic index or graph is unavailable | Run `python -m scripts.fetch_models`, `python -m backend.nexustrace index-dense` and `python -m backend.nexustrace graph-build` from the root. Check `/health` for index availability. |
| Model download fails | Check network access to Hugging Face and retry `python -m scripts.fetch_models`. Downloads are pinned and checksum-verified; a checksum mismatch is an error, not a model to accept. |
| Workspace cannot connect to FastAPI | Keep the backend running on `127.0.0.1:8000`; check [the health route](http://127.0.0.1:8000/health). Restart the backend if needed. |
| API root returns HTTP 404 | This is expected: the API has no `/` page. Use `/health` or the frontend at port 3000. |
| Backend port is already in use | Start FastAPI on another loopback port, for example `& $python -m backend.nexustrace serve --host 127.0.0.1 --port 8001`, then set `$env:NEXUSTRACE_BACKEND_URL = 'http://127.0.0.1:8001'` in the frontend process before starting Next.js. |
| Frontend port is already in use | Start it on another port with `npm.cmd run dev -- --port 3001`, then open `http://127.0.0.1:3001`. |
| Vertex API is disabled | Ask the project administrator to enable `aiplatform.googleapis.com` for the configured project. The command is in [Vertex AI configuration](#google-cloud-vertex-ai-gemini); NexusTrace does not enable it. |
| ADC is unavailable or rejected | Run `gcloud auth application-default login` for the intended account. Confirm that account has access to the configured project; do not copy another person's credential file. |
| Vertex IAM permission error | Ask the project owner to grant the least required Vertex role to the correct user or runtime service account. Do not change IAM unless authorized. |
| Gemini model or location is invalid | Check `NEXUSTRACE_VERTEX_PROJECT`, `NEXUSTRACE_VERTEX_LOCATION` and `NEXUSTRACE_GEMINI_MODEL`; use an accessible Vertex model ID and location, then run the metadata-only model check. |
| OpenAI or Anthropic says a key is missing | Set `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` in the backend process and select a valid provider-specific model variable. Never put keys in Git or frontend variables. |
| Gemini timeout or HTTP 504 | The hosted service may be unavailable or slower than the configured deadlines. The UI can return an explicitly labeled local fallback; inspect `provider_warning` and do not describe that answer as Gemini-generated. |
| Hosted provider is unavailable in the UI | Set `NEXUSTRACE_ALLOW_HOSTED=1` in the frontend process, configure the provider credentials/ADC in the backend process and restart both services. Select the configured provider in the investigation form. |

## Security, data use, and limitations

- **Loopback only:** Next.js binds to `127.0.0.1`; FastAPI rejects non-loopback binds and validates Host/Origin. The local API is unauthenticated and is not suitable for exposure to a LAN or public internet.
- **Proxy controls:** Browser requests pass through a same-origin Next.js proxy with an upstream route/method allowlist, bounded request bodies and a 150-second timeout. FastAPI applies its own loopback and 64 KiB request-body checks.
- **Read-only analytics:** SQL is limited to validated read-only SELECT/CTE queries over allowlisted relations, positional parameters and execution/result budgets. Models do not submit arbitrary SQL or execute arbitrary tools.
- **Credential handling:** Hosted provider keys belong only in the backend process environment. Vertex uses ADC; no API key or credential JSON is required in the repository. `.env` and secret files are gitignored.
- **Hosted evidence:** A selected hosted provider receives the question and bounded excerpts after configured redaction. Source paths, row metadata and citation labels are not sent in synthesis payloads. Hosted requests require the operator's authorization for external processing.
- **Dataset terms:** The pinned dataset has no explicit redistribution grant in its repository tree. Keep the original data and generated records local and obtain data from the official source.
- **Evidence verification:** Citation resolution and exact/lexical quote checks establish provenance and source support, not semantic entailment. Review material claims in their original context.
- **Temporal and financial uncertainty:** Timezone-less or conflicting timestamps remain unresolved. Financial outputs distinguish event-backed principal from ledger labels, population gaps and unknown recovery; they are not automatically realized-loss estimates.
- **Provider reliability:** Gemini has only partial live verification; the official security quote validation failed and one holdout request returned HTTP 504. OpenAI and Anthropic live paths are unverified.
- **Fallback:** Workspace hosted requests opt into offline fallback through the controlled proxy. The UI identifies the actual provider and displays a warning. CLI provider errors are returned rather than silently converted into local success.
- **Evaluation:** Historical phase results are not a production certification. Comprehensive final evaluation and release preparation remain pending.

## Team and documentation

NexusTrace is developed by **Team Paper Tigers** for **RAG Quest 2026 at MNNIT Allahabad**.

- [Project repository](https://github.com/AstroAirafar/RAG-Quest-Paper-Tigers)
- [Official MWI dataset](https://github.com/Application-Club-MNNIT/mwi_dataset)
- [Architecture and provenance contract](docs/architecture.md)
- [Dataset inventory and checksums](docs/dataset-inventory.md)
- [Phase 2 technical guide](docs/phase-2.md) and [verification report](docs/phase-2-report.md)
- [Phase 3 implementation guide](docs/phase-3.md) and [verification report](docs/phase-3-report.md)
- [Phase 4 development handover and latest verification notes](docs/phase-4-progress.md)
- [Evaluation source](evaluation/) and [development/holdout/official question labels](evaluation/questions.json)
- [Contributor and project invariants](AGENTS.md)

The latest recorded Vertex status, execution commands and limitations are maintained in the [Phase 4 handover](docs/phase-4-progress.md). Comprehensive final evaluation is intentionally left for a separately authorized step.
