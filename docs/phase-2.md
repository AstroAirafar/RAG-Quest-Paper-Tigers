# Phase 2 technical guide

The v0.1.0 SQLite evidence store is the source of truth. The vector index and graph are separately rebuildable SQLite files under `data/indexes` and `data/graph`. Existing v0.1.0 snapshots can be queried directly. After an ingest or model change, rebuild the affected sidecars. Each reader checks its snapshot binding before serving results. Model weights, generated data and credentials stay outside Git.

## Retrieval

| Stage | Implementation |
| --- | --- |
| Encode | Pinned INT8 BGE-small-en-v1.5, ONNX Runtime CPU, normalized CLS output, 384 dimensions. The fetch script checks the model SHA-256 and tokenizer Git blob hash. |
| Segment | Preserve original PDF page, document section or message boundaries. Split long units into 448 tokenizer wordpieces with 64 overlapping wordpieces. Store exact parent character offsets and the evidence ID. |
| Search | Exact cosine over little-endian float32 vector BLOBs, FTS5/BM25 over the entire evidence store and case-sensitive identifier matches. Source type, path, date interval and exact entity filters apply to candidate generation. |
| Rank | Fuse channel ranks with reciprocal rank fusion. The measured default uses 30 candidates per channel, RRF constant 20 and a 24-candidate cross-encoder pool. Respect a larger explicit output limit. Score query/passage pairs with MS MARCO MiniLM-L-6-v2, collapse duplicate parent IDs, preserve native exact-ID hits and diversify by source type. |
| Context | Optionally return up to three chronologically ordered relatives per hit. Email uses thread ID. Slack uses the original message or its channel-scoped, resolved parent. Each context item carries its own citation. |

