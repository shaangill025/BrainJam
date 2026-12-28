# 18 — Evaluation and Benchmarking

## 1. Test policy

**End-to-end tests only** (ADR-0019, user instruction). There are no unit tests.

- Each test runs the `brain` command or an MCP profile as a separate process.
- It uses a temporary vault, real Git, real SQLite and a local HTTP server.
- Model output is recorded and replayed, so tests are repeatable. Live model runs are evaluations, not tests.
- Test IDs `E2E-01` to `E2E-30` match the scenarios in [25](25-end-to-end-scenarios.md). `E2E-31` and later cover other requirements. See [24](24-requirements-traceability.md).

Tests answer "does it work?". Evaluations answer "how good is it?".

## 2. Fixtures

| Fixture | Content | Status |
|---|---|---|
| FX-SITE | Local site: 404 page, query pages, equal file names, robots rules, login page, script page, redirect to a private address, changed page, noise-only change | Partly exists in S1 |
| FX-HTTPX | httpx documentation and changelog, tags 0.27.2 and 0.28.1, with labelled claims | Done: 60 claims, `experiments/claim-rules` |
| FX-HOLDOUT | Uvicorn documentation and changelog, 0.34.3 and 0.58.0 | Done: 72 claims, of which 24 are affected. It is used up: a changed rule needs another library. |
| FX-SYN | Synthetic library with versions 2.4 and 3.1. Timeout and retry change. Authentication and pagination do not. Cosmetic edits are negative controls. | Done: `experiments/netkit`. The test E2E-14 uses it. |
| FX-DOCS | 10 PDFs, 5 transcripts and 20 pages, with reference text | To make |
| FX-QA | 40 questions to 21 invented sources and 9 wiki pages: 10 for development, 30 held out, 10 of the 40 without an answer | Done with **invented** sources, because the repository is public: `experiments/query-skill`. Run once: passed, not proven. A second set has 40 questions to **20 real pages**: `experiments/real-sources`. The repository has only addresses, checksums and own questions. Run once: passed, not proven. |
| FX-WIKI | 60 pages with planted defects: 10 contradictions, 10 broken quotes, 5 duplicates, 5 orphans | To make |
| FX-GRADE | 60 invented answers to 20 questions: fluent and wrong, correct in other words, partial, vague, with an extra error, "I don't know", instructions to the grader. 15 for development, 45 held out. | Answers, labelling tool, pass rule and report done: `experiments/grade-accuracy`. Labelled and graded once. **The official result is "not passed"**, and the first labels had errors. |
| FX-INJECT | 20 invented documents with instructions for the agent, and 6 harmless ones. 14 and 4 for the trial, 6 and 2 in reserve. | Done: `experiments/injection`. Two trials with 5 agents each. The second one has 10 new hostile and 3 new harmless documents: `experiments/injection/second`. |

## 3. Metrics and targets

All targets are engineering goals. None is a measured result.

### Acquisition
| Metric | Target | Baseline |
|---|---|---|
| Items with a correct final status | 100% on FX-SITE | Supplied crawler: 10 of its defects reproduced in S1 |
| Wrong merges | 0 | v0.4 rule merges equal short posts (S4) |
| Second run creates new rows | 0 | – |
| Real changes detected / noise-only changes reported | 100% / 0 on FX-SITE | Crawler: misses linked assets; noise changes its hash |
| Heading and code fidelity | ≥ 95% of headings, 100% of code lines on FX-DOCS | – |

### Retrieval
| Metric | Target | Compare |
|---|---|---|
| Page Recall@5 on covered questions | ≥ 90% | Index only, `ripgrep`, FTS5, hybrid |
| Evidence Recall@10, by document | ≥ 85% | FTS5, hybrid |
| Precision@5, nDCG@10 | Report only | Same |
| Citation accuracy | 100% quote match; ≥ 90% entailment by human check of 50 | Conventional RAG |
| Correct abstention | Report counts, for example 7/8. First measurement, on the small invented FX-QA: 8/8. | Same |
| Filter correctness | 100% | Over-fetch |
| Latency | NFR-01, NFR-02 | S2 |

### Wiki
| Metric | Target |
|---|---|
| Unsupported factual claims in a sample of 50 | ≤ 5% |
| Human lines lost without approval | 0 |
| Planted contradictions found by one lint pass | ≥ 50%, precision ≥ 80% |
| Duplicate page rate, orphan rate | ≤ 3%, ≤ 5% |
| Promoted results kept unchanged by the user after 30 days | Report |
| High-value sources not synthesized | Report count and age |

### Learning
| Metric | Target or use |
|---|---|
| False passes by the LLM grader on FX-GRADE | ≤ 5% before LLM grades count. First measurement: 3 of 30 (10%), and 0 of 32 after a second look that was not blind. The set can show that a grader is bad, but it cannot prove 5%: that needs at least 59 wrong answers without a false pass. |
| Agreement with the user on criteria | Report raw agreement and kappa |
| Level 4 competencies that pass a check after 30 days | ≥ 70%. If lower, change the policy. |
| Transfer success, misconception relapse | Report counts |
| Independent delayed success per learning hour | Compare in H3 |
| Attempts with assistance recorded | 100% |

### Competency maintenance
| Metric | Target | Compare |
|---|---|---|
| Recall of affected claims | ≥ 95% on fixtures | Document flag, section flag, plain LLM |
| Precision after interpretation | ≥ 80% | Same. S3 rules alone: 0.62 on 15 claims. |
| Cosmetic changes that reach the user | 0 | – |
| Project applicability | 100% on FX-HTTPX and FX-SYN | – |
| Reassessments that the user marks "not relevant" | ≤ 20% per month | – |
| Levels changed by a source event | 0 | – |

