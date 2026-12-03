# Phase 3 verification and release readiness

Verification used the retained v0.3.0 working tree, Windows x64 CPython 3.12 and the local MWI snapshot at `3cfed5eebc228d1e5873160a139c9e3eee271046`. The existing 52,389-record evidence store, semantic index, CPU models and graph were reused.

## Implementation and corrections

| Area | Verified behavior |
| --- | --- |
| Investigation | Bounded quick, deep and case-report modes. Copilot's retained changes improved component decomposition, identity binding and source-qualified event selection. Native-key lookups reduce unnecessary source searches on structured questions. |
| Evidence verification | Claims use source-row references, verbatim excerpts or validated calculations. Explicit IDs constrain quote selection. Equivalent and contained excerpts are deduplicated. Claimant wording maps to the recorded claimant field. |
| Incident policy | The recorded incident severity selects the matching labelled acknowledgement and notification cells. Conflicting policy rows leave those values unresolved. Referenced provisions are retrieved from original documents. |
| Finance and logs | Deterministic reconciliation checks one ledger row in integer paise and can return a verified discrepancy. Gateway stages come from recorded event types. The contradiction fixture checks conflicting transaction amounts with both citations. |
| Snapshot integrity | Cache identity and final investigation validation use the evidence manifest. All 29 labelled citations across the official, holdout and independent sets matched their original locators, text and metadata across 10 source files. |
| Installation and API | A fresh isolated installation resolved the pinned packages, installed the v0.3.0 wheel and passed `pip check`. Installed-package smoke tests exercised health, quick Q&A, case reports, evidence search and original-source inspection. |
| API security | Non-loopback binding, non-loopback Host and cross-origin browser requests were rejected. Tests exercised content-length and chunked limits, validation, evidence-ID constraints and provider failure responses. The server disables forwarded-header trust and admits at most four concurrent requests. |

## Release benchmark

The retained implementation passed 78 tests when work resumed. The final suite passed **82 tests**, with **0 failures, 0 errors and 0 skips**, including Phase 1 and Phase 2 regressions. The first independent diagnostic completed 8 of 10 cases. Claimant coverage and severity-to-policy binding accounted for the two misses.

| Deep-mode split | Complete with all targets | Gold citations | Verifier-accepted claims | Resolved claim citation links |
| --- | ---: | ---: | ---: | ---: |
| Official samples | 2/2 | 6/6 | 21 | 29/29 |
| Existing holdout | 6/6 | 6/6 | 22 | 22/22 |
| Additional fraud/finance | 1/1 | 1/1 | 1 | 1/1 |
| Independent review | 10/10 | 16/16 | 30 | 35/35 |
| Unanswerable | 3/3 correct abstentions | — | — | — |

The combined run accepted 74 claims and resolved all 87 citation links. After linking the original KYC provision to the cited contemporaneous observation, the focused payout recheck passed with 16 accepted claims, 21 resolved links and all three gold citations. This brings the latest per-case totals to 80 accepted claims and 94 resolved links with zero rejected candidates. Original-source checks also verified every gold citation against its raw file. The benchmark retains the original expectations and records per-case time and tool use. The longer official investigation took approximately 51 seconds in the combined CPU run.

## Evidence and accuracy checks

The payout case was checked against the creator and employee directory records, the original payment ledger and the contemporaneous communication. The final recheck cited the original eligibility provision and its link to the reported KYC status. The net amount matched the raw ledger and equalled gross less the platform fee in exact decimal arithmetic.

The exposure case matched the registered incident, both object keys and the governing standard section. The source log independently yielded 45 successful object reads across the two keys for the actor and interval in the report. The fraud case answered the amount **reported** by Finance and Legal in a source message. That figure is an attributed report.

The independent set covers three exact INR or payment questions, fraud override details, employee permission revocation, incident timestamps, project leadership, strike claimant and status, anti-fraud response policy and incident SLA applicability. It retains the ten source-labelled questions from the Copilot run. The gold expectations were kept intact.

Claim verification and citation resolution measure different things. The benchmark counts emitted claims accepted by the verifier, rejected candidates and resolved evidence-ID/citation pairs. Manual source review covers the material official answers and the structured investigation fields. There is no corpus-wide human entailment score.

## Reproduce

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pip check
& $python -m unittest discover -s tests
& $python -m evaluation.investigation_compare --split all --out data/evaluation/phase3-core-results.json
& $python -m evaluation.investigation_compare --split independent --out data/evaluation/phase3-independent-results.json
& $python -m backend.nexustrace serve --host 127.0.0.1 --port 8000
```

Clean-install verification used `py -3.12 -m venv <isolated-directory>`, followed by that environment's Python running `-m pip install -r requirements.txt .` and `-m pip check`. The wheel smoke imported from the isolated environment's `site-packages` and used the existing local corpus.

## Remaining limitations

Hosted provider adapters and failure paths have automated coverage. No GPT, Claude or Gemini credentials were configured for a live call. Broad semantic entailment, general policy adjudication and general contradiction detection need further evaluation. The current contradiction check focuses on transaction amounts. Multi-part deep investigations can take tens of seconds on CPU, and the scheduling deadline is checked between synchronous tool calls. The unauthenticated API is intended for local competition use.

**Verdict: CONDITIONALLY READY for v0.3.0.** The estimate is **95% complete** for Phase 3. Local competition workflows, the labelled release gates, security checks and a clean install passed. The remaining five percent reflects hosted end-to-end verification and the limits of claim verification across unfamiliar cases. The existing indexes and source data were reused throughout verification.

Suggested commit message

```text
feat: finalize evidence-verified investigations and harden the local API
```
