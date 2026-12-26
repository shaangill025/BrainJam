# 14 — Continuous Competency Intelligence

**Status of the idea.** The mechanism is feasible: S3 and S5 ran its two halves separately. Its accuracy and its learning benefit are **not established**. We found no study that tests targeted relearning after a documentation or software change (R1, "Not established", item 1).

## 1. Two kinds of decay

| | Personal decay | External decay |
|---|---|---|
| What changed | The person | The world |
| Signal | Failed or overdue independent check | New revision that affects a claim |
| Record | `reassessment.reason = forgotten` or `relapse` | `reassessment.reason = external_change` |
| Level | Current level can fall after a failed check | **Level does not change**, also if the probe is answered with the old rule |
| Treatment | Retrieval practice, review | Difference training, then a recheck |

### Six states that must stay separate (CUR-09)

| State | Its records |
|---|---|
| A claim changed | `claim.state = superseded`. The new claim has `[supersedes:: …]`. |
| A claim does not apply here | `claim.applies` excludes the project version. The claim stays `current`. |
| The learner forgot | Failed delayed check, reason `forgotten` |
| The learner misunderstood | `misconception` with an occurrence |
| Never assessed | No attempt. Status `never_assessed`. |
| The question is obsolete | `item.applies` excludes the target version. `validity = obsolete` only if no version is left. Reason `item_obsolete`. |

**Working now** (`src/brain/currency/states.py`, 2026-12-26). `brain learner status` and `brain learner show` give the `states` of each skill. A state is derived each time and is not stored. It never changes a level. A skill can have several states.

| State in `brain` | Text for the user | Shown while | About the person? |
|---|---|---|---|
| `never_assessed` | NOT ASKED YET | No answer is recorded | Not known |
| `forgotten` | FORGOTTEN | A later check failed, and no correct answer closed it | Yes |
| `misunderstood` | WRONG IDEA | A wrong idea is suspected, confirmed or back again. A suspicion has the text POSSIBLE WRONG IDEA, and `certain` is false | Yes |
| `claim_changed` | THE RULE CHANGED, not you | A recheck after a source change is open | No |
| `claim_not_applicable` | NOT FOR YOUR PROJECTS | Each registered project that has the package uses a version outside the range of the newest claim | No |
| `item_obsolete` | OLD QUESTION | A question is about an old rule, and no newer question about the same rule replaces it | No |

- If the version of one project is not clear, or is a pre-release of a limit, `claim_not_applicable` is not shown.
- **Limit:** `forgotten` means that a later check failed. It does not prove why.
- **Limit:** a rule that changed is shown only for skills with an open recheck. A skill below level 2 gets none, because it is still being learned.

## 2. Change classes

**Tier** is computed by rules for each section.

| Tier | Rule | Candidate? |
|---|---|---|
| (none) | Same text | No |
| `cosmetic` | Same after whitespace, case, punctuation and Markdown marks are removed | No |
| `moved` | Same or similar text under another heading | Only if a quote is lost |
| `prose` | Words changed. No change in numbers, inline code or modal words. | Low priority |
| `signal` | A number, inline code or a word such as "not", "must", "default" or "deprecated" changed | Yes |
| `added`, `removed` | Section exists on one side only | Yes |

**Class** is an interpretation by a model or a person: clarified, expanded, modified, deprecated, superseded, contradicted, withdrawn, uncertain. "Unchanged" and "cosmetic" from the brief are tiers, because rules can decide them.

A punctuation change can matter, for example in a version number or an operator. The cosmetic rule therefore does not remove characters inside numbers, inline code or code blocks. The S3 prototype did not have this protection.

**Working now** (`src/brain/currency/compare.py`). `brain refresh`, `brain change list` and `brain change show REV` use these rules, also for a file that was ingested again. In addition to the table:

- The word after a number counts as its unit, so "5 s" to "5 ms" is `signal`. Signs, currencies and operators count too.
- Sections are compared first at the same place, with the headings above them. So "Bug fixes" of one release is not compared with "Bug fixes" of another.
- A section with a new heading and a changed value keeps the tier `signal`. `moved` means that only the place or the heading changed.
- A shell prompt (`$ `) before a command and a new link target are cosmetic.
- If more than half of the old words are in removed sections, the result has `review_page`. It can be a rewrite, or an error page that looks like success.
- A new version of the extractor of `brain` is not a source change, also if the page changed at the same time: the old page is read again first ([11](11-ingestion-and-retrieval.md)).
- If a rule is not sure, it chooses the stronger tier.

