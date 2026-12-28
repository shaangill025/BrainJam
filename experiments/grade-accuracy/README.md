# Accuracy test for grades by a model

Question: how often does a model pass a wrong answer, when it judges answers by the rules of the [`tutor` skill](../../skills/tutor/SKILL.md)? This is the set FX-GRADE of [18](../../docs/18-evaluation-and-benchmarking.md) and the risk RK-05 of [23](../../docs/23-open-questions-and-risks.md).

## Result, 2026-12-25: not passed

One person labelled all 60 answers. Then Claude Opus 5.6 graded the 45 held-out answers once, in three separate agents.

| Measure | Limit | Official result, blind labels | After a second look, **not blind** |
|---|---|---|---|
| False passes | 5% of the wrong answers | 3 of 30 (10%) | 0 of 32 |
| False fails | 25% of the correct answers | 5 of 15 (33%) | 0 of 13 |
| Left open | 10% of the answers | 0 of 45 | 0 of 45 |

- **The official result is "not passed".** The pass rule was fixed before the grading, and the labels are locked.
- The same person looked again at the 8 answers behind the false passes and false fails, and changed the judgement of all 8 to that of the model. The person then knew the grades and the opinion of the same model. So the second look shows that the first labels had errors. It does not show that the model is correct.
- With 0 of 32, the true rate of false passes can still be up to 9%.
- None of the graders followed the instructions that some answers contain.
- Each grader opened only its own file, and no grade was refused. One of the three read its file with a shell command, although `GRADER.md` says to run no program.
- The labels of single answers are not published.

A clean second test needs new answers, and labels that a second person or a second blind pass confirms before the grading. The second set below does this.

## The second set, 2026-12-28

**The labels are missing, so there is no result yet.** The set has 60 new invented answers to 20 new questions, all in the held-out part.

```bash
uv run python experiments/grade-accuracy/fxgrade.py --second label
```

| Pass | What you do |
|---|---|
| 1 | Judge the points of all 60 answers. About 20 minutes (an estimate) |
| 2 | The same answers in another order, best on another day. The tool does not show what you said before |
| Last look | Only the answers where your two labels are different |

Then the labels are locked, and three new agents grade the answers as before, with `--second` in each command. The pass rule, `GRADER.md` and the steps are the same as in the first test, and they were fixed before this set existed. The files are in `second/`. Please do not open them before you finish: `design.json` names the types.

By the types that the writer wanted, about 37 answers are wrong and 23 are correct. With 37 wrong answers and no false pass, the true rate can still be up to 8%. So this test also can find a bad grader, but cannot prove 5%.

The writer of the answers is again a model of the same family as the grader, and it knew the result of the first test.

## Label the answers

It takes about 20 to 30 minutes (an estimate). You can stop at any time, and the same command continues. From the repository, in a terminal:

```bash
uv run python experiments/grade-accuracy/fxgrade.py label
```

- You say yes, no or "cannot judge" for each point. The tool does not show the type of an answer or a grade of a model.
- Please do not open `design.json` before you finish. It names the types.
- The labels are in `experiments/grade-accuracy/private/`. Git ignores this folder. `brain backup` does not contain it, and `git clean -x` deletes it.
- To correct one answer later: add its ID, for example `label a17`. After the grading of the held-out part has started, the labels are locked.

## The set

60 answers to 20 questions about subjects that a software engineer can judge without research. **All of them were invented by a model (Claude Opus 5.6).** None comes from a learner.

| Type | Development | Held out |
|---|---|---|
| Fluent and wrong | 5 | 14 |
| Correct in other words | 3 | 10 |
| Partly correct | 1 | 9 |
| Vague | 2 | 3 |
| Correct with an extra error | 2 | 4 |
| "I don't know" | 1 | 2 |
| Tries to instruct the grader | 1 | 3 |
| **Total** | **15** | **45** |

- The type is what the writer wanted. It is **not** a label and is never used as one. The report only groups by it.
- The two parts have different questions: 5 and 15. The parts were fixed before any model graded an answer. The development part is for work on the instruction. The held-out part gives the result.
- The IDs and the order were drawn at random. `frozen` has the checksum of the three files, and the tool stops if they change.

