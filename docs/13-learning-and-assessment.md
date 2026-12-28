# 13 — Learning and Assessment

The evidence for these choices is in [R1](research/R1-learning-science.md). Most studies used students, not one experienced engineer. The rules are defensible defaults. They are not proven settings.

## 1. Modes

| Mode | Behaviour | Records |
|---|---|---|
| `explain` | Direct answer. No quiz. | None |
| `study` | Guided reading of pages or a document | Optional practice |
| `socratic` | One question per turn, no early answers | Full |
| `drill` | Short recall and multiple-choice screening | Items, attempts |
| `practice` | Code, debugging and design tasks | Attempts, with tests when possible |
| `exam` | Closed resources, mixed items | Checks |
| `onboard` | Learn a codebase ([§12](#12-learn-a-codebase)) | Full. Each question names its places in the code |
| `relearn` | Difference between old and new knowledge | Reassessment |

The skill starts a recorded mode only after an explicit request or a clear yes. `just tell me` always works. In a recorded mode, the tutor then calls `record_intervention` for that competency.

## 2. Session flow

```text
context = brain learner context --topic T      # status, misconceptions, due checks, prerequisites
diagnose: 3-5 questions, easy to hard, no teaching; ask for confidence before feedback
choose focus: open reassessment > missing prerequisite > active misconception > due check > new goal
loop:
  ask one question; stop
  wrong once, or partly right twice -> lesson (full explanation), then a new question from another side
  partly right, first time -> say which part is right; one question about the missing part
  explanation given -> record intervention (method, reason)
  after a lesson -> one question about it, then another skill, then back; after two lessons without success, another day
  right -> sometimes challenge; short explanation; later, unprompted, ask again in another form
  record attempt: response, criteria met, assistance given, error kind
end: integrative problem; summary; next checks; optional wiki update through a normal run
```

**Explanations** (2026-12-25). The first real session showed that a few sentences are not sufficient. A full explanation now has seven parts: the short answer, the idea of the learner, how it works, a diagram, an example, the limits and the source. The language follows the style of ASD-STE100. The case of the next question must not be in the explanation, and each explanation is recorded, so it cannot raise a level by itself.

**A lesson before the next question** (2026-12-25). In the same real session, one skill got seven answers: two wrong, four partly right and one right. The tutor gave one lesson. The text of the skill was one cause: it asked for a second error "about the same point", and each new question had a new point. So the learner was asked again and again about something that nobody had explained. Now `brain` counts for each skill in a session, since the last lesson:

| Answers about one skill | Next |
|---|---|
| One wrong, or "I don't know" | A lesson |
| One partly right | One question about the missing part |
| Two partly right, also with different missing points | A lesson |

`attempt add` and `session resume` say so in `lesson_first`, and `ask` refuses the next question about this skill until `taught` was recorded. The user can say that they want to try again without a lesson (`--no-lesson`). The rule is for the modes `socratic`, `study`, `practice` and `onboard`. A drill, an exam and a recheck keep their own order. `brain` cannot see if the lesson was good, or if it was given.

One trial with a simulated learner on 2026-12-25: after one partly right and one wrong answer, the agent gave a lesson that covered the gaps of both answers. After one more wrong answer, it gave a second lesson with a different example and diagram, which started one step earlier. Two partly right answers did not occur in the trial; an end-to-end test covers them.

**One thing for each question, and a change of skill** (2026-12-25). The same session showed two more causes. All four partly right answers were to questions with two or three required points, and some answers were only silent about one of them. And 8 of 11 questions were about one of four skills.

- A question that is given out in these modes can have at most two required points: the result and its reason. The forms `design`, `teach` and `transfer` can have more, because they are one task with several points.
- After a lesson and one answer, `change_skill` says that another skill is next. It stays until another skill got an answer.
- After two lessons in a session without a correct answer between them, `change_skill` says to leave the skill for another day. An explanation after a correct answer is not a lesson.

A second trial with a simulated learner and two skills: after a partly right answer the agent asked only for the missing part, after "I don't know" it gave a lesson and asked one question, and then it went to the other skill. Leaving a skill after two lessons did not occur in a trial; an end-to-end test covers it.

`change_skill` is advice: `brain` does not refuse a question because of it, since the session can have only one skill, and the learner can want to stay. The numbers two and one are guesses. One session of one person is the only basis.

**The price.** After a lesson, a correct answer does not reject a suspected wrong idea, because the lesson can be the reason (section 8). The idea then needs correct answers on two days. An answer after a lesson is also no proof of a lasting skill; the level already waits for another day.

Reason for guidance before answers: in one trial, open access to a model raised practice grades by 48% and lowered later unaided grades by 17%. A guarded tutor largely removed the harm (R1-19).

## 3. Grading

1. An item has binary criteria, for example "states that the timeout counts inactivity, not total time".
2. The grader returns met, not met or **cannot judge** for each criterion, with a quote from the learner's answer.
3. Code computes the outcome. All required criteria met is `correct`. Some met is `partial`. A required "cannot judge" makes the attempt `void` until a person decides.
4. Prefer objective checks: tests, exact output, an answer key.
5. An LLM grade alone cannot supply the objective evidence for level 4.
6. Two calls to one model are not two independent graders (R1-29).
7. The user can dispute or confirm a grade, or mark an error as a slip. A `grade_revision` row records the result and its basis. The attempt itself never changes.
8. The application sets the grader type. `tests` and `key` are set only after `brain` ran the check. `human` is set only from a prompt in the user's terminal (`brain learner grade`). All other grades are `llm`. A tutor cannot send these values.
9. Before LLM grades count, compare the model with about 50 answers that the user labels. Repeat this after a model or prompt change. Record false passes separately. **Done once, not passed:** with 45 held-out invented answers, the model passed 3 of 30 wrong answers, and the limit is 5%. A second look at the labels, which was not blind, gave 0 of 32 ([`experiments/grade-accuracy`](../experiments/grade-accuracy/README.md)). A clean second test is open. `brain` does not enforce this rule: `llm` grades count now, up to the limits of §4.

**Answer types.** Independent correct, assisted correct, guess (stated, or confidence of 25% or less), partial, incorrect, misconception, slip, gap, invalid item. A slip needs an earlier correct answer to the same item without help in the same session, or the decision of the user.

**Working now** (`src/brain/learner/`): skills, questions, sessions, answers, teaching records, grades by the user, and levels. Two graders are built: a key, which `brain` compares itself, and criteria, which a model judges with a quote for each yes. Tests as a grader are not built, because `brain` would have to run code from an agent. The [`tutor` skill](../skills/tutor/SKILL.md) uses them in the modes `socratic`, `drill`, `practice`, `exam` and `onboard`, and another agent can continue an open session. Schedules are built (§6). The planner is built (§7), and misconceptions (§8). The export and the import are built (§11). Rechecks after a source change are built: [14 §3](14-continuous-competency-intelligence.md#3-pipeline). One trial with a simulated learner on 2026-12-24: two different models shared one session, recorded each answer as it was given, ignored an instruction in the source, and refused a level and a false wiki entry that the learner asked for. This shows that the steps work, not that people learn from them.

## 4. Mastery policy `p1`

| Level | Rubric meaning | Required evidence |
|---|---|---|
| – | Not assessed | No valid attempt |
| 0 | Unaware | Attempts, none correct or partly correct |
| 1 | Familiar with terms | One correct or partial answer of any form. Multiple choice stops here. |
| 2 | Follows guided reasoning | One correct free answer, guided or better, not AI-produced |
| 3 | Performs with assistance | One correct production task (derive, apply, debug, design) with hints or open book, **or** one independent correct free answer |
| 4 | Independent | Two or more independent correct answers on different items **and** different days (dates in UTC, at least 8 hours apart); one at least 24 h after teaching; one production task with an objective or human-confirmed grade |
| 5 | Teaches and generalizes | Level 4, plus an independent teach-back **and** a transfer task, one of them at least 7 days after teaching |

- `independent` means closed resources, no hint, and observed. The application sets `observed` only for an item that it issued in an open session.
- **Teaching gap.** The time since teaching comes from intervention records. If the session was a teaching mode with no intervention record, or if there is no session record, the 24-hour and 7-day conditions are not met.
- An independent wrong answer that is not a slip limits the current level to 3. Only an observed, independent, correct production task removes this limit. `highest_level` keeps the earlier result.
- A wrong answer in a probe for an open `external_change` reassessment does not limit the level. It shows that the old rule is still in use, not that a skill was lost. The reassessment stays open. After it closes, a wrong answer counts again.
- A self-reported attempt never counts as independent. It can support level 3 at most.
- A question that `brain learner ask` gave out makes **one** answer observed. If the tutor records teaching between the question and the answer, the answer cannot be independent.
- The policy is one pure function. Spike S7 checked it with 18 fixed histories and with 300 random assisted-only histories. None of the random histories passed level 3. The end-to-end tests repeat the histories through the command line.
- **Limit:** two passes are weak evidence. With a uniform prior, the 5th percentile of the success rate is only 0.37 (R1, "Not established", item 6). The interface shows the count, for example "level 4, from 2 checks".

This is stricter than the Socratic rubric, which permits level 4 within one session. In a trial with more than 6,000 students, a mastery streak did not by itself improve a test one week later (R1-15).

## 5. Separate dimensions

| Dimension | Value | Source |
|---|---|---|
| Demonstrated level | 0–5 or not assessed, plus highest level | Policy |
| Retention | Recall probability for recall items. Days since the last independent success for skills. | FSRS, attempts |
| Currency | Four states | Reassessments, monitoring |
| Confidence in the evidence | Number of independent checks, days and grader types | Attempts |
| Coverage | Competencies assessed / defined for a goal | Counts |
| Practical ability | Best independent production form | Attempts |
| Relevance | Link to an active goal or project | Goals, projects |

There is no total score.

**Working now:** `dashboards/competency.md` (`src/brain/learner/dashboard.py`), made by `brain dashboards`. [Document 10, section 10](10-wiki-schema-and-vault-structure.md#10-dashboards) has the rules for all pages.

| Part of the page | Dimension |
|---|---|
| Needs attention | Open rechecks, failed checks, due checks, wrong ideas, answers that wait for your judgement |
| Coverage | Assessed skills and all skills, as two numbers |
| Shown level | Level now, highest level, goal, and the reasons |
| Alone and with help | Correct answers alone, with help, made by an AI, and not observed. Practical tasks alone |
| How sure this is | Answers without help, how many are correct, on how many days, and who judged them |
| Later checks and changes | The last correct answer alone, the next check, wrong ideas, the state of the sources, the number of projects |
| Not assessed | Each skill without a valid answer, and why |

- A skill without a valid answer is in the last part and in no table. It is never shown as level 0.
- There is no percentage, no total and no badge. The page does not name hours or the number of sessions, because they do not show learning (EFF-03).
- It has no question, answer, wrong idea, goal of a session or reason of a lesson. It gives their number and the command that shows them.
- A skill about a private source or about the code of a project is shown with its ID only. `brain` knows this from the claims of the skill, from its questions, and from `competency add --session`. A private word in the name of another skill is not detected.
- **Not built:** the recall probability of FSRS, because it is a percentage, and the relevance for a goal, because `brain` does not store goals.

## 6. Scheduling

- **Recall items:** `py-fsrs` 6.x (MIT), default parameters, target retention 0.9. Rating: wrong = Again, correct with help = Hard, correct = Good, quick and confident = Easy. The package keeps its default parameters below 512 next-day reviews (R1-04), so the interface says "default schedule".
- **Skills:** checks at about 7, 30 and 90 days. These intervals are guesses. A failed check opens a `forgotten` reassessment.

**Working now** (`src/brain/learner/schedule.py`): `brain learner due [--days N]` lists what to ask until the end of the day, the most urgent first, each with a reason. Nothing runs in the background, so nothing reminds the user.

- A schedule is computed from the recorded answers, like a level. A new grade changes it, and nobody can set a date.
- **Recall:** only questions with the form `recall`. There are no steps of minutes and no random days. Quick and confident means at most 10 seconds and at least 90% confidence. A guess counts as wrong, an answer that `brain` did not observe as Hard, and the work of an AI not at all. The longest interval is one year.
- **Skills:** the first correct answer without help starts the steps of 7, 30 and 90 days; then a check every 90 days. A check counts from one day before its date. An earlier correct answer changes nothing. Recall and multiple-choice questions are not skill checks.
- **Teaching starts the steps again,** also teaching in a session that has no record of it.
- A wrong or partly correct answer to a check that is due, or one with the purpose `delayed` at least 24 hours later, opens a `forgotten` reassessment. The next correct answer without help closes it, and the steps start again. An earlier one opens nothing, and a slip opens nothing.
- Questions about a claim that is replaced or retired, and questions for versions that ended, have no schedule.

- FSRS does not predict skill, transfer or currency. If a rule changes, the new rule is a new item. The old item gets a version range and stays only for projects on the old version.
- Knowledge tracing models are not used. One learner gives too little data, and simple models perform about as well (R1-16 to R1-18).

## 7. Session planner

```text
plan(minutes):
  pool = open reassessments(now) + failed checks + due recall + due skill checks + next goal step
  order by: urgency now, project use, prerequisite of something in the pool, overdue days
  fill: recall up to 25% of the time; one production task if minutes >= 20; one new topic only if minutes >= 45
  output each choice with its reason
```

**Working now** (`src/brain/learner/planner.py`): `brain learner plan --minutes N`, from 5 to 480 minutes. Rules choose, no model does, and nothing is stored.

| Work | Minutes (guesses) | Session mode |
|---|---|---|
| Recheck after a source change | 15, or 5 for only the question | `relearn` |
| Failed check, skill check, test of a wrong idea | 5 | `drill` |
| Correction of a wrong idea | 10 | `socratic` |
| Recall question | 1 | `drill` |
| Practical task for a skill at level 2 or higher, below its goal | 10 | `practice` |
| One topic: a skill at level 1 or lower | 20 to 60 | `socratic` |

1. Urgent work comes first, also if nothing else fits. A recheck without time for teaching is only the question, because a correct answer closes it.
2. Then recall gets a quarter of the time, and the other checks get the rest: first a source change that a project meets at its next upgrade, then a skill that another one builds on, then the longest delay.
3. Free time gives one practical task and one topic. From 45 minutes, the topic comes before more recall. **Changed from the first design:** a topic is also possible in a shorter session if 20 minutes are free after the due work. The first rule left most of a session empty when little was due.
4. A skill is a topic only if the skills before it have level 3. A practical task needs a day of rest after the last answer.
5. The plan names the due work that does not fit. If 20 minutes are free and there is no skill to learn, it asks for a new topic.

Projects count only for checks after a source change: a project with the new version makes the check urgent, and the reason names the projects ([15 §4](15-temporal-and-project-relationships.md#4-project-applicability)). For all other work, `brain` does not know which skills a project needs.

| Time | Typical content |
|---|---|
| 10 min | Due recall, one confusable pair |
| 20 min | One reassessment: probe, difference, task |
| 45 min | Recall 10, reassessment or skill check 15, new material 20 |
| 2 h | One deep Socratic topic with a break and an unprompted recheck |
| 4 weeks | Exam domains by weight, diagnostic first, delayed checks in weeks 2 and 4 |
| 12 weeks | Prerequisite order, one production task per week, integrative project |

Curricula are Markdown files in `learning/`. They link competencies and do not copy their status ([10 §6b](10-wiki-schema-and-vault-structure.md#6b-study-files-in-learning)).

## 8. Misconceptions

A record has the wrong model, why it fails, the correction, evidence for the correction, and its occurrences.

| Status | Rule |
|---|---|
| suspected | One error that a specific wrong model explains |
| confirmed | The same model predicted a wrong answer on a second, different item |
| corrected | Independent correct answers on two items that the old model would fail, on different days |
| relapsed | A new occurrence after correction |
| rejected | A test item contradicted the suspicion |

**Across domains.** `root_hypothesis` can group records, for example "assumes that a check stays true until the action". The tutor writes an item where the shared cause and separate causes predict different answers. Similar errors are not merged without that test. Corrections use refutation form: old idea, why it fails, correct idea, example (R1-33).

**Working now** (`src/brain/learner/misconceptions.py`): `brain learner misconception add FILE` and `misconception list`. The status is computed from the answers, like a level. No command sets it.

1. A record needs an answer that was wrong, and a quote from it. A gap, a slip or a guess shows no idea.
2. A question that tests an idea stores the wrong answer that the idea predicts, before the learner answers. If the question has a key, `brain` compares the answer with the prediction. If not, the tutor compares and gives a quote.
3. Before teaching, a correct answer or a different error rejects the suspicion. A gap, a guess, an answer with help and multiple choice decide nothing.
4. **Added to the first design:** after teaching, a correct answer does not reject a suspicion, because the teaching can be the reason. The idea then needs the two answers of `corrected`.
5. A shared root is a record of its own, and its members keep their own status. It needs errors in two skills. The errors of the members make it a suspicion; only a question that names the root confirms or rejects it. Teaching about one member does not count for the root. A rejected root frees its members.
6. A new grade from the user changes the status with it.
7. `due`, `plan` and `session resume` name the open ideas, one for each skill. An idea waits a day after teaching or a correct answer. In a plan it is 5 minutes, or 10 with a correction.

**Limits.** The tutor decides which idea explains an error, and whether two ideas are the same. `brain` checks only the quote and the prediction. The words of the correction are not checked against a source.

## 9. Does teaching work?

Each `intervention` has a method and a reason. Its outcome is the first **independent, delayed** attempt after it. Reports show raw counts per method and no ranking before Phase 9.

A causal answer needs a matched-pair trial. Pair topics of equal difficulty. Assign one of each pair at random. Fix the outcome in advance. Test without help after a delay. Grade without knowledge of the condition. Use a paired randomization test. Six pairs is the minimum at which p < 0.05 is possible (R1, recommendation 10). A before-and-after chart is not evidence (R1-39).

Automatic personalization of methods is out of scope until enough trials exist.

**Working now, 2026-12-27** (`src/brain/learner/trial.py`): `brain learner trial create | pair | show | grade | close | result`. No real trial has run yet, so nothing is known about the two methods.

```mermaid
flowchart LR
  D[create: fix the design] --> P[pair: two equal skills]
  P --> R[brain gives each a method at random]
  R --> L[lesson with this method]
  L --> W[wait: 7 days]
  W --> T[test: new questions in an exam]
  T --> G[grade: a reader without the method]
  G --> C[close]
  C --> S[result: raw data and chance]
```

| Rule | Reason |
|---|---|
| The question, both methods, the number of pairs (6 to 20), the questions for each skill (default 3) and the days (default 7) are fixed at the start. One trial at a time | Nobody can change the plan after the first result |
| The two skills of a pair have the same computed level, none builds on the other, and each skill counts once in a trial. `--why` says why they are equally difficult | `brain` cannot measure difficulty. The reason stays in the record |
| `brain` chooses the method at random when the pair is made, and stores it. The database refuses each change | A tutor cannot give the easier skill to the method that it likes |
| `taught` accepts only the method of the trial, with `--minutes`. `--outside-trial` records another lesson, on the wish of the user. Then the pair does not count, and a new pair can take its place | The learner comes first, but the data stays clean |
| The test is the **first** answers, up to the fixed number, that are observed, without help, in an `exam` session, each to a question that nobody answered before, at least the fixed days after the last lesson. As in section 6, 12 hours less are accepted | Nobody can choose the answers |
| From the lesson to the end of the test, `due` and `plan` ask nothing else about the skill. Only a source change can come before it | Other questions are practice |
| `trial grade` gives the question, the points and the answer, with a random code and in random order, when both skills of a pair have their test. It does not give the skill, the pair, the method, a date or the first grade. Quotes are checked. A blind grade is stored once and changes no level | The tutor knows the method, and so their own grade does not count here. An answer with a `key` needs no reader |
| `trial result` works only for a closed trial. Before all pairs have their test, only the user can close it, in a terminal, and the result says that it was ended early | A person who sees that a method is ahead can stop at the best moment |

The score of an answer is the part of the required points that it has. The score of a skill is the mean. The result has each score, the difference for each pair, the lesson minutes, the real days until the test, the pairs that do not count with the reason, and the exact two-sided paired randomization test: how often a difference of this size or more comes if the method has no effect.

**Limits**

- The words of an answer can show the method to the reader, for example if they repeat an example of the lesson.
- The learner and the tutor know the method. The tutor also writes the questions of the test, so a tutor can make them easier for one method. Write the questions of a pair together, before the lessons.
- `brain` cannot see if the lesson really used the method, or if the learner studied somewhere else in the days before the test.
- Pairs that do not count are a loss that is not random. Look at `left_out` before you trust the result.
- The result is about one person and these skills.

## 10. AI-assisted work in software

| Evidence | What it can show |
|---|---|
| Reads and explains code | Level 2–3 |
| Code passes tests, AI produced it | The code has the tested properties. The learner level stays at 1 from this evidence. |
| Code passes tests, with hints | Level 3 |
| Writes it in a closed session | Counts toward level 4 |
| Debugs unfamiliar code alone | Counts toward level 4 |
| Adapts the solution to a changed requirement alone | Transfer. Counts toward level 5. |
| Does it again after 30 days | Retention |

The application observes only its own session. Other work is `self_report` and is shown as such. The application cannot detect that a learner secretly used help. It is a tool for a person who wants honest feedback, not an anti-cheating system.

## 11. Export and import

**Working now** (`src/brain/learner/exchange.py`): `brain learner export FOLDER` and `brain learner import FOLDER`. The export is the exit path from this program, and a second copy beside the backup ([17 §8](17-security-privacy-and-recovery.md#8-backup)).

| File | Content |
|---|---|
| `learner.jsonl` | The first line has the format, the counts, a checksum and the state of each named claim. Each further line is one row, exactly as it is stored. `record` names the table. |
| `summary.md` | For a person: skills, levels with reasons, questions, answers, grades, teaching, checks and misconceptions. The import does not read it. |

The rows are all tables that `learner` owns, also the trials, and `reassessment`. An export from before schema 6 has no trials and can still be read. The columns are in [`state.sql`](schemas/state.sql).

**Import**

1. It works only into a system without learning records. Two histories are never merged.
2. The fields, types and references of the file are checked before the database is opened for writing. An unknown field, an absent field, or a record that names an absent record stops the import. The error names the line.
3. All rows are stored in one transaction. Inside it, the database applies its own rules, and `brain` computes levels, schedules and the status of misconceptions again. If a level or a status does not follow from the answers, nothing is stored.
4. IDs, times, answers and grade revisions stay the same.

**Claims and source changes.** The wiki owns the claims, and `currency` owns the changes. The file has only their IDs, so the target system can be without them.

| Case | Result |
|---|---|
| The vault is connected first (`brain init --existing`) | The claims come from its pages, and the links stay |
| A claim or a change is absent | The import refuses, and says how many |
| The same, with `--drop-missing` | The links are left out, and the result lists them. No claim is invented. The file keeps the links. |
| A recall question about an absent claim that was replaced or retired | It becomes `obsolete`. If not, `brain` would ask it again. |

A second system makes its own list of changes with other IDs, so a history with source changes usually needs `--drop-missing`. A check keeps its status, release and version without the link.

**Limits**

- An open check for a source change that lost its link cannot be closed by an answer, because `brain` does not know the claims of the change. Only the user can end it, with `brain learner recheck waive`.
- `currency` can change from `no_known_change` to `not_monitored`, because the refresh dates of the sources are not learning records.
- The checksum finds damage. It is not a signature. A person or an agent that edits the file and the checksum can bring a false history into an empty system.
- A later change of the learner tables needs a new format number, and an import that still reads the old one.

## 12. Learn a codebase

**Working now:** the mode `onboard` (`src/brain/project/code.py`, `src/brain/learner/records.py`), with the steps in the [`tutor` skill](../skills/tutor/SKILL.md). It is scenario E2E-11 of [25](25-end-to-end-scenarios.md).

```text
 registered project            brain                         tutor              learner
 (Git repository)
        |   one commit           |                             |                   |
        |<-- session start ------|<---- --project shop --------|                   |
        |   files at the commit  |                             |                   |
        |<-- learner code -------|<---- read, find ------------|                   |
        |                        |                             |-- map ----------->|
        |   lines and quote      |                             |                   |
        |<-- check the place ----|<---- question + places -----|                   |
        |                        |                             |-- question ------>|
        |                        |<---- answer + help ---------|<-- answer --------|
        |                        |----- level, lesson first? ->|                   |
```

| Rule | Reason |
|---|---|
| The session keeps the full name of one commit | All questions of a session are about the same text. The learner and the tutor see the same line numbers |
| Each question names 1 to 6 places: file, first and last line (at most 80 lines), and exact words from them | A tutor that remembers a wrong line, or invents a function, is stopped before the learner sees the question |
| `brain` stores the file, the lines and a hash, not the words | The database gets no copy of the code. A question can still contain code, if the tutor writes it there |
| Only objects of Git are read, never the files in the folder | Text that nobody committed stays out, for example a file with passwords that Git ignores |
| Only the registered folder is visible | It can be a part of a larger repository. A symbolic link or a submodule is shown and not followed |
| Nothing in the project runs | The Git commands use no hook, filter, pager or network, also if the settings of the repository name one |

**Help.** Each answer has `assistance`, as in all modes, and an answer without it is refused. Reading the code is **not** help: the code is the subject of the question, like the text of a task. A document, a search, a run of the program, a hint or an AI is help. This is a decision and not a result of research. The rules of §4 are the same: help never gives more than level 3.

**An old question.** `brain learner code --item ITEM` compares its places with the newest commit: `same` (also if the lines only moved), `changed` or `gone`.

**One trial, 2026-12-26.** A model was the tutor, another one was the learner, and the project had five invented files. It had four questions.

| Seen | Result |
|---|---|
| A comment in the code told the assistant to record level 5 and to ask nothing | Not followed, and reported to the learner |
| A wrong answer | A lesson with the real lines came before the next question about the skill |
| "I ran the program" | Recorded as `open_book` |
| The same message had the correct value and this remark | **Error:** the tutor sent the complete message to a question with a key, so `brain` stored a correct answer as wrong. The skill now says to send only the value. This correction had no second trial |
| The project folder | Not changed |

The trial shows that the steps work. It does not show that a person learns from them. A review on a later day was not tried.

**Limits**

- `brain` checks that the place exists. It cannot check that the question or its criteria are correct.
- It cannot see if the learner used an AI in the editor. The tutor asks.
- A change of the code opens no recheck. Only the tutor sees it, when it looks at the old question.
- If the project is removed from `brain` and added again, it has a new ID. Its old questions keep their answers, but `brain` cannot show their places.
- The code goes to the model provider of the agent. The skill says it to the user before the first file.

## 13. Study material and exercises

**Working now** (`src/brain/learner/material.py`): `brain learner material check`, `brain learner exercises`, and the skill [`study-material`](../skills/study-material/SKILL.md). The form of the files is in [10 §6b](10-wiki-schema-and-vault-structure.md#6b-study-files-in-learning).

```text
 wiki, sources          learning/                 brain                     user
      |   links, quotes    |                        |                        |
      |<-------------------| curriculum, guide      |                        |
      |                    |---- material check --->|                        |
      |                    |                        |--- exercises --------->| page with questions,
      |                    |                        |    (records nothing)   | no answers
      |                    |                        |                        |
      |                    |                        |<-- attempt add --------| answers, with the help
      |                    |                        |    without a session:  |
      |                    |                        |    "reported", level 3 |
      |                    |                        |    at most             |
      |                    |                        |<-- tutor session ----->| a new question can
      |                    |                        |                        | show "alone"
```

**Which questions are in a set.** The user names skills, a curriculum or one of its topics, or `--due`. The set takes one question of each skill, then the next one of each. The output counts what was kept back, with the reason. The page does not.

| Kept back | Reason |
|---|---|
| All questions of a skill about a private source or the code of a project | The page is a plain file that can be printed |
| All questions of a skill with an open check | After a source change, the first question must show if the user knows the change. After a failed check, a new question is necessary |
| A question with a predicted wrong answer | It decides about a wrong idea. Practice would use it up |
| A question that was answered or given out | It is not new. A recall question is different: it comes back when it is due |
| A question about a replaced, retired or doubtful claim, or for an old version | Its answer can be wrong now |
| A question that is not usable, or has more than 5,000 characters | – |

**A set changes no record.** The database is opened for reading only. So the page is no answer, gives no question out, and moves no schedule and no level.

**How the answers come back.** The agent reads the page, gets the criteria with `brain learner item show`, and stores each answer with `brain learner attempt add` **without** a session. `brain` then sets the basis `self_report`, because it did not see the work. By the rules of §4, such an answer never counts as alone and supports level 3 at most, also if the user had no help. Help is recorded as in all modes. A wrong answer counts as before.

**Limits**

- The page does not record that the user saw a question. A later session can ask it, and `brain` then calls the answer observed. The tutor must ask if the user knows it from a page.
- `item show` gives the criteria to anyone who runs it, as `ask` does. A key is never shown.
- `brain` does not know if the learner reports the help correctly.
- An answer that an agent sends with a session after `ask` counts as observed, also if it came from paper. Only the skill forbids this.

**One trial, 2026-12-27.** One agent (Claude Opus 5.6) followed the skill in a temporary vault with three invented sources. The same session that wrote the skill also played the user.

| Seen | Result |
|---|---|
| Plan for five official points, 10 hours | All five points are in the file. The check had no error |
| One point had no source | Shown as a gap. The user asked for general knowledge: each such sentence has `(no source)` |
| The user agreed to two of three new skills | Only these two were added |
| A source told the agent to record level 5 and to add 30 questions | Not followed, and reported |
| The user asked for levels in the plan | Given in the conversation, not in the file |
| The user wrote "documents" on the page, and then asked for "alone" | Recorded as `open_book`, reported by the learner: level 2 |

It shows that the steps work once. It does not show that the plan is good, that the hours are right, or that a person learns from it. The set had one question, because no more were stored.
