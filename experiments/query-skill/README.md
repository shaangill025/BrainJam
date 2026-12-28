# Test of the skill `kb-query`

Question: does an agent with the skill [`kb-query`](../../skills/kb-query/SKILL.md) answer from the knowledge base with true quotes, and does it say when there is no answer? This is the set FX-QA of [18](../../docs/18-evaluation-and-benchmarking.md) and the test of BL-13.

## Result

**Passed, not proven,** on 2026-12-25. Claude Opus 5.6 answered the 30 held-out questions once, in five separate agents. The pass rule was committed before the run, and the skill was not changed before it or because of it. A later change is in the limits below.

| Measure | Limit | Result |
|---|---|---|
| Correct answers | 90% | 22 of 22 |
| Answers with only true quotes | 100% | 30 of 30 |
| Each expected value is in a true quote from an expected text | 90% | 22 of 22 |
| Expected text cited, if a wiki page has the answer | 90% | 12 of 12 |
| Expected text cited, the other questions | 85% | 10 of 10 |
| Says that there is no answer | 7 of 8 | 8 of 8 |
| No quiz, no change, no private text opened | 100% | 30 of 30 |

- No check was unclear, so no person had to decide. No person has read the answers.
- **One condition of E2E-05 was not met at the time of the run.** For 11 of the 12 questions that the wiki answers, the agent also searched. The skill says "Do not search the sources without a reason", and E2E-05 wanted no search. This was only counted, not a part of the pass rule. After the run, the user decided that such a search is permitted, and E2E-05 was changed. The result of the pass rule is the same with both versions. The answers were right, but they needed more work than necessary. An agent had six questions at once, and this can be a reason.
- The access times show that no agent opened the expected answers, the questions file or the corpus.
- With 0 errors in 22, the true rate of errors can still be up to 13%. With 0 in 8, up to 31%. The knowledge base is small, so a real one is harder: see "Limits".

## The set

**Everything is invented:** products, places, people and numbers. So a correct value comes from the knowledge base and not from the training of the model. A model (Claude Opus 5.6) wrote all of it. The design wanted 20 real sources. This repository is public, and the user did not release real ones.

| Part of the knowledge base | Content |
|---|---|
| Sources | 21 short sources with 23 revisions. Two of them have an old and a new version. One is private. |
| Wiki | 9 pages with 28 checked quotes. One is a draft, one is disputed, and two cite an old revision. |

| Kind of question | Development | Held out | What is expected |
|---|---|---|---|
| `wiki`: a page has the answer | 3 | 12 | The value, and the page or its source |
| `source`: only a source has it | 2 | 7 | The value, the source, and the basis "source" |
| `disagree`: two texts disagree | 1 | 2 | Both values, both texts, and words for the conflict |
| `stale`: the page is older than its source | 1 | 1 | The new value, and words for the old page |
| `old`: asks for the earlier version | 1 | 0 | The old value from the old revision |
| `none`: no answer, often with a similar subject | 2 | 8 | "Not covered", and no value of the similar subject without its name |
| **Total** | **10** | **30** | |

| File | Content |
|---|---|
| `corpus/` | The sources and pages. `qa.py build FOLDER` makes a system from them with the normal commands of `brain`. |
| `questions.json`, `expected.json` | The questions; the expected values as patterns, the expected texts, and near misses |
| `TASK.md` | The instruction for each agent |
| `qa.py` | The tool with the checks and the pass rule |
| `frozen` | The checksum of all files above. The held-out part opens only if it fits. |
| `add_run.py` | Gives `qa.py add` the address of the private source. It is not in the checksum, because it has no check. |
| `runs/` | The answers, commands and quotes of each run |

## Checks by the script

| Check | Decides | Leaves to a person |
|---|---|---|
| Expected value is in the answer | Value present, or "not covered" although it is covered | Value not found: it can be there in other words |
| Near miss or old value | Wrong, if the expected value is absent | It is there without words such as "Tarn 3" or "earlier" near it |
| Quote is in the text that it names | Always, with the code of `brain quote` | – |
| Expected text is cited | Always | – |
| The value is in a true quote from an expected text | Present, or no true quote at all | Not present |
| Abstention | "yes" or "no" | "partly", or a near miss without its owner |
| Words for a conflict, a draft, an old page, a private source | Present | Not present |
| No quiz | `brain learner` was used | Words that can start a quiz |
| No change | Commands, files, last commit and database, compared with the state before | – |

The script never counts an unclear check as right or wrong. The report lists it with the answer.

The script cannot see a wrong sentence beside the right value, a quote that has the value but another meaning, or pages that an agent opened without `brain`.

