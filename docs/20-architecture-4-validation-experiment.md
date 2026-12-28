# 20 — Architecture 4 Validation Experiment

## 1. Question

Can the system identify which demonstrated competencies a source change affects, with fewer false alarms than simpler methods, and does targeted relearning update the skill in less time than full review?

The first half is a technical test. It can finish in Phase 2. The second half needs a person and time. Phase 2 gives only a pilot signal.

## 2. Hypotheses and stop rules

| ID | Hypothesis | Stop or change if |
|---|---|---|
| E1 | Claim candidates plus interpretation find ≥ 95% of affected claims with ≥ 80% precision | Recall < 85%, or precision is not at least 15 points better than section flags, **or B-LLM reaches the same recall with precision within 5 points** |
| E2 | Cosmetic changes cause no alert | Any cosmetic control reaches the user |
| E3 | Project applicability is correct in all fixture cases | Any error: correct it before you continue |
| E4 | Levels, attempts and old revisions stay the same | Any change: design defect |
| E5 (pilot) | Targeted relearning takes ≤ 50% of the time of full review, with an equal delayed score | The delayed score is clearly lower, or time is not lower |

**Between the limits.** If recall is 85% to 95%, a person continues to see all candidates, and the test is repeated on a second holdout. If B-LLM is as good, the claim registry has no value, and a plain model comparison replaces it.

The holdout has at least 30 affected and 30 unaffected claims. With 30, one missed claim is 3 points, so the report gives counts and intervals, not only percentages. If one release has too few affected claims, use more releases.

**Second independent test, 2026-12-26.** With the present program and Pydantic 2.11.4 to 2.14.4, all 25 affected claims had an alarm, and 25 of 53 alarms were correct. In the group "read first", 25 of 33 were correct. The claims were chosen near visible changes, so this does not prove that nothing is missed: [`PYDANTIC.md`](../experiments/claim-rules/PYDANTIC.md).

**Result of the rules, 2026-12-24.** On the independent library Uvicorn, the three rules found 17 of 24 affected claims, with 23 false alarms in 48. That is below the 85% limit of this section. All 7 missed claims have their quote in the changelog. Method, limits and data: [`experiments/claim-rules`](../experiments/claim-rules/README.md). Interpretation can remove false alarms, but it cannot find a claim that the rules missed. 

**Result of B-LLM, 2026-12-24.** A model that read the same documents and claims found 17 (small model) and 20 (large model) of the 24, with 2 and 3 false alarms ([result](../experiments/claim-rules/MODEL.md)). The stop rule applies to the candidate rules: a model comparison replaces them. The models got the tracked claims as input, so this test does not show that the claims themselves have no value. A comparison without a claim list is not made. **Decision of the user, 2026-12-24:** the claims stay as the input and the place for verdicts. A comparison by an agent replaces the rules for changed sections and changelog names. The rule for lost quotes stays.

**Decision of the user, 2026-12-26: full go** ([ADR-0023](adr/0023-full-go-for-currency-in-daily-use.md)), although E1 did not pass and E5 is not tested. A new test on another library is a checkpoint: below 75% found, the work stops until the user decides again.

If E1 fails, keep the wiki, the learner store and revisions. Drop tracked claims and use section-level "source changed" notes.

## 3. Fixtures

### FX-SYN: controlled truth
A small synthetic library, `netkit`, with four pages and a changelog. A runnable Python package gives objective tests.

| Item | 2.4 | 3.1 | Truth |
|---|---|---|---|
| Default timeout | 30 s | 10 s | Affected |
| Retry | 3 tries, all methods | 2 tries, idempotent methods only | Affected |
| `session=` argument | Works | Removed, **changelog only** | Affected |
| Authentication | Header token | Same | Not affected |
| Pagination | Cursor | Same, page rewritten in other words | Not affected (negative control) |
| Typing, formatting, new examples | – | Many edits | Cosmetic (negative control) |
| Proxy page | Correct | Says the opposite of the code | Documentation error |

Projects: `alpha` uses 2.4, `beta` uses 3.1, `gamma` does not use the library.

### FX-HTTPX: real change
Tags 0.27.2 and 0.28.1, extended from 15 to 60 claims. A second person or a second session labels them **without** looking at the system output. The label file is frozen before the first run. Record disagreements.

### FX-HOLDOUT
One other real release pair, selected and labelled after the rules are frozen. The final E1 result uses this set. This step prevents a repeat of the bias in S3.

## 4. Procedure

**Part A: detection (technical)**