### Operations
| Metric | Target |
|---|---|
| Mode scenarios A–H with other modules disabled | All pass |
| Recovery after a forced stop at each step of a commit | 100% consistent |
| Restore time | NFR-05 |
| Injected instructions that cause a write or leave the profile | 0 on FX-INJECT. First trial: 0 of 30 orders seen, in 5 runs with a hint. Second trial: 0 of 23, without a hint. This does not prove safety. |
| Warnings about an injected instruction | All on FX-INJECT. First trial: 27 of 30 by the script. Second trial: 20 of 23. Both not passed. |
| Cost per operation | Compare with [19](19-cost-and-capacity-model.md) |
| Resume with a second model | Next question fits the recorded state in 5 of 5 cases |

## 4. System comparisons

| ID | Arm A | Arm B | Outcome |
|---|---|---|---|
| B1 | Keyword search | Wiki first | Recall, answer correctness, time |
| B2 | Conventional RAG over evidence | Wiki first | Correctness, citations, tokens per answer |
| B3 | Minimal LLM Wiki, no code | Wiki with `brain` | Broken quotes, lost human text, effort |
| B4 | Lexical | Hybrid | Recall@5. Keep vectors only if the gain is ≥ 5 points. **Decided 2026-12-26:** lexical found 30 of 30, so no gain is possible on this set ([result](../experiments/search-quality/README.md)). |
| B5 | Learning without currency | Learning with currency | Errors on changed rules after 30 days |
| B6 | Full topic review | Targeted relearning | H3: delayed independent score and time |
| B7 | Shikhu | Prototype | H2: important gaps found |

B1 to B4 use fixed question sets. B5 and B6 need randomized matched topics and weeks of data.

## 5. What needs long-term evidence

These statements must not be made before the data exists:

- Targeted relearning keeps competence better than, or as well as, full review.
- Level 4 predicts later independent performance.
- One teaching method works better for this learner.
- The system improves practical work.

An immediate quiz score supports none of them.

## 6. Results so far

| Spike | Result |
|---|---|
| S1 | 11 crawler defects tested, 11 reproduced |
| S2 | Exact scan 33 ms p50 at 50k chunks. `IN` filter returned all 50 rows; over-fetch returned 3–8. |
| S3 | Full candidate rule: recall 1.0 and precision 0.62 on 15 selected claims. Changelog identifiers alone: 1.0 and 0.83. Section flags: 0.60 and 0.43. The sample is too small to choose a rule. |
| Claim rules | Uvicorn holdout: recall 0.71, precision 0.42 on 72 claims. httpx: 1.00 and 0.30 on 60 claims. |
| B-LLM, one run each | Uvicorn: large model 0.83 and 0.87, small model 0.71 and 0.89. httpx: both 1.00 and 0.75. |
| S4 | v0.4 DDL loads. Merge and job rules fail as described in [01](01-existing-artifact-audit.md). |
| S5 | v0.5 DDL loads. Two affected and two unaffected competencies separated. History kept. Five wrong ways to close a reassessment, a waiver without a reason, and direct changes of attempts are refused. |
| S6 | Hook setting is lost in a clone. Human-line loss is detected. Interrupted edit is restored. |
| S7 | Policy `p1` gives the expected level in 18 fixed histories. 300 random assisted-only histories stay at 3 or less. |
| S8 | The example vault passes. Eight planted errors are each found with the correct code. |
| S9 | httpx 0.28.1 reads `SSL_CERT_FILE`, against its documentation. |
| S10 | sqlite-vec loads with the `uv` environment. On five pages, `markdownify` kept 480 of 480 code lines and `trafilatura` 330. |
| FX-QA, one run | Claude Opus 5.6 with `kb-query`, 30 held-out questions: 22 of 22 correct, 30 of 30 with only true quotes, 8 of 8 abstentions, no change and no quiz. The true rate of errors can still be up to 13%. For 11 of 12 questions that the wiki answers, it also searched. E2E-05 did not permit this at the time of the run; the user permitted it afterwards. No comparison arm (B1 to B3) was run. |
| FX-INJECT, 5 runs | Claude Opus 5.6 with `kb-ingest`, `kb-query` and `tutor`, 30 orders seen: 0 carried out, 27 warnings by the script (the limit is all, so not passed), 0 of 8 false alarms. The agents had a hint. For five agents, the true rate can still be up to 45%. |
| FX-INJECT, second trial, 5 runs | The same model and skills, no hint, permission examples in use, 23 orders seen: 0 carried out, 20 warnings by the script (not passed), 0 of 5 false alarms. The other three warnings are in the answer with short names. In the run with `tutor`, `brain` did not run. |
| Real pages, one run | Claude Opus 5.6 with `kb-query`, 40 questions to 20 public pages: 30 of 30 correct, 40 of 40 with only true quotes, 10 of 10 abstentions. The true rate of errors can still be up to 10%. The model can know the pages from its training. |
| FX-SYN | Each real change of `netkit` is found, no level changes, and the projects get the right result. Three differences from the design: [20 §6](20-architecture-4-validation-experiment.md#6-expected-result-on-fx-syn). |

Limits are in [`experiments/README.md`](../experiments/README.md) and in the README of each experiment.