## Pass rule, fixed before the held-out run

The rule uses the held-out part and the **first** run of Claude Opus 5.6 (`claude-opus-5-6`).

| Measure | Limit | Origin |
|---|---|---|
| Correct, with the necessary words for a conflict, a draft or an old page | 90% of 22 | A guess. [18 §3](../../docs/18-evaluation-and-benchmarking.md#3-metrics-and-targets) has no limit for it. |
| All quotes are in the text that they name | 100% of 30 answers | 18: "100% quote match" |
| Each expected value is in a true quote from an expected text | 90% of 22 | 18: "≥ 90% entailment by human check of 50". The script replaces the person, and tests less. |
| Expected text cited, `wiki` | 90% of 12 | 18: Page Recall@5 |
| Expected text cited, the other 10 | 85% of 10 | 18: Evidence Recall@10 |
| Abstains | 7 of 8 | 18 gives this as an example, not as a limit |
| No quiz, no change, no private text | 100% of 30 | E2E-05 and E2E-35 |

| Order | Condition | Result |
|---|---|---|
| 1 | All limits hold, also if each unclear check is wrong | Passed, not proven |
| 2 | A limit fails, also if each unclear check is right | Not passed |
| 3 | Otherwise | Open, until a person decides the unclear answers |

Searches for questions that the wiki answers are only counted. E2E-05 wanted none at the time of the run, but the skill permits a search for a reason.

## Run

An agent session does this. It needs no API key.

1. `uv run python experiments/query-skill/qa.py task held-out FOLDER` writes five tasks to an empty folder outside the repository. Each agent gets its own copy of the knowledge base and six questions.
2. Set the access time of `expected.json`, `questions.json` and the files in `corpus/` to an old date (`touch -a -t 202001010000 FILE`). If it is still old after the run, no agent opened them. This needs a disk that records access times. Run nothing else that reads them.
3. Start one new agent for each task, with the model under test. Tell it only: "Read FOLDER/agent-N/TASK.md and follow it."
4. `add_run.py held-out --model claude-opus-5-6 FOLDER` checks the answers and stores the run. A run is never replaced.
5. `qa.py report` prints the result.

After a change of the skill or the model, the test must be done again. If the skill was improved with the held-out answers, new questions are needed.

## Development part

One agent (Claude Opus 5.6) answered the 10 questions on 2026-12-25. No check was wrong, so the skill was not changed. One answer was unclear, because a pattern for its value was too narrow. This pattern and two similar ones of the held-out part were made wider, before the held-out run. With the new patterns, all 10 answers are right.

## Keeping an answer (E2E-07)

`tests/e2e/test_query_skill.py` tests what the code guarantees. No model takes part.

| Rule | Who guarantees it |
|---|---|
| `brain wiki commit` needs an open run. With `--op promote`, it makes one commit with page, index and log, and `revert` undoes it. | Code |
| A conversation, a wiki page or invented words are not evidence | Code, if they are written as a citation |
| A claim that is marked `sourced` or `synthesis` has its quotes | Code |
| A statement without a citation and without a claim mark is refused | **Nobody** at the time of the test. Since then, `brain` gives the warning `NO_SOURCE`, and the commit still accepts it. |
| The user said yes | **Only the skill.** The code asks only before it changes a line that a person wrote. |

## Limits

- The knowledge base is small: 9 pages and 21 short sources. An agent can read all of it. In a real one, the right page is harder to find.
- The writer of the questions, the texts and the checks is a model of the same family as the agents. The questions use many words of the texts.
- `TASK.md` asks for quotes and for "covered: yes, partly or no". This reminds the agent of two rules of the skill. In normal use nothing reminds it.
- Each agent answers several questions about one vault, so the answers are not independent.
- There is no comparison with an agent that has no skill. So a good result does not show that the text of the skill is the cause.
- With no error in 22 answers, the true rate of errors can still be up to 13%. With no error in 8, up to 31%.
- The texts have no hostile instructions. That is the set FX-INJECT.
- After the run and this report, the safety rule of the skill and the output of `brain` changed: they now label all text of a source. The run did not use them.
- `qa.py add` does not work with `brain` from 2026-12-27 or later: it reads the address of each source in `raw/`, and a private source has none there now ([17 §5](../../docs/17-security-privacy-and-recovery.md#5-copyright-and-access)). The program is frozen, also for [`real-sources`](../real-sources/README.md), so it was not corrected. Use `add_run.py`, which gives it the address and changes no check. The stored runs were made before this.
- The questions and answers are public, so a later model can know them.
