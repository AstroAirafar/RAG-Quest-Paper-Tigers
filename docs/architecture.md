# Phase 1 architecture

This is the persistent evidence contract introduced in Phase 1 and preserved by v0.3.0. The [Phase 2 technical guide](phase-2.md) describes the indexes and tools layered on this snapshot; the [Phase 3 guide](phase-3.md) describes investigation and API behavior.

NexusTrace builds a versioned, local SQLite snapshot from an immutable dataset checkout. All five CLI operations run in one Python process. Readers stream log records and SQL rows. The directory and message JSON arrays fit in memory at this revision. SQLite holds the evidence, exact index, full-text index and authoritative ingestion manifest in a single transaction.

```mermaid
flowchart LR
    RAW[Raw checkout] --> INV[Inventory and SHA-256]
    INV --> PARSE[Source adapters]
    PARSE --> REC[Typed records and issues]
    REC --> AUDIT[Audit and schema reports]
    REC --> VALID[Count and locator validation]
    VALID --> DB[(SQLite evidence snapshot)]
    DB --> FTS[FTS5 keyword search]
    DB --> EXACT[Exact identifier lookup]
    DB --> PREVIEW[Original-source inspection]
    RAW --> PREVIEW
```

## Components

| Module | Responsibility |
| --- | --- |
| `sources.py` | Enumerate every non-Git file, detect links and unsupported sources, hash physical bytes, inspect Git read-only, route paths and guard output locations. |
| `adapters/database.py` | Discover ordinary tables, PKs, FKs, indexes and views, profile actual SQLite storage classes, emit typed rows and identify their event-time fields. |
| `adapters/documents.py` | Extract physical PDF pages and structured tables, DOCX body blocks and header/footer parts, Markdown headings and TXT line ranges. Parse root README and attachment files. |
| `adapters/comms.py` | Validate JSON objects and preserve native fields, email threads, attachment references, Slack directory mappings and channel-scoped thread parents. |
| `adapters/logs.py` | Decode physical text events, CSV data rows and JSON-lines objects. Retain original text, line numbers, typed fields and explicitly denominated amounts. |
| `model.py` | Define the reader contract, stable evidence ID, ISO time normalization and extraction of literal identifier mentions. |
| `pipeline.py` | Build audit manifests, check record reconciliation, detect duplicate/missing locators and unresolved communication references, drive transactional indexing and original preview. |
| `store.py` | Create and recognize the internal database, publish complete snapshots, run FTS5/BM25 and exact lookups under read transactions. |
| `cli.py` | Validate command arguments, return JSON, report failures with an exit status and export reports. |

## Evidence and identity

Every adapter implements `parse(root, relative_path)` and yields a `Record` or a located `Issue`. A future indexer can consume the same record stream. Subsequent readers can reuse the committed snapshot and its revision without reopening the source during search.

| Persisted field | Meaning |
| --- | --- |
| `evidence_id` | `ev_` plus SHA-256 over canonical UTF-8 JSON containing the dataset revision, repository-relative POSIX path and typed locator. Stable across identical rebuilds. |
| `source_type`, `source_path`, `source_id` | Source family, exact file path and native identifier or documented section/line address. A source ID may occur in multiple files or SQL tables. |
| `locator`, `citation` | Machine-readable coordinates and the human-readable citation derived from them. |
| `timestamp_raw`, `timestamp_utc` | Original source timestamp and explicitly zoned ISO time converted to UTC. A date-only or unzoned source value stays available in the raw field with a null UTC value. |
| `text` | Search and preview text of the cited unit. Structured objects have a readable representation. Metadata retains their native fields. |
| `metadata` | Source-specific provenance and original fields, including raw communication objects, SQL values, table cells, document properties, parsed log fields and explicit relationship context. |
| `entities` | Exact keys associated with this record, including the source ID, adapter-provided identifiers and recognized literal mentions. Multiple keys may refer to one record. |
| `dataset_revision` | Snapshot-wide field persisted once in the manifest and returned with original-source previews. Clean Git inputs use HEAD. Unversioned directories use a SHA-256 content identity. |

SQL monetary values retain native numeric types and explicit INR field names. CSV monetary values retain their original string and a decimal representation labeled INR. A null, an empty string, a zero and a missing timestamp remain distinguishable in source metadata. Fields such as a project target date or a viewer creation date remain attached to their original object.

## Citation resolution

| Original unit | Address |
| --- | --- |
| PDF | One-based physical page. `[DOC: filename#p2]` |
| DOCX | Inclusive one-based body-block range in `word/document.xml` or an actual header/footer part name. `[DOC: filename#b2-5]` |
| Markdown, TXT, attachments | Section with inclusive one-based source line range. `[DOC: filename#L3-L8]` |
| SQLite | Table and declared PK values. `[SQL: table:key]` |
| Email, Slack message | Native message ID. `[EMAIL: id]` and `[SLACK: id]` |
| Slack directories | `[SLACK_USER: id]` and `[SLACK_CHANNEL: id]` identify objects without official message citations. |
| Log | Original filename and one-based first physical line. `[LOG: filename:line]`. CSV includes the end line in its locator for multiline records. |

`inspect` resolves the evidence ID against the selected store, checks the raw dataset revision and fingerprint, reopens the specified file and compares the original unit's text and metadata with the stored values. Durable citation resolution uses the path and typed locator alongside the citation label. The raw dataset is required for this command.

## Validation and storage

1. Enumerate the source tree, including unexpected files. Record byte lengths, extensions, SHA-256, adapter selection and revision. A Git checkout with missing, extra or changed files fails the strict gate. An unversioned directory can be audited as its own snapshot.
2. Count SQL rows, communication objects and logical log records independently of adapter output. Audit reports distinguish recovered rows, rejected rows, unsupported files and container failures. PDF pages and document sections are validated by fixtures and the pinned-release verifier.
3. Enforce a unique revision/path/locator address. Reject empty evidence, duplicate locators, malformed required fields, unresolved explicit attachment/directory/parent references and declared FK violations. Re-hash the tree after the scan to detect changes.
4. Acquire a SQLite write transaction, rebuild `evidence` and the `exact(identifier,item)` B-tree, then rebuild the external-content FTS5 index. Check stored row counts, FTS5 external-content integrity, SQLite structure and internal foreign keys before committing. The write transaction covers the scan and all index changes. A failure rolls back the attempted rebuild.
5. Store the authoritative manifest inside the database transaction. Export JSON reports after commit using temporary files and atomic renames. These local JSON exports can be regenerated. A filesystem error exporting reports after commit is reported by the CLI.

The store uses an application ID and schema version to protect unrelated databases. Search uses FTS5's Unicode tokenizer and BM25. A case-sensitive binary B-tree implements complete identifier matching independently of punctuation tokenization. Parameterized queries and a deterministic tie break keep pagination stable on the same snapshot. Source readers never execute SQL supplied by data or users.

## Operating limits

The indexer intentionally uses a full rebuild. Original-source inspection checks the dataset fingerprint and scans the selected source to its locator. This trades preview latency for integrity and keeps the store independent of a machine's absolute paths. FTS5 ranks lexical matches. Exact lookup supports native keys and recognized literal forms. Relevance on unseen competition questions requires a separate evaluation milestone.