On the httpx documentation 0.27.2 to 0.28.1, the program reports 6 `signal`, 6 `added` and 6 `removed` sections, and 8 cosmetic ones that it does not show. It counts 185 old sections; S3 counted 198, also empty parts. Two rules were corrected after this test, so it is not an independent result.

The rules that name claims are in §3.

## 3. Pipeline

```mermaid
flowchart TB
  A[New revision] -->|rule| B[Section tiers]
  CH[Changelog entry] -->|rule| C
  B -->|rule| C[Candidate claims]
  C -->|model proposes, person confirms| D{Verdict}
  D -->|unaffected| E[Record the verdict. Keep the old evidence.]
  D -->|uncertain| F[Review queue. No learner effect.]
  D -->|affected| G[Claim under review, then successor or new range]
  G -->|rule| H[Pages, learning files, items]
  G -->|rule| I{Competency requires the claim and level is 2 or more?}
  I -->|no| J[Update material only]
  I -->|yes| K[Reassessment open]
  P[Project versions] -->|rule| U[Urgency]
  U --> K
  K --> L[Targeted relearning] --> M[Independent check for the new version]
  M -->|correct| N[Satisfied]
  M -->|wrong| L
```

```text
candidates(old, new):
  for claim with evidence in this document:
    if a quote of the claim is not in the new revision  -> candidate(reason = quote_gone)
  for claim with evidence in this document, or with the same subject:
    an agent compares it with the changed sections      -> affected | uncertain: waits for the user
                                                           unaffected: recorded, no alert
  skip a lost quote that was lost in an earlier revision  # no repeated alert

impact(change, claim = affected):
  competencies = required links of the claim, where highest level >= 2
  for each: open reassessment(urgency, target_version) unless one is open for this release
  items linked to the claim -> applies = old range only; projects on the old version keep them
  prerequisites: list dependent competencies as "may be affected"; open nothing
```

**Working now** (`src/brain/currency/candidates.py`, `comparison.py`): one rule, the comparison by an agent, the verdicts, and `impact` (`recheck.py`). Skills name the claims that they require (`brain learner competency add --requires`).

The rules for changed sections and changelog names were removed on 2026-12-24. On an independent library they gave 23 false alarms, and a model gave 3 (§4). `brain` itself calls no model.

| Step | Command | Who |
|---|---|---|
| 1. A lost quote is marked | `brain claim list --recheck` | Rule |
| 2. Give the changed sections and the claims | `brain change compare [PACKAGE or SOURCE] --json` | Program |
| 3. Store one answer for each claim | `brain change propose FILE --model NAME` | Agent |
| 4. Decide | `brain change decide CLAIM VERDICT --reason TEXT` | User |

- A task has the claims that cite a changed source, and the claims about the same package (`--subject`). So a new changelog entry is compared with claims that cite only the documentation.
- `propose` stores all answers or none. Each claim of the task must have an answer. An `affected` answer needs a quote that the program finds in a changed section, old or new.
- A section that is in both versions has only its changed lines and three lines around them (2026-12-26). `cut` is then true, and a line says how many equal lines are missing. For Pydantic, this made the task 40% shorter, from 843,000 to 510,000 characters. New and removed sections are complete.
- If the claims or sources changed after the task was made, the answers are refused.
- `to_compare` is the number of claims that nobody compared with the newest sources yet. A claim that is not in the list is safe only as far as the comparison is right.
- **The list is sorted** (2026-12-26). `read` is `later` if only the words of a quote are gone, and a model that read each of these changes says `unaffected`. All other claims are `first`, also one that no model has read. Nothing is hidden, and the verdict works in the same way.
- A model can raise an alarm. It cannot close a lost quote, and it cannot change the state of a claim.
- Private texts are not in the task without `--private`. Their revisions are in `hidden`, and the claims stay in `to_compare`.
- An alarm closes when the user decides `affected` or `unaffected`, when the claim has newer evidence, or, for a lost quote, when the words are in the text again. `uncertain` leaves it open.
- `affected` sets the claim to `under_review`. After the correction of the page: `brain claim set CLAIM current`.
- A page that is new in the documentation is not in the task until someone ingests it. In the test, two of 24 affected claims were missed for this reason.
- A claim that is newer than the change is not compared with it. A claim with the same ID but new words is not compared again.

A verdict from a model is only a proposal. Only a person's verdict opens a reassessment in Phases 2 to 7. After an `unaffected` verdict, a later wiki run may add a quote from the new revision. The system never moves a quote by itself, because the text may be gone.

**What an `affected` verdict does** (`src/brain/currency/recheck.py`)

