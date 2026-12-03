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
