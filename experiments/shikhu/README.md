# Comparison with Shikhu

Question (H2 of [05](../../docs/05-state-of-the-art-and-competitive-moat.md), baseline B7 of [18](../../docs/18-evaluation-and-benchmarking.md)): does `brain` find important gaps in knowledge that [Shikhu](https://github.com/arjunpatel7/shikhu) does not find?

## State, 2026-12-28

**Part 1 is complete: a comparison of the rules, from the public source code of Shikhu 0.7.0.** Nothing was installed. Part 2, the use of both programs on one repository for four weeks, has not started. So H2 is **not decided**.

## Part 1: what makes knowledge old

| | Shikhu 0.7.0 | `brain` |
|---|---|---|
| A question is about | One or more files of the repository | A skill, and claims with a quote from a source |
| It becomes old when | The content of such a file changes (`staleness.py`). For Python, comments and docstrings do not count | A source page or changelog changes, and the user decides that it affects the claim |
| Then | All questions about the file are asked again | Only skills that need the claim are asked again |
| Who decides | Nobody. The rule is fixed | A model proposes, the user decides |
| Which versions you use | Not used | Read from the lock files |
| Time since the last answer | Not used | FSRS for facts, and 7, 30 and 90 days for skills |
| Form of a question | Four choices | Open answers. A choice counts at most as level 1 |
| Help from an AI | A run that is not a person can be marked | Recorded for each answer, and limits the level |
| Needs | An OpenRouter key. The files go to that service | The agent that you use. No other key |

## What follows from the rules

| Event | Shikhu | `brain` |
|---|---|---|
| A library changes its behaviour, and your files stay the same | **Not found.** No file changed | Found, if the changelog or page is stored and a skill needs a claim about it |
| You upgrade the library, and only the lock file changes | **Not found** for questions about your code | The urgency becomes "now" |
| Somebody changes the logic of a file of your project | Found at the next quiz, for each question about the file | **Not found.** `brain` shows if a place in the code changed (`brain learner code --item`), but it does not ask again by itself |
| A comment in a Python file changes | No question | No question |
| One line changes in a large file | All questions about the file | – |
| Nothing changes, and you forget | **Not found** | Found by the later checks |

So the two programs do not look at the same thing. `brain` finds gaps that Shikhu cannot find by its rule: outside changes, and forgetting. Shikhu finds a gap that `brain` does not find: a change in your own code. For "ask me again when this file changes", Shikhu is the better program, and it exists.

This does not show that the additional gaps are **important** to the user. Only real use can show that.

## Part 2: four weeks on one repository

Not started. It needs three decisions of the user:

1. An account at OpenRouter with a deposit, and a key that the user types.
2. A repository whose files may go to that service.
3. Four weeks in which the user answers the questions of both programs.

Then count each gap: found by, correct or not, and important or not. The user judges the last one, before they see which program found it. The hypothesis fails if `brain` finds no additional important gap.

## Limits

- The rules come from the code and the documents of version 0.7.0, not from a run.
- The author of this comparison also built `brain`. Check the table against the two files that decide: `src/shikhu/staleness.py` and `src/shikhu/lifecycle.py`.
- Shikhu changes quickly. A later version can have other rules.