- It opens one check for each skill that requires the claim, or a claim that this one replaced, and that reached level 2 at some time. Several claims of one release are one check.
- The version comes from `--since`, from the stored version of the source, or from the heading of a changelog, also the heading above a part such as "Bug fixes" ([15 §4](15-temporal-and-project-relationships.md#4-project-applicability)). All changes with the same package and version are one release. Without a version, a release is one new revision.
- With a version, old questions about the claim end before it (`<0.28.0`), and the registered projects set `urgency` ([15 §4](15-temporal-and-project-relationships.md#4-project-applicability)). Without projects it is `when_relevant`. Without a version, the old questions are `obsolete`, and `urgency` is `now`.
- A check closes when each of its claims has a correct answer that is observed, without help, not multiple choice, for this version, and to a question that was written after the verdict. So the key of an old question cannot close it.
- If the user grades this answer down later, the check is open again. Only the user can waive a check, in a terminal.
- After the check, `delayed_check_pending` stays true until a correct answer comes at least 24 hours after the teaching. If the learner was taught, the next check is due after 7 days ([13 §6](13-learning-and-assessment.md#6-scheduling)).
- One trial with a simulated learner on 2026-12-24: an agent asked a probe without a warning, taught only the difference after a wrong answer, and a new question closed the check. The level stayed. The agent used an exact key for an answer in a sentence, so one correct practice answer was stored as wrong; the skill now forbids this. The trial shows that the steps work, not that people learn from them.
- **Limit:** a source change reaches only skills that name the claim with `--requires`. The list cannot show a skill without this link.

**What uses the claim** (CUR-06, `brain change effect [CLAIM]`, `src/brain/currency/effect.py`, 2026-12-26)

| Place | In the list if | It leaves the list when |
|---|---|---|
| The claim in its page | The claim is `current` or `under_review` | A new claim replaces it, or the user sets it to `current` |
| A line in `wiki/` or `learning/` | It names the ID of the claim | It names the new claim |
| A study file | It links only the page, and no claim. This is shown as "maybe" | The claim is not active any more |
| A question from before the verdict | It names the claim. Or it names no claim, but its skill requires this one: then nobody knows what it asks | – |
| A skill | It names the claim | – |

- Without a name, the list has the claims that the user called affected and that still leave work. With a name, it also works before a verdict.
- It changes nothing. An agent corrects the places after the user agrees.
- `notes/` and `personal/` belong to the user. They are never searched, so the user must look there.
- **Limit:** a text that repeats the claim in its own words, without a link, is not found.

**Prerequisites do not cascade automatically.** The Examen project removed its dependency-based drift check because it flagged every dependent question (R2-04). Dependents are shown as information.

## 4. What S3 showed on a real release

Source: httpx documentation 0.27.2 to 0.28.1. There were 23 pages and 198 sections, with 15 hand-selected claims (5 affected, 10 not affected).

| Candidate rule | True | False | Missed | Precision | Recall |
|---|---|---|---|---|---|
| Any change in the document | 5 | 6 | 0 | 0.45 | 1.00 |
| Quote disappeared | 3 | 3 | 2 | 0.50 | 0.60 |
| Changelog names a term | 4 | 1 | 1 | 0.80 | 0.80 |
| Quote gone **or** changelog term | 5 | 3 | 0 | 0.62 | 1.00 |
| *Added after review:* section has a relevant tier | 3 | 4 | 2 | 0.43 | 0.60 |
| *Added after review:* changelog names any identifier in the quote, no fixed term list | 5 | 1 | 0 | 0.83 | 1.00 |
| *Added after review:* the full rule in §3 | 5 | 3 | 0 | 0.62 | 1.00 |
| *2026-12-24:* the program `brain`, all three rules | 5 | 4 | 0 | 0.56 | 1.00 |

The first changelog rule used a term list that was written for this release. The rule without a list was added later, with the labels already known. On this sample, the changelog alone did better than the full rule. Fifteen claims cannot decide this. Experiment E1 therefore scores each rule separately.

The program has one more false alarm than the S3 rule: a strong word changed in the section of a claim that stayed correct. Its section rule alone found no affected claim here. The rules were written with the labels known, so this is not an independent result.

Of 198 old sections, 178 were unchanged and 8 were cosmetic. Twelve needed interpretation. The new version also has 6 added sections, so the real number is higher.

Lessons:

1. **Page comparison is not enough.** The removal of the `proxies` and `app` arguments appears only in the changelog.
2. **A lost quote is not a changed fact.** Three claims lost their text but the behaviour stayed.
3. **Documentation can be wrong.** The 0.28.1 TLS page says the client does not read `SSL_CERT_FILE` automatically. Spike S9 ran 0.28.1 with that variable set to a missing file, and the client tried to load it.
4. **Rules find, but do not decide.** An interpretation step is necessary.

The sample is small, and the person who labelled the claims knew the release. Do not use these figures as expected accuracy.

**Second independent test, 2026-12-26.** The present program found 25 of 25 affected claims of Pydantic. Of the 20 alarms in "read later", none was correct; with Uvicorn, 2 of 29. The task had 843,000 characters for 26 pages, which is too long for a reader with a small context: [`PYDANTIC.md`](../experiments/claim-rules/PYDANTIC.md).

**Larger test, 2026-12-24.** On the independent library Uvicorn, the three rules found 17 of 24 affected claims, with 23 false alarms in 48. That is below the 85% limit of [20 §2](20-architecture-4-validation-experiment.md). All 7 missed claims have their quote in the changelog. Method, limits and data: [`experiments/claim-rules`](../experiments/claim-rules/README.md). A model that read the same documents and claims found 17 (small model) and 20 (large model) of the 24, with 2 and 3 false alarms ([result](../experiments/claim-rules/MODEL.md)). A claim without an alarm is therefore not proved to be correct, with either method.

## 5. Rules and models

| Step | Rule | Model | Person |
|---|---|---|---|
| Detect a new revision | ✔ | | |
| Section tier | ✔ | | |
| Candidates | ✔ | | |
| Class and verdict | | proposes | confirms `affected` |
| Effective version | from a changelog heading | proposes otherwise | confirms if unclear |
| Pages, items, competencies affected | ✔ from links | | |
| Project applicability | ✔ | | |
| Urgency | ✔ | | can change |
| Relearning content | | ✔ | |
| Reassessment closed | ✔ from attempts | grades criteria | can dispute or waive |

## 6. Relearning session (about 20 minutes)

1. **Probe** without warning about the change. Use an item where the old rule gives a wrong answer. Record it with `purpose = reassessment`. A wrong answer keeps the level and keeps the reassessment open.
2. **State the difference** in refutation form: old rule, why it is wrong now, new rule, versions, evidence. People who were told that a sequence had changed updated better in one lab study (R1-38).
3. **Contrast practice** with mixed old-version and new-version cases. The learner must first say which rule applies. Old and new knowledge can coexist (R1-37, R1-38).
4. **Practical task** for the new version, with tests.
5. **Independent check** for the affected competency. This is an immediate check, so it is weak evidence. It closes the reassessment, and the status shows "rechecked, delayed check pending".
6. **Delayed check** after about 7 days. Success removes the "pending" note. A failure opens a new `forgotten` reassessment.

**Working now** ([`skills/relearn`](../skills/relearn/SKILL.md), 2026-12-26). `brain learner recheck list` gives `next` for each claim, computed from the stored answers. So the agent does not decide the order, and it can continue after a stop.

| `next` | When | What the agent does |
|---|---|---|
| `probe` | Nobody asked about the change yet | Step 1 |
| `teach` | The last answer was not correct, and no lesson came after it | Steps 2 to 4 |
| `check` | A lesson came, or a correct answer did not count | Step 5 |
| `null` | The claim is answered | The next claim |

- Only answers with the purpose `reassessment`, to questions that name the claim and were written after the verdict, change `next`. So an error in the practice does not ask for a second lesson.
- An answer that the user marked as a slip needs no lesson.
- Two trials with an agent as tutor and a simulated learner on 2026-12-26 (invented data). With the old rule in mind: a wrong probe, a lesson, three cases, and a correct new question closed the check. With knowledge of the change: the probe closed it, without a lesson. The level stayed in both. The first trial showed gaps in the text of the skill, for example a date field that does not exist. They were corrected before the second trial. The trials show that the steps work, not that people learn from them.
- `brain` does not refuse a question that comes in another order. The skill has this rule, not the program.

If the learner passes the probe independently and gives the reason, steps 2 to 4 are skipped and the probe closes the reassessment. The person already knew the change.

## 7. Reference scenario: new defaults for timeout and retry

| Step in the brief | Mechanism | Rule or interpretation |
|---|---|---|
| 1 Detect the changes | New revision; sections "Timeouts" and "Retries" have tier `signal` | Rule |
| 2 Preserve old documentation | `r1` stays unchanged | Rule |
| 3 Identify claims | Two claims are candidates. Authentication and pagination claims keep their quotes. | Rule, then interpretation |
| 4 Versions | Changelog heading 3.0.0. The old claim becomes `>=2.0,<3.0`. The new claim is `>=3.0`. | Mostly rule |
| 5 Wiki pages | Pages that hold the claims | Rule |
| 6 Learning material | Files in `learning/` that link the claims | Rule |
| 7 Assessment evidence | Items and attempts through `item_claim` | Rule |
| 8 Projects | Project A at 2.4: old rule still applies. Project B at 3.1: affected now. | Rule |
| 9 Relearning | 20-minute plan for two claims | Interpretation |
| 10 Reassess | New independent item | Interpretation, objective test |
| 11 Preserve mastery | Level 4 stays. Status is `needs_recheck` until step 10 succeeds. | Rule |

**Failure modes**

| Failure | Effect | Control |
|---|---|---|
| The change is documented in a source that nobody monitors | Missed | Coverage report (CUR-10); register the changelog |
| The model says "unaffected" for a real change | Missed | Phase 2 measures it. A person sees all candidates at first. |
| Too many false alarms | The user ignores all alerts | One digest per week; only `urgency = now` interrupts; precision target in [18](18-evaluation-and-benchmarking.md) |
| A page is reorganized completely | Many lost quotes | If more than 40% of sections change, ask for one page-level review |
| The competency links the wrong claims | Wrong target | The tutor confirms links when it creates a competency |
| Documentation is wrong | False change | Rule 3 in [12 §6](12-knowledge-compilation-and-maintenance.md): test it |

**Cost.** Rules cost nothing. If a release has 10 candidates with 1,500 input and 200 output tokens each, interpretation costs about $0.10 on a frontier model or $0.0025 on a small model at the prices in [R3](research/R3-technical-verification.md).

## 8. What the user sees

```text
httpx 0.27.2 -> 0.28.1   checked 2026-12-23 (documentation, changelog)
Affected now        TLS trust configuration      level 4, 3 checks, last 2026-08-02
                    why: verify=<string> is deprecated    project: service (0.28.1)
Later upgrade       Client certificates          project: legacy (0.27.2)
Not affected        Timeouts, HTTP/2, redirects, connection limits
Not monitored       2 competencies have no monitored source
Plan: 20 minutes    [start]  [show evidence]  [not relevant]
```

**Coverage** (CUR-10, `brain schedule coverage`, 2026-12-26). It answers one question: where would a change come and nobody see it?

| Group | Watched if |
|---|---|
| Packages that a registered project names itself | A source about the package has a schedule, and its last check is not too old |
| Skills | Each claim that the skill requires is monitored. A skill without such a claim is never watched |
| Tracked claims | One of its sources has a schedule, and its last check is not too old |

- A lock file also has packages that only come with the others. They are a number, not a list: in the first real project, 8 of 20 packages were named by the project.
- A watched package without a changelog is marked, because many removals appear only there.
- `suggest` has stored sources whose schedule would close a gap. `brain` sets no schedule by itself and downloads nothing for this report.
- A project is not in the numbers if its lock file does not say which packages it names (`package-lock.json` version 1), or if it was read before this report existed. The report says so.
- "Watched" does not say that the right pages are watched. A change can be on another page of the same site.

**Weekly digest** (BL-58, `src/brain/currency/digest.py`, 2026-12-26). `brain digest` makes one short summary. It stores nothing, fetches nothing, and calls no model. First run `brain refresh --due`, then the digest.

| Part | Content |
|---|---|
| NOW | A change with a verdict that needs relearning and touches a project now or has no version. A claim to decide if a project already uses the version with the change |
| BEFORE YOU UPGRADE | The same, if a project gets the change with an upgrade |
| WHEN YOU HAVE TIME | The same, if no registered project uses it. Also each claim to decide for which no project gives an answer |
| Numbers with a command | Sources to check, claims to compare, findings, claims for a short look, questions that are due |
| CHANGED | The sources that changed in the period, and their effect on claims |
| CHECKED | How many sources with a schedule were really checked, how many are late, and how many claims are monitored |

- Open work is in each digest, also if it is older than the period. So a week without a digest loses no work.
- An alarm is not a verdict. It interrupts (NOW) only if a project already uses the version.
- "Nothing" never stands alone: if a claim is not monitored, the digest says that a missing change proves nothing.
- The number of verdicts in the period (affected, not affected, uncertain) is the data for the limit of 20% "not relevant" in the month of use.
- **Limit:** a source that changed before the period and has no open effect is not shown. `brain change list` has all changes.

The words "not affected" mean "no monitored source shows a change". The interface links to that explanation.
