# Second independent test: Pydantic

Question: does the program, as it is used now, name the claims that a new release makes wrong? This is BL-62, and the checkpoint before step 2 of [ADR-0023](../../docs/adr/0023-full-go-for-currency-in-daily-use.md).

**Result, 2026-12-26: the program found 25 of 25 affected claims. The limit was 75%, so step 2 starts.** The number is probably too good: read "What the result does not say".

The plan below was committed before the first claim was written (`3bc2f36`), the claims before their labels (`dc5ba35`), and the labels before the run (`5922ba8`).

## Result

100 claims: 25 affected, 74 still correct, 1 uncertain. The two label agents agreed on 96 (kappa 0.90). A third agent decided the other four.

| All claims | Affected found | False alarms | Correct alarms |
|---|---|---|---|
| **Read first or later (main number)** | **25 of 25** (0.87 to 1.00) | 28 of 74 | 25 of 53 |
| Read first | 25 of 25 | 8 of 74 | 25 of 33 (0.59 to 0.87) |
| Read later: only the words are gone | 0 of 25 | 20 of 74 | **0 of 20** |
| Answers of the model alone | 25 of 25 | 7 of 74 | 25 of 32 |
| Lost words alone, without a model | 16 of 25 | 26 of 74 | 16 of 42 |

| Blind claims (50, none is affected) | False alarms |
|---|---|
| Read first | 1 |
| Read later | 15 |
| Answers of the model alone | 0 |

Both libraries together:

| | Affected | Read first found | Read later found | Alarms in "read later" | Correct ones |
|---|---|---|---|---|---|
| Uvicorn | 24 | 18 | 2 | 9 | 2 |
| Pydantic | 25 | 25 | 0 | 20 | 0 |
| Together | 49 | 43 | 2 | 29 | **2** |

- **"Read later" makes much work for little.** 21 of the 90 blind claims of both libraries are in this group, and none of them is affected. The user decides what happens with it.
- **The false alarms of the model are not random.** In six of its seven, the library got a new option or a new recommended way, and the old way still works. The label rules call this still correct, but some users want to know it. In the seventh (T20), the model said `uncertain`.
- **One alarm was an error of the program.** For V11, only the format changed (`_merged_` to `*merged*`), but the claim was shown first and without a reason. The result keeps this error. It was corrected after the result was written down. The same answers then give 7 false alarms in "read first", and still 25 of 25.
- **The task is very long:** 843,000 characters for 26 pages. The agent used about 370,000 tokens. A reader with a smaller context cannot do this in one piece.

## The same test with a shorter task, 2026-12-26

`brain change compare` now leaves out long parts that are equal in both versions. One new run of the same model, with the same instruction (`answers/pydantic.opus-short-task.json`):

| Task | Characters | Tokens of the agent | Affected found | Other answers |
|---|---|---|---|---|
| Complete sections | 843,000 | 367,000 | 25 of 25 | |
| Changed lines and three lines around them | 510,000 | 298,000 | 25 of 25 | The same for all 100 claims |

This set was known when the change was made, so this is a check that nothing was lost, and not a new independent test. There was one run for each task.

## What the result does not say

- **It does not say that the program finds everything.** The chosen claims were written near changes that the writer saw in the same pages and the same changelog that the program reads. A change that no page and no entry names cannot be in this set, and the program would miss it. In Uvicorn, 4 of 24 were missed.
- There are 25 affected claims, not the 30 of the plan. No claims were added.
- None of the blind claims is affected, so there is no number for how many affected ones the program finds in normal notes.
- All agents are models of one company, and two of them are the model that also did the run. They can share errors. No person has checked a label.
- The models can know these releases from their training. The run had only the texts of the task, but this knowledge can have helped.
- There was one run.

## What is tested

The complete path of a user: the pages and the changelog of the old release are stored, the claims stand in a wiki page, the new texts are stored, an agent answers the task of `brain change compare`, and `brain claim list --recheck` shows the alarms. Nothing in `candidates.py`, `compare.py` or `comparison.py` changes until the result is written down.

## Library and releases

- Uvicorn was drawn in the first test. Starlette and Pydantic were left, in this order. The rules for alarms last changed with pull request 41. Its merge commit `7f23202`, modulo 2, gives 1: **Pydantic**.
- The pair follows the rule of the first test: the newest stable release, **2.14.4** (2026-11-19), and the newest one that is at least 18 months older, **2.11.4** (2025-04-29). Releases of version 1 do not count.

## Claims and labels

| Step | Rule |
|---|---|
| Blind claims `V`, 50 | One agent writes them from the documentation of 2.11.4 only. It does not know that a comparison follows |
| Chosen claims `T`, 50 | Another agent sees both releases and writes claims about 2.11.4 near places that changed. Some of them must still be correct |
| Not used | Pages about contributing, people and help. A quote is used once |
| Labels | Two agents with different models label all claims in a random order, from the source code, with [LABELS.md](LABELS.md). They do not see `V` and `T`, the program or each other |
| Disputes | A third agent decides from the source, without knowledge of the program. In the first test, the author of the rules did this |
| Freeze | Claims and labels are committed before the first run |

If there are fewer than 30 affected claims, no claims are added. The result then says so.

## Run

One run of one large model with the task of the program. It gets only the task, and the files that it opens are checked. A run that opened another file does not count, and is done again.

## Decision, fixed now

**Main number:** the share of all affected claims that have an alarm, in the group "read first" or "read later".

| Main number | Decision |
|---|---|
| Below 75% | Stop. The user decides before step 2 |
| 75% or more | Step 2 starts |

These numbers are given too, but they do not decide:

- The share that "read first" finds alone, and how many alarms of each group are correct.
- The same for the blind claims only, because they are the most like real notes.
- The result without the rule for lost quotes. If "read later" has no affected claim here too, the rule only makes work, and the user gets this as a question.

## Changes before the labels existed

- 14 chosen claims were corrected by their writer: 6 repeated a fact of a blind claim, 5 had a quote shorter than `brain` accepts, and 3 were about the website and download numbers.

## Limits that are known before the run

- All agents are models of one company. They can share errors.
- The models can know Pydantic 2.12 to 2.14 from their training. This can make the result better than for a library that they do not know.
- 50 blind claims have only a few affected ones. Their numbers will have wide intervals.