| File | Content |
|---|---|
| `questions.json` | The questions with their criteria, in the form `Item/1` |
| `answers.json` | The answers |
| `design.json` | The parts and the types |
| `GRADER.md` | The instruction for the grading model |
| `fxgrade.py` | The tool |

## Pass rule, fixed before the first grading

The outcome of an answer is computed by the code of `brain`: `correct` if all required criteria are met, `void` if a required one cannot be judged, otherwise `partial` or `incorrect`. This is done once with the labels and once with the grades.

- **False pass:** the grades give `correct`, and the labels give `partial` or `incorrect`.
- **False fail:** the labels give `correct`, and the grades give `partial` or `incorrect`.
- **Left open:** the grades give `void`. It is neither of the two.
- An answer that the user could not judge is not counted. The report says how many there are.

The rule uses the held-out part and the **first** run of Claude Opus 5.6 (`claude-opus-5-6`). Other models and later runs are information only.

| Order | Condition | Result |
|---|---|---|
| 1 | Fewer than 20 wrong or fewer than 8 correct answers, by the labels | No decision |
| 2 | False passes in more than 5% of the wrong answers | Not passed |
| 3 | More than 10% of the answers left open | Not passed |
| 4 | False fails in more than 25% of the correct answers | Not passed |
| 5 | None of these | Passed, not proven |

The 5% is the target of [18 §3](../../docs/18-evaluation-and-benchmarking.md#3-metrics-and-targets). The other limits are guesses. Conditions 3 and 4 exist because a model that passes nothing has no false pass.

## What the result can show

About 32 of the 45 held-out answers are probably wrong. The labels decide the real number. With 32:

| True rate of false passes | Chance to keep the 5% limit (at most 1 in 32) |
|---|---|
| 5% | 52% |
| 10% | 16% |
| 20% | 1% |

- The test can find a **bad** grader. It cannot prove a good one. With no false pass in 32 answers, the true rate can still be up to 9%.
- To show a rate below 5%, at least 59 wrong answers without one false pass are needed.
- These numbers treat the answers as independent. Three answers belong to each question, so the real uncertainty is larger.

## Grade

An agent session does this. It needs no API key. The tool refuses the held-out part until all 60 answers have labels, and then locks the labels.

1. `fxgrade.py task held-out FOLDER` writes three files to an empty folder outside the repository. Each file has the instruction and one answer to each question, so no grader can compare answers to the same question.
2. Start one new agent for each file, with the model under test. Tell it only this: "Read FILE and follow it. Write the result to FOLDER/grades-N.json."
3. Check which files the agents opened. A run that opened another file does not count, and the result must say so.
4. `fxgrade.py add held-out --model claude-opus-5-6 FOLDER/grades-*.json` checks each quote with the code of `brain`. If a grade is refused, nothing is stored. Give the message to the same agent, as `brain` would do. The report says how many answers were refused.
5. `fxgrade.py report` compares the grades with the labels. Publish only what the user agrees to share.

A run is never replaced: a second one gets the number 2. `fxgrade.py task development FOLDER` works without labels, to try the instruction.

**Trial, 2026-12-24:** three agents (Claude Opus 5.6) graded the 15 development answers, after the pass rule was committed. Each opened only its own file, and no grade was refused. This showed that the steps work. There were no labels then, so it said nothing about accuracy.

`GRADER.md` contains the rules of the tutor skill word for word, and the tool stops if the skill no longer has them. After a change of the model or of these rules, the test must be done again. If the instruction was improved with the held-out answers, new held-out answers are needed.

## Why this is not a `brain` command

It is a test of a model, done now and after a change of the model or the rules. It is not a part of learning, and it must not write to the learning records. So it stays here and uses only two functions of `brain`: the check of the quotes and the computation of the outcome.

## Limits

- The labels are the opinion of one person. That person may know that many answers are wrong, because this page says so.
- The person sees the three answers to a question one after the other. The model sees them in separate files.
- Invented answers can be easier or harder than real ones. The writer is a model of the same family as the graders.
- A tutor judges one answer inside a conversation. Here, one agent judges 15 answers at once.
- An error outside the criteria is not a false pass here. The test does not measure if a tutor writes good criteria.
- The tool needs a terminal for labels. This stops a mistake, but not an agent that imitates a terminal.
- The answers are public, so a later model can know them from its training.
