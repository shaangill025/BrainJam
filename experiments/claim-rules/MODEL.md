# Baseline: a model compares the two releases

This is B-LLM of [20 §5](../../docs/20-architecture-4-validation-experiment.md). It answers one question: are the candidate rules better than a model that reads both versions and the list of claims?

## Method, fixed before the first run

- The model gets the old and the new documentation, both changelogs, and the claims with their quotes in a new random order. It gets no source code and no labels. The rules had the same input.
- It does not know the rules, the labels, or the share of affected claims.
- Models: one large (Claude Opus 5.6) and one small (Claude Haiku 5.5). First one run each. If the decision below is not clear, three runs each.
- After each run, the files that the model opened are checked. A run that opened another file does not count.

The instruction, equal for all runs:

> A person has notes about a Python library. Each note is a claim that was correct for the old release, with a quote from the old documentation. Decide for each claim if the person must correct it or add to it for the new release: the behaviour, default, name, argument, limit, requirement or way to do it changed; it was removed; or it is now deprecated. A claim is not affected if it is still correct, also if the documentation removed or rewrote the text. Answer "affected", "unaffected" or "uncertain" for each claim, with the evidence in one sentence.

`uncertain` counts as an alarm, because a person must look at the claim.

## Decision, fixed before the first run

The limits come from 20 §2. The Uvicorn set decides. The httpx set is information only, because models know this release from their training and it has only 6 affected claims.

| Result of the model on Uvicorn | Decision |
|---|---|
| Finds at least 17 of 24, with a precision of at least 0.37 (the rules have 0.42) | The candidate rules have no value as they are |
| Finds fewer than 17, or has a lower precision | The rules stay a candidate, and they need a better version and a new holdout |

## Result, 2026-12-24

**The rules have no value as they are.** With the decision above, both models are better on Uvicorn.

| Uvicorn, 72 claims | Found | False alarms | Correct alarms |
|---|---|---|---|
| Rules | 17 of 24 (0.51 to 0.85) | 23 of 48 | 17 of 40 (0.29 to 0.58) |
| Small model | 17 of 24 (0.51 to 0.85) | 2 of 48 | 17 of 19 (0.69 to 0.97) |
| Large model | 20 of 24 (0.64 to 0.93) | 3 of 48 | 20 of 23 (0.68 to 0.95) |

| httpx, 60 claims | Found | False alarms |
|---|---|---|
| Rules | 6 of 6 | 14 of 54 |
| Each model | 6 of 6 | 2 of 54 |

- The large model found three more claims than the rules. That difference is small for this sample. The difference in false alarms is large.
- Only one affected claim, V05, was found by the rules and by no model. The rules and the large model together find 21 of 24, but with the false alarms of the rules.
- **No method reaches 85% on Uvicorn**, so a claim without an alarm is still not proved to be correct.
- Each run opened only the files of its input folder.
- One run read all 60 or 72 claims at once and used about 70,000 to 130,000 tokens.

## The same test with the task of the program, 2026-12-24

`brain change compare` gives an agent only the changed sections of the stored pages, not the complete documentation. One run of the large model on Uvicorn (`answers/uvicorn.opus-task.json`):

| Input | Found | False alarms |
|---|---|---|
| Complete documentation, run above | 20 of 24 | 3 of 48 |
| Task of the program | 18 of 24 | 4 of 48 |
| Task, and the rule for lost quotes: what the user sees | 20 of 24 | 11 of 48 |

- The two claims that the task lost, T12 and T13, are answered by pages that are new in 0.58.0. `brain` does not know a page that nobody stored. The changelog names the new program, but it does not say that it is now the first choice.
- The rule for lost quotes finds both, but it adds seven false alarms. The opinion of the model stands beside each of them.
- `brain change propose` accepted all 72 answers: each quote of an `affected` answer is really in the text.
- This set was known when the program was written, so this is a check and not a new independent test.

## What the result does not say

- **It does not test if tracked claims are useful.** The models got the claims with their quotes as input, and gave one answer for each. So the result is about the rules that select claims, not about the list. A comparison without a claim list, for example with the wiki pages, was not made.
- There was one run for each model. The small model is exactly at the limit for found claims, so another run can be below it. Its precision is far above the limit.
- The labels come from Claude models, one of them of the same kind as the large model here. They can share errors, which makes the models look better than they are. The labellers had the source code; these runs did not. No person has checked the labels.
- The changelog file of Uvicorn 0.58.0 ends at 0.54.0. Later changes are only on GitHub. The rules and the models had the same gap.

## Two groups of alarms, 2026-12-26

The stored answers were scored again, without a new run. The program now shows an alarm later if only the rule for lost quotes gave it and the model says `unaffected`. `python experiments/claim-rules/score_groups.py` gives this table.

| Uvicorn | Alarms | Affected | Blind claims only (40): alarms | Affected |
|---|---|---|---|---|
| Read first: the model says `affected` or `uncertain` | 22 | 18 | 4 | 3 |
| Read later: only the words are gone | 9 | 2 | 6 | 0 |
| No alarm | 41 | 4 | 30 | 1 |

- The blind claims were written without knowledge of the new release, so they are the most like real notes. Four of the 40 are affected.
- The groups were chosen after a look at these answers. This is an idea with a good reason, not a tested result. The next library must test it.