The pinned dataset has 1,889 dense-indexed parents and 1,956 vectors. Documents, attachments, email, Slack, directories, the dataset README and non-transaction SQL records participate in semantic search. All 48,000 log events and 2,500 transaction rows participate in lexical/exact retrieval and structured queries. Exact cosine is practical for this small narrative corpus and avoids a vector service in Windows setup. Larger corpora may need an approximate nearest-neighbor index. Published CPU assets are pinned in [models.py](../backend/nexustrace/retrieval/models.py).

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m backend.nexustrace retrieve "availability credits" --mode dense --source-type document
& $py -m backend.nexustrace retrieve "rotation" --source-type slack --thread-context --start-utc "2026-07-01T00:00:00Z"
& $py -m backend.nexustrace retrieve "PRJ-12" --mode exact --limit 5 --offset 5
```

## SQL, logs and calculations

`schema` reads the source dictionary from the committed manifest, discovers log field names from normalized records and returns source paths, columns, data types, keys and counts. This release exposes **11 enterprise tables and six log relations**. Log relations are named `log_auth_access`, `log_cloud_acl_audit`, `log_gifting_events`, `log_moderation_audit`, `log_payment_gateway` and `log_rtmp_ingest`. Each includes `source_path`, `line_number`, `end_line_number` and `raw_text`. Missing fields in heterogeneous event types become null.

The executor opens the persistent evidence snapshot read-only and materializes only referenced source relations as temporary SQLite tables. SQLGlot parses one SELECT or nonrecursive CTE statement, checks an allowlist and adds internal lineage columns. The SQLite authorizer allows reads of the selected temporary tables and approved functions. The query connection enables query-only mode, disables double-quoted string fallback and limits expressions, statement structure, values, time, result rows and evidence scope. Its deadline covers schema discovery, materialization of referenced relations and query execution. It accepts up to three explicit joins per SELECT, four CTEs, 500 returned rows and 60,000 unique contributing source rows. A progress handler interrupts overly costly SQLite work. SQL outside the supported grammar fails with a diagnostic.

Each result contains the SQL, bound parameters, revision, returned values, truncation flag, per-result evidence IDs and a deduplicated source register. For groups, provenance covers input rows in the joined and filtered group, including rows with null measures. An empty count has an empty source list. Joined rows can repeat a financial transaction. Use the grain appropriate to the business question.

| Function | Semantics |
| --- | --- |
| `INR_PAISE(value)` | Convert an INR amount with at most two meaningful fractional digits to integer paise. Null remains null. |
| `INR_SUM(value)` | Sum non-null INR inputs in integer paise and return a two-decimal rupee string. |
| `INR_SUM_BY(key,value)` | Count each transaction key once within a group. Reject conflicting amounts for the same key and missing keys. |

To inspect a transaction and its gateway events while avoiding repeated settlement amounts:

```powershell
$query = 'SELECT t.txn_id, COUNT(*) AS events, INR_SUM_BY(t.txn_id,t.amount_inr) AS rupees FROM transactions t JOIN log_payment_gateway g ON t.txn_id=g.txn_id WHERE t.txn_id=? GROUP BY t.txn_id'
& $py -m backend.nexustrace sql $query --params '[\"<transaction-id>\"]'
```

The `--params` value passed to Python must be valid JSON. PowerShell 7's native argument passing accepts the literal `'["<transaction-id>"]'`. Windows PowerShell 5.1's legacy argument passing can require escaping the embedded double quotes as shown. Programmatic callers can pass a Python list directly to `analytics.query`.

The local text-to-SQL grammar supports table counts, one explicit comparison, numeric summaries, primary-key field lookups and declared lead/owner/approver relationships. It validates table and column names against the current catalog and binds values separately. For example:

```text
How many projects are there where status is DELAYED?
What is the total net INR for payouts where status is PAID?
What is the department for project PRJ-12?
Who leads project PRJ-12?
```

Unsupported local wording returns an explicit diagnostic. Selecting a hosted provider enables broader schema-to-SQL translation. Every generated statement goes through the same validator and bounded executor.

## Entity graph

`graph-build` records entities, aliases, evidence occurrences and directed edges in a transaction. Directory and ledger keys establish identities. Source field semantics establish relationships such as creator-to-agency, project-to-lead and payout-to-approver. Email senders, attachment links, Slack users and channels, log fields and document mentions remain linked to their own records. A structured edge stores its supporting evidence ID. An alias-based edge also records the source used for the mapping. An S3 object is identified by its full URI. A basename can have multiple candidate objects.

`entity` performs case-folded, whitespace-normalized exact alias resolution. `expand` accepts a native ID, unambiguous alias or evidence ID. It retrieves directly related records, one-hop support and source-diverse occurrences. An ambiguous alias returns the choices. Co-occurrence and an observed IP address do not establish authorization or human attribution.

## Baseline Q&A and providers

`ask` routes supported numerical and direct relationship questions through structured analytics. Other questions use hybrid retrieval and optional graph and thread context. Multi-part questions add source-filtered email, Slack and document candidates, then link mentioned native IDs to their SQL rows. Incident questions can add object-read log rows only when the original event matches the referenced bucket, object, actor and date; transaction questions can add matching gateway events. Registry-entry questions can use a unique top-ranked SQL row of the corresponding relation type. Structured answers expose requested source fields and unresolved components rather than filling gaps by inference.

Single-part narrative questions use verbatim excerpts from a retrieved source. These responses have status `excerpts`, not a claim that every requested part was answered. Before returning a local or hosted answer, the application checks that retrieved evidence contains named entities in the question; if not, it abstains. The source list remains available for inspection.

Run the local answer-status and cited-source comparison separately from retrieval ranking:

```powershell
& $py -m evaluation.answer_compare
```

This evaluates the holdout and official labels in `evaluation/questions.json`, reports structured `answered` status separately from gold-citation recall, and includes three unanswerable checks. It does not emit answer text or tune production behavior.

Hosted synthesis is optional. Choose `--provider openai|anthropic|gemini` and `--model <model-id>`, or set `NEXUSTRACE_PROVIDER` and `NEXUSTRACE_MODEL`. Set the corresponding `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` in the process environment. Hosted Q&A transmits the question and bounded source passages. Hosted SQL planning transmits the question and discovered schema. Use `--provider local` to keep a run offline. The application validates returned support IDs and verbatim quotes, then renders citations from the evidence store. Quote matching verifies provenance. Claim entailment remains a distinct evaluation task.

The transports implement the [OpenAI Chat Completions API](https://platform.openai.com/docs/api-reference/chat/create), [Claude Messages API](https://platform.claude.com/docs/en/api/messages/create) and [Gemini generateContent API](https://ai.google.dev/api/generate-content). Model selection is explicit because model availability varies by account.
