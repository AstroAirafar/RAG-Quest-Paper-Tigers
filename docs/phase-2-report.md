# Phase 2 development report

NexusTrace v0.2.0 extends the tagged v0.1.0 implementation at `43d0a55`. Verification ran on Windows x64 with Python 3.12 and the pinned MWI snapshot at `3cfed5eebc228d1e5873160a139c9e3eee271046`. Both neural models ran locally on CPU. All **47 automated tests passed**, including the model-backed retrieval test, and `pip check` reported no broken requirements. The dataset verifier compared all **52,389 evidence records across 44 files** with their original SQL, JSON, log, PDF, DOCX and text sources. The existing evidence, semantic and graph snapshots were reused; ingestion and index rebuilds were intentionally avoided.

## Delivered

| Component | Verified result |
| --- | --- |
| Persistent semantic search | 1,956 normalized, 384-dimensional vector chunks from 1,889 narrative, directory and selected SQL parent records. Every chunk points to original text offsets. High-volume log events and transaction rows remain fully available through lexical/exact retrieval and structured analytics; they are not duplicated into the dense index. |
| Hybrid retrieval | Filtered BM25, exact and cosine channels, reciprocal rank fusion, cross-encoder reranking, parent-record deduplication, source diversity and cited thread context. |
| Structured analytics | Dynamic catalog of 11 SQL and 6 log relations. Bounded SELECT/CTE, joins, grouping, positional parameters, deterministic INR arithmetic and per-output source-row lineage. |
| Entity graph | 21,376 entities, 21,992 aliases, 16,017 supported edges and 260,184 occurrences. Graph evidence covers all 52,389 source records. |
| Baseline Q&A | Offline cited extracts and deterministic structured answers, with cross-source SQL/log coverage for supported relations, explicit missing facets and named-entity abstention. GPT, Claude and Gemini transports validate returned evidence IDs and verbatim quotations; live provider calls were not made. |

## Retrieval evaluation

The [evaluation set](../evaluation/questions.json) contains eight development questions, six independent holdout questions and two official multi-source samples. Each development and holdout question has one inspected target citation. Each official question has three. Every label resolves to exactly one record in the pinned snapshot. Labels are intentionally limited to these targets, so additional relevant passages can appear without earning credit.

Recall@k measures the fraction of a question’s target citations found in the first k results, averaged across questions. MRR@10 measures the reciprocal rank of its first target in the first ten. Time is median elapsed retrieval time in the development run, including local scoring. Chunk hits mapping to the same parent count once.

| Development configuration | Recall@10 | Recall@20 | MRR@10 | Median seconds |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 1.000 | 1.000 | 0.664 | 0.015 |
| BGE cosine | 0.875 | 0.875 | 0.580 | 0.051 |
| Exact + BM25 + cosine, RRF 60 | 1.000 | 1.000 | 0.792 | 0.068 |
| Hybrid + 40-candidate cross-encoder, RRF 60 | 1.000 | 1.000 | 1.000 | 3.277 |
| **Hybrid + 24-candidate cross-encoder, RRF 20** | **1.000** | **1.000** | **1.000** | **1.708** |

The selected hybrid configuration tied the larger reranker pool on development relevance and had lower median latency. Holdout target ranks remained **1, 2, 1, 2, 3 and 1**: **Recall@10 1.000 and MRR@10 0.722**. The source-aware retriever returned the official targets at ranks **1, 2 and 3 for each sample**, giving **Recall@10 1.000 and MRR@10 1.000**. This official result includes source-filtered communication/document retrieval and linked native SQL/log evidence; it is not the standalone global ranker result reported in the earlier audit. The tiny labeled set does not establish competition-wide retrieval reliability.

The official sample questions were not used to select retrieval settings; configuration selection uses development questions only. Holdout and official labels resolve uniquely in the pinned snapshot. Timing is one run per case with no cold/warm separation, so latency is indicative.

## Q&A and source verification

- **Official payout question.** The local answer returned `answered` with no missing components. Its cited claims include the payout and creator rows, the approver row, the contemporaneous email and Slack evidence, and the applicable policy passage. The integer-paise ledger calculation reconciled gross, fee and net before emitting the paid amount.
- **Official exposure question.** The local answer returned `answered` with no missing components. It cites the incident record, both matching successful object-read log events, the communication and the applicable security-standard passage. The files are associated with the incident only when bucket, object and event coordinates match.
- **Independent answer checks.** The separate [answer evaluator](../evaluation/answer_compare.py) measures structured completion and expected citation coverage without saving answer text. Both official cases were complete with all **6/6** official target citations. On holdout, **2/6** cases reached structured `answered` status; all **6/6** target citations were present. The other four outputs are exact source excerpts and were not counted as complete by this strict status metric, even where the excerpt contains the requested fact. Three unanswerable checks abstained with no claims. This gap is a real limitation in answer normalization, not a retrieval miss.
- **Independent structured questions.** Direct project-lead and filtered-count questions returned structured results. A grouped project-status query reconciled its grouped output to its source rows. These verify the local SQL path, not general natural-language answer accuracy.
- **Financial log join.** The transaction-to-gateway join, transaction-keyed sum and filtered event query ran against the local snapshot. The fixture suite independently verifies duplicate-event handling and preservation of row-level provenance. Dataset-specific transaction values and line contents are intentionally omitted from this Git-facing report.
- **Entity resolution.** Fixture tests verify ambiguous aliases remain distinct, source references resolve, and structured edges retain evidence. Real-record checks confirmed the payout’s `approved_by` and `payee` edges resolve to original SQL rows, and bucket-to-object relationships resolve to original log evidence. These samples do not constitute manual semantic review of every graph edge.

The retrieval evaluator records the dataset revision, pinned model revisions and asset digests, runtime versions, candidate-pool size and one-pass timing protocol in the ignored local report. The answer evaluator deliberately records only statuses and citation counts, not restricted source text or answer values.

## Scope and limitations

Semantic indexing intentionally excludes individual log events and transaction rows; both remain searchable/queryable through their specialized paths. Local text-to-SQL recognizes a bounded grammar; broader natural-language SQL requires an accessible hosted model or explicit SQL. Hosted transports passed API-shaped contract and failure tests, but live calls and a fresh isolated dependency installation were not verified. Holdout structured answer completion is **2/6**, despite **6/6** citation recall; baseline narrative answers can remain excerpts. A matching quotation verifies provenance, not semantic entailment. These results support a Phase 2 milestone, not an assurance of general answer accuracy. Iterative investigation remains Phase 3.

**Completion estimate: 85%.** Local retrieval, analytics, graph, Q&A and regression requirements are implemented and tested; the remaining uncertainty is broad answer completeness, live hosted-provider behavior and clean-environment installation.

## Reproduce

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m scripts.fetch_models
& $py -m backend.nexustrace index-dense
& $py -m backend.nexustrace graph-build
& $py -m unittest discover -s tests
& $py -m evaluation.compare
& $py -m evaluation.answer_compare
& $py -m scripts.verify_dataset
& $py -m backend.nexustrace ask "Who leads project PRJ-12?"
```

The retrieval evaluator writes per-question ranks, timings and configurations to ignored local data. The answer evaluator prints aggregate statuses and citation counts without emitting answer text. Rebuilding the dense index or graph is only needed after evidence/schema/model changes; neither was required for this verification. The [technical guide](phase-2.md) includes CLI, SQL and provider examples. The working tree remains uncommitted and unpushed.

Suggested commit message: `feat: implement hybrid RAG and evidence-backed intelligence tools`.
