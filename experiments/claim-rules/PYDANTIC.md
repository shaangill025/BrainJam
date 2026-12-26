# Second independent test: Pydantic

Question: does the program, as it is used now, name the claims that a new release makes wrong? This is BL-62, and the checkpoint before step 2 of [ADR-0023](../../docs/adr/0023-full-go-for-currency-in-daily-use.md).

**Status: plan. It was committed before the first claim was written.**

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