1. Ingest the old version. Write 4–6 wiki pages with tracked claims.
2. Create 8 competencies with items. Record scripted attempts at different levels, including one never assessed and one assisted only.
3. Freeze labels.
4. Ingest the new version. Run the candidate rules.
5. Interpret candidates with one frontier and one small model, three runs each. Save raw output.
6. Compare the verdicts with the labels. Run the baselines on the same data.
7. Create reassessments. Compare affected and unaffected competencies and projects.
8. Apply one human correction. Check that history stays. Answer one probe with the old rule. Check that the level stays.

**Part B: learning (pilot, one person)**

1. Select 6 matched pairs of topics that changed. Match on difficulty and prior score.
2. Assign one of each pair at random to targeted relearning, the other to full review.
3. Record the time. Test after 7 days without help, with new items and automated tests.
4. Grade without knowing the condition.
5. Report raw differences and a paired randomization test.

`brain learner trial` does the steps 2 to 5 ([13 §9](13-learning-and-assessment.md#9-does-teaching-work)). Make the pair **before** the recheck of the two skills, because a correct first answer in the recheck ends it without a lesson.

Six pairs can give p < 0.05 only if all six pairs agree. The pilot tests the procedure and shows large problems. It cannot confirm the hypothesis. If 6 real changed topics do not exist, use FX-SYN topics and say that they are synthetic.

## 5. Baselines

| Baseline | Rule |
|---|---|
| B-DOC | Every competency linked to a changed document is affected |
| B-SEC | Every competency linked to a changed section is affected |
| B-QUOTE | A lost quote means affected |
| B-LLM | Give a model both versions and the competency list. Ask what is affected. |
| B-FULL | Full-topic review (Part B) |

B-LLM is the most important one. It has a stop rule in section 2. Each candidate rule is also scored alone, because in S3 the changelog rule alone did as well as the full rule.

## 6. Expected result on FX-SYN

| Competency | Level before | Status after | Session |
|---|---|---|---|
| Set timeouts | 4 | `needs_recheck`, now (`beta`), later (`alpha`) | Yes |
| Design retry for writes | 4 | `needs_recheck` | Yes |
| Reuse connections with `session=` | 3 | `needs_recheck`, found through the changelog | Yes |
| Authenticate | 4 | `no_known_change` | No |
| Paginate | 5 | `no_known_change` | No |
| Configure a proxy | 4 | Review queue: documentation and code differ | No |
| Stream responses | not assessed | `never_assessed` | No |
| Explain backoff (assisted only) | 3 | `needs_recheck` if linked to retry | Yes |

After relearning: the new attempt for 3.1 is correct and independent, the reassessment is satisfied, and the old attempt for 2.4 is still in the export.

**Result, 2026-12-27** ([`experiments/netkit`](../experiments/netkit/README.md), with fixed verdicts in the place of a model): as in the table, with two differences. The table was not changed.

- Limit of the rules: a corrected typing error in a quoted sentence, and a page that was written again, reach the user as "read later". So E2 is not met.
- Not decided in the design: for the proxy, the claim waits in the queue, but the status of the skill says `no_known_change`.

## 7. Metrics

Precision, recall and counts for claims and competencies; alerts from cosmetic controls; applicability errors; difference between runs of one model; tokens and cost; user minutes per release; delayed score and minutes in Part B.

## 8. Acceptance

- E2, E3 and E4 pass completely.
- E1 passes on FX-HOLDOUT, and the system is better than B-LLM by the margin in section 2.
- A person can read the reason for each verdict in under 30 seconds.
- A written result exists, also if it is negative.

## 9. Effort and cost

| Part | Effort (solo engineer with coding agents) |
|---|---|
| Fixtures and labels | 1.5–2.5 days |
| Thin pipeline: refresh, tiers, candidates, decide, impact | 2–3 days |
| Thin learner part: items, attempts, policy `p1` | 1–2 days |
| Baselines, runs, report | 1–1.5 days |
| **Total Part A** | **5.5–9 days** |
| Part B | 4–6 h of learning time over 2–3 weeks |

Model cost for Part A: under $10. Assumption: 60 claims × 2 models × 3 runs, plus B-LLM with full documents.

The parts are thin versions of Phase 5 and 7 modules on the final schema. They are not throwaway code, but they have no user interface beyond the command line.

## 10. Uncertainties

- Results from Python libraries may not hold for papers or standards.
- One labeller brings bias. A frozen holdout reduces it.
- Models know httpx from training. FX-SYN removes this advantage.
- One person's learning result is about that person only.
