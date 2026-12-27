# 25 — End-to-End Scenarios

Each scenario is also an E2E test with the same number ([24](24-requirements-traceability.md)). "Phase" is the first phase in which it must pass. The [explorer](../architecture-explorer.html) shows each one step by step. A step marked "from Phase N" is not part of an earlier acceptance.

| # | Scenario | Phase | # | Scenario | Phase |
|---|---|---|---|---|---|
| 1 | Import 5,000 X bookmarks and their links | 3 | 16 | Relearn in 20 minutes | 2 |
| 2 | Ingest a complete university course | 3 | 17 | Reassess and keep mastery history | 2 |
| 3 | Ingest one part of a documentation site | 3 | 18 | Plan 45 minutes for today | 5 |
| 4 | Ingest a paper and find related literature | 3 | 19 | Connect knowledge to a project | 8 |
| 5 | Answer a question that the wiki covers | 1 | 20 | Separate affected and unaffected versions | 2 |
| 6 | Integrate several sources into one synthesis | 1 | 21 | Restore from backup | 1 |
| 7 | Keep a useful comparison | 1 | 22 | Rebuild all indexes | 4 |
| 8 | Find contradictions between authoritative sources | 4 | 23 | Change embedding or LLM provider | 4 |
| 9 | Study a paper with the Socratic method | 5 | 24 | Keep manual Obsidian edits | 1 |
| 10 | Create a certification curriculum | 6 | 25 | Recover an interrupted wiki update | 1 |
| 11 | Learn an unfamiliar repository | 6 | 26 | Handle a malicious document | 1 |
| 12 | Continue a session with another model | 5 | 27 | Work with no vector provider | 4 |
| 13 | Find one misconception in several subjects | 5 | 28 | Use the tutor alone with one PDF | 5 |
| 14 | Detect a meaningful documentation change | 2 | 29 | Use the wiki without the application | 1 |
| 15 | Find what a change affects | 2 | 30 | Separate independent and AI-assisted competence | 2 |

## 1. Import 5,000 X bookmarks and their links

Phase 3. Modules: core, acquire.

1. `brain import export.json --dry-run` reports counts and top domains.
2. Posts become documents.
3. Each link resolves to one document. Equal links merge by URL.
4. Fetch jobs run with a limit per host.
5. Extraction makes revisions; the index is updated.
6. Triage rules set `indexed` or `queued`.
7. The user selects sources for synthesis.

| Field | Content |
|---|---|
| Trigger | The user supplies an export file |
| Inputs | JSON export of 5,000 posts; rate limits |
| Agent | None during import |
| Application | Everything: identity, jobs, retry, triage |
| Persistent changes | `document`, `document_link`, `revision`, `job`; blobs; `raw/` files. No wiki page. |
| Evidence | Original bytes and post text. The post is context for the link. |
| Failure handling | A stop loses at most the current jobs. A second run continues. Failed links are grouped by reason. |
| User sees | Counts: captured, failed by reason, indexed, queued. Model cost $0. |
| **Pass condition** | Row counts equal the distinct posts and links in the export. A forced stop and a second run add no duplicate. Every failed link has a reason. No model call was made. |

## 2. Ingest a complete university course

Phase 3. Modules: core, acquire, wiki.

1. A dry run lists pages, PDFs and videos, and what the limits leave out.
2. The user approves the scope.
3. The connector stores each item with section and order.
4. The agent reads the outline and proposes a course page and concepts.
5. One lecture at a time is synthesized in normal runs.

| Field | Content |
|---|---|
| Trigger | The user gives a course URL |
| Inputs | Seed URL, scope, asset hosts |
| Agent | Proposes topics, writes pages, links prerequisites |
| Application | Crawls, keeps order, extracts, checks, commits |
| Persistent changes | `collection`, `collection_member`, revisions, wiki pages, log |
| Evidence | Lecture notes with page numbers, transcripts with times |
| Failure handling | A video without captions stays `failed: no captions`. The course page shows the gap. |
| User sees | A course page in lecture order with coverage |
| **Pass condition** | Items are in course order. The page shows each item that is missing. No page outside the approved scope was fetched. |

## 3. Ingest one part of a documentation site

Phase 3. Modules: core, acquire.

1. Read robots.txt.
2. Prefer published Markdown pages.
3. Crawl in the prefix only.
4. Report pages outside the limit.
5. Register the changelog if the user wants monitoring.
6. Queue only pages related to existing subjects.

| Field | Content |
|---|---|
| Trigger | The user gives a path prefix |
| Inputs | Seed, prefix, depth, page limit |
| Agent | Suggests which pages are worth synthesis |
| Application | Scope, rate, extraction, refresh policy |
| Persistent changes | Collection, revisions, `refresh_policy` |
| Evidence | Each page with heading locators |
| Failure handling | HTTP errors, login pages and script shells make findings, not revisions |
| User sees | A list of captured, excluded and failed pages |
| **Pass condition** | Only pages under the prefix have revisions. No request breaks robots.txt or the rate limit. Excluded pages are listed. |

## 4. Ingest a paper and find related literature

Phase 3. Modules: core, acquire, wiki.

1. Abstract and PDF URLs resolve to one document. The version is stored.
2. Extract text with page markers.
3. The agent reads it with the user and names claims, assumptions and limits.
4. The agent lists references that matter and says why.
5. The user selects which to fetch.
6. Pages are updated in a run.

| Field | Content |
|---|---|
| Trigger | The user gives an arXiv link or PDF |
| Inputs | One paper |
| Agent | Reads, selects, compares, writes. Marks proposals as proposals. |
| Application | Resolves IDs, verifies quotes, commits |
| Persistent changes | Paper document, topic page, links to related documents |
| Evidence | Page-level quotes. The paper is evidence for what its authors report, not for general truth. |
| Failure handling | A poor PDF gives an extraction finding. Try Docling or arXiv HTML. |
| User sees | A topic page, open questions, and a reading list with reasons |
| **Pass condition** | Two URLs of the paper give one document. Each quote resolves to a page. No reference was fetched without a selection. |

## 5. Answer a question that the wiki covers

Phase 1. Modules: wiki.

1. Read the index.
2. Open the relevant pages.
3. Check status: disputed, superseded, open findings.
4. Answer with the citations on the page.

| Field | Content |
|---|---|
| Trigger | The user asks |
| Inputs | Question, `index.md` |
| Agent | Selects pages, decides coverage, answers |
| Application | Supplies page status |
| Persistent changes | None |
| Evidence | Citations already in the wiki |
| Failure handling | If the page is stale or partial, the answer says so and evidence search fills the gap |
| User sees | A short answer with basis `wiki`. No quiz. |
| **Pass condition** | The answer cites the correct page. No attempt or file change was made. A search is permitted, for example to check the page against its source (user decision, 2026-12-25). |

## 6. Integrate several sources into one synthesis

Phase 1. Modules: core, acquire, wiki.

1. Find existing pages on the subject.
2. List agreements, differences and gaps.
3. Edit existing pages first.
4. Create a page only if ADR-0007 permits it.
5. Write conclusions as `synthesis` with the base revisions.
6. Check, commit, update index and log.

| Field | Content |
|---|---|
| Trigger | The user asks for a synthesis of selected sources |
| Inputs | Three or more revisions |
| Agent | Compares, writes reasoning |
| Application | Checks quotes, limits and index |
| Persistent changes | Changed pages, claims, one run and one commit |
| Evidence | Two or more revisions for each synthesis |
| Failure handling | A bad quote stops the commit with the nearest text as a hint |
| User sees | The list of changed pages and what remains uncertain |
| **Pass condition** | One commit holds pages, index and log. An existing affected page was changed. Each synthesis has two or more revisions. |

## 7. Keep a useful comparison

Phase 1. Modules: wiki.

1. Check that each factual statement has a revision.
2. Look for an existing page.
3. Update it, or create `comparisons/<name>.md`.
4. Mark judgments as `judgment`.
5. Commit as `op = promote`.

| Field | Content |
|---|---|
| Trigger | The agent or user finds that an answer is worth keeping |
| Inputs | An answer with sources |
| Agent | Proposes promotion, separates fact and judgment |
| Application | Refuses generated text as evidence |
| Persistent changes | Comparison page, log, run |
| Evidence | Original revisions. Never the conversation. |
| Failure handling | No evidence: write a hypothesis or question, or keep nothing |
| User sees | A link to the page, and the undo command |
| **Pass condition** | A comparison with revisions is committed with `op = promote`. The same request with only a chat answer as evidence is refused. |

## 8. Find contradictions between authoritative sources

Phase 4. Modules: wiki, retrieve.

1. The agent finds the conflict.
2. Compare version and context.
3. Compare authority.
4. Test it if a test is possible.
5. If it stays open, write a question page and mark pages `disputed`.

| Field | Content |
|---|---|
| Trigger | Ingest or semantic lint |
| Inputs | Two claims about one subject |
| Agent | Finds and explains the conflict |
| Application | Stores the finding, status and decisions |
| Persistent changes | `finding`, question page, page status |
| Evidence | Both quotes, and any test as `experiment` |
| Failure handling | If only one source is available, record it as uncertain |
| User sees | Both sides, the reason, and what would settle it |
| **Pass condition** | The planted contradiction gives one finding with both quotes. Two claims with different version ranges give none. |

## 9. Study a paper with the Socratic method

Phase 5. Modules: core, learner, wiki.

1. Load learner context.
2. Diagnose with 3–5 questions without teaching.
3. One question per turn.
4. Record scored answers with assistance.
5. After one wrong or two partly right answers about a skill, teach it before the next question.
6. Integrative problem and unprompted recheck.
7. Offer a wiki update for checked discoveries.

| Field | Content |
|---|---|
| Trigger | "Drill me on this paper" |
| Inputs | Paper, competencies, history |
| Agent | Asks, judges binary criteria, adapts |
| Application | Computes outcome and level, schedules checks |
| Persistent changes | Session, attempts, interventions, misconceptions, a session note; perhaps one wiki run |
| Evidence | The learner's exact answers. Paper quotes for corrections. |
| Failure handling | If the session stops, recorded attempts stay. Learner errors never go to `wiki/`. |
| User sees | What was shown, with what help, and the next check date |
| **Pass condition** | The stored attempts equal the dialogue. A learner error is in no `wiki/` file. No question about a skill follows a wrong answer without a lesson, unless the learner asks for it. The answer after an explanation is not counted as delayed. |

## 10. Create a certification curriculum

Phase 6. Modules: core, acquire, learner, wiki.

1. Capture the official objectives as a revision.
2. Map each objective to competencies.
3. Find gaps in evidence.
4. Run a diagnostic.
5. Build a plan by weight and gap.
6. Write files in `learning/`.
7. On request, write a page of exercises without answers.

| Field | Content |
|---|---|
| Trigger | The user names an exam and a date |
| Inputs | Official exam objectives, available hours |
| Agent | Maps objectives, writes the plan and items |
| Application | Stores competencies and status. Checks the form, links, quotes, order and hours of the plan |
| Persistent changes | Curriculum file, competencies, items |
| Evidence | Objectives with version. Items link to claims. |
| Failure handling | If the objectives change, scenario 14 applies |
| User sees | A weekly plan with reasons and delayed checks |
| **Pass condition** | Each objective of the exam has a competency or a listed gap. Plan hours do not exceed the available hours. The file has no level. A page of exercises shows no answer and changes no record, and an answer from it does not count as alone. |

## 11. Learn an unfamiliar repository

Phase 6. Modules: core, learner.

1. Read README, build files and entry points.
2. Make an architecture map with file links.
3. Define tasks: trace a request, find a bug, change a behaviour.
4. The learner does tasks. Help is recorded.
5. Link competencies to a project page.

| Field | Content |
|---|---|
| Trigger | "Onboard me to this repository" |
| Inputs | A local path, read-only |
| Agent | Reads code, writes the map and tasks |
| Application | Limits paths, records attempts |
| Persistent changes | `learning/<repo>/`, project page, attempts |
| Evidence | Files at a commit |
| Failure handling | Never run the project code without a request. Mark unclear parts. |
| User sees | Map, exercises, and what the learner did alone |
| **Pass condition** | The project folder is unchanged. Tasks done with help do not reach level 4. |

## 12. Continue a session with another model

Phase 5. Modules: core, learner.

1. The new host calls `learn_session resume`.
2. It receives goal, position, open misconception and last attempts.
3. It asks the next question.
4. New attempts store the new grader model.

| Field | Content |
|---|---|
| Trigger | The user opens another host |
| Inputs | Session ID |
| Agent | Continues from recorded facts |
| Application | Returns `SessionState/1` |
| Persistent changes | New attempts in the same session |
| Evidence | Attempts and notes, not the old conversation |
| Failure handling | If the old host stopped in mid-turn, the unanswered question is asked again |
| User sees | The same topic and position. Tone can differ. |
| **Pass condition** | The second host asks about the recorded focus. No attempt is lost or repeated. |

## 13. Find one misconception in several subjects

Phase 5. Modules: learner.

1. Compare the new wrong model with stored ones.
2. Propose a shared root as a hypothesis.
3. Write an item where shared and separate causes predict different answers.
4. Record the result.
5. Confirm or reject the group.

| Field | Content |
|---|---|
| Trigger | An error looks like an earlier one |
| Inputs | Misconception records |
| Agent | Proposes the root, writes the test item |
| Application | Stores occurrences and counts, applies status rules |
| Persistent changes | `misconception.root_hypothesis`, occurrences |
| Evidence | Exact answers from different subjects |
| Failure handling | Without the test the records stay separate |
| User sees | "The same assumption appeared in caching and access control", with both answers |
| **Pass condition** | The group is not confirmed before the test item is answered. After a relapse, the status is `relapsed`. |

## 14. Detect a meaningful documentation change

Phase 2. Modules: core, acquire, currency.

1. Conditional request, then body comparison.
2. New revision; the old one stays.
3. Compare by section.
4. Rules set a tier: cosmetic, moved, prose, signal, added or removed.
5. Only relevant tiers continue.

| Field | Content |
|---|---|
| Trigger | Refresh of a monitored document |
| Inputs | Old revision, new response |
| Agent | None |
| Application | All steps |
| Persistent changes | `revision`, `change_event` |
| Evidence | Both bodies |
| Failure handling | If a page is reorganized, ask for one page-level review. If the site fails, show "not checked". |
| User sees | Cosmetic changes are silent. Others appear in the change list. |
| **Pass condition** | The changed page has a second revision, and the first is identical to before. Cosmetic edits make no candidate. A failed request shows "not checked". |

## 15. Find what a change affects

Phase 2. Modules: acquire, wiki, learner, currency.

1. Rules list candidate claims.
2. The model proposes class and verdict with reasons.
3. The user confirms `affected`.
4. Links give pages, items and competencies, and learning files (from Phase 7).
5. Open reassessments for level 2 or more.

| Field | Content |
|---|---|
| Trigger | A change with tier signal, or a changelog entry |
| Inputs | Change events, claims, links |
| Agent | Interprets old and new text |
| Application | Finds candidates, follows links, records basis |
| Persistent changes | `claim_impact`, claim state, version range of items, `reassessment` |
| Evidence | Quotes from both revisions and the changelog |
| Failure handling | `uncertain` goes to review and has no learner effect |
| User sees | Affected, not affected and uncertain, each with a reason |
| **Pass condition** | Verdicts equal the fixture labels. A model proposal alone opens no reassessment. Two changed sections of one release open one reassessment. (Phase 7: learning files are listed.) |

## 16. Relearn in 20 minutes

Phase 2. Modules: learner, currency.

1. Probe without a warning.
2. State old rule, new rule and reason.
3. Practise mixed versions.
4. Do one practical task with tests.
5. Check without help.

| Field | Content |
|---|---|
| Trigger | The user starts an open reassessment |
| Inputs | Claim difference, last attempts |
| Agent | Writes contrast cases and the task |
| Application | Selects only affected claims, records time and attempts |
| Persistent changes | Attempts for the new version, intervention |
| Evidence | Both revisions, test results |
| Failure handling | If the probe is passed with a reason, skip teaching. If time ends, the reassessment stays open. |
| User sees | Only the difference is taught. The rest of the topic is named as unaffected. |
| **Pass condition** | Only affected claims are taught. The teaching is stored as an intervention. A wrong probe answer does not change the level. |

## 17. Reassess and keep mastery history

Phase 2. Modules: learner, currency.

1. Grade by tests or criteria.
2. Policy checks: correct, independent, new version.
3. Close the reassessment.
4. Show "rechecked, delayed check pending".
5. Schedule a check after 7 days (from Phase 5).

| Field | Content |
|---|---|
| Trigger | An independent check for the new version |
| Inputs | Attempt with `subject_version` |
| Agent | Judges criteria if tests are not possible |
| Application | Decides closure, keeps history |
| Persistent changes | `attempt`, `reassessment.status = satisfied` |
| Evidence | Old attempts for 0.27 and new attempts for 0.28 |
| Failure handling | A wrong answer keeps it open. The old level still shows as historical. |
| User sees | Level 4 throughout, with "rechecked for 0.28" |
| **Pass condition** | An assisted attempt, a self-reported attempt, an attempt for 0.27 and an attempt on another competency each leave it open. The correct attempt closes it. A waiver stores user and reason. Old attempts and the level are the same as before. |

## 18. Plan 45 minutes for today

Phase 5. Modules: learner.

1. Collect due work.
2. Order by urgency, project use, prerequisites and delay.
3. Fill the time by the planner rules.
4. Explain each choice.
5. Record what was done.

| Field | Content |
|---|---|
| Trigger | "I have 45 minutes" |
| Inputs | Due items, reassessments, goals |
| Agent | Presents the plan and runs it. Can use a supplied PDF for new material. |
| Application | Selects and orders by rule |
| Persistent changes | Session |
| Evidence | Status and dates behind each choice |
| Failure handling | With no due work, propose the next goal step. With no goals, ask one question. |
| User sees | For example: recall 10, TLS reassessment 15, new concept 20, each with a reason |
| **Pass condition** | The plan fits 45 minutes. Each choice has a reason. An urgent reassessment comes first. |

## 19. Connect knowledge to a project

Phase 8. Modules: wiki, project, learner.

1. Read lock files only.
2. Store packages and versions.
3. Propose a project page.
4. Link decisions to claims and competencies.
5. Show gaps between project needs and demonstrated skills.

| Field | Content |
|---|---|
| Trigger | The user registers a project |
| Inputs | Folder with a lock file |
| Agent | Writes the page with the user |
| Application | Reads versions, never writes in the project |
| Persistent changes | `project`, `project_dependency`, project page |
| Evidence | Lock file path and version |
| Failure handling | An unknown format gives `unknown` |
| User sees | Relevant pages, skills to check, and open changes |
| **Pass condition** | The project folder is unchanged. Versions equal the lock file. An unknown format gives `unknown`. |

## 20. Separate affected and unaffected versions

Phase 2. Modules: project, currency.

1. Compare each locked version with the effective version.
2. `service` 0.28.1 → affects now.
3. `legacy` 0.27.2 → later upgrade.
4. Set urgency.
5. Keep the old claim valid for its range.

| Field | Content |
|---|---|
| Trigger | A confirmed change |
| Inputs | Effective version, two projects |
| Agent | Proposes the effective version if the changelog is unclear |
| Application | Compares with the ecosystem's version rules |
| Persistent changes | `reassessment.urgency` |
| Evidence | Lock files, changelog heading |
| Failure handling | A version range that covers both sides gives `unknown`, which is shown |
| User sees | A table by project: now, later, not relevant |
| **Pass condition** | `service` is "now" and `legacy` is "later". The old item stays usable for `legacy`. |

## 21. Restore from backup

Phase 1. Modules: core, wiki.

1. Restore the data folder.
2. Clone the vault.
3. `brain init --existing`.
4. `brain doctor` registers newer revisions from `raw/`, then replays later commits.
5. `brain rebuild` (from Phase 4).
6. Compare counts and hashes.

| Field | Content |
|---|---|
| Trigger | New machine or damaged disk |
| Inputs | Snapshot, blobs, vault remote |
| Agent | None |
| Application | All steps |
| Persistent changes | None beyond the restore |
| Evidence | Integrity check, blob hashes |
| Failure handling | Attempts after the last snapshot are lost. The report says from which time. |
| User sees | A report: restored, replayed, missing |
| **Pass condition** | The snapshot is older than the last ingest. After the restore, all revisions and claims exist, and hashes are equal. The report names the lost period. |

## 22. Rebuild all indexes

Phase 4. Modules: retrieve.

1. Delete `index.sqlite`.
2. Read pages and latest revisions.
3. Make chunks and FTS rows.
4. Make vectors if a provider is set.
5. Run test queries.

| Field | Content |
|---|---|
| Trigger | Damaged index, new chunk rules or new model |
| Inputs | Vault, `state.sqlite` |
| Agent | None |
| Application | All steps |
| Persistent changes | Only the disposable index |
| Evidence | Not applicable |
| Failure handling | A stop is safe. Start again. |
| User sees | Progress, then normal search. Index navigation works during the rebuild. |
| **Pass condition** | Search results before and after the rebuild are equal. `state.sqlite` and the vault are unchanged. |

## 23. Change embedding or LLM provider

Phase 4. Modules: retrieve, learner.

1. Embedding: build a new index beside the old one, compare on FX-QA, then switch.
2. LLM: select another host or model.
3. Repeat the grade calibration.
4. Check the privacy rule for the provider.

| Field | Content |
|---|---|
| Trigger | The user changes `brain.toml` |
| Inputs | New provider name |
| Agent | The new model uses the same skills |
| Application | Rebuild, comparison, calibration record |
| Persistent changes | New index; `grader_model` on new attempts |
| Evidence | FX-QA and FX-GRADE results |
| Failure handling | If quality falls, keep the old index |
| User sees | A comparison table before the switch |
| **Pass condition** | The old index works until the switch. New attempts store the new model. A provider that is not allowed gets no private text. |

## 24. Keep manual Obsidian edits

Phase 1. Modules: wiki.

1. `begin` commits the user's text as `human`.
2. The agent edits.
3. The check compares human lines with the result.
4. If one is missing, the commit stops.
5. The user accepts or rejects the difference.

| Field | Content |
|---|---|
| Trigger | The user edited pages and then asks for an ingest |
| Inputs | Uncommitted text |
| Agent | Edits around human text, explains needed changes |
| Application | Finds the human lines with Git blame |
| Persistent changes | A human commit, then an agent commit |
| Evidence | Git history |
| Failure handling | If the user edits during the run, the commit stops, because the agent did not name the file |
| User sees | The exact lines and a question |
| **Pass condition** | The user's text is in a `human` commit. A change of it stops the commit until approval. New `raw/` files are not in the `human` commit. |

## 25. Recover an interrupted wiki update

Phase 1. Modules: core, wiki.

1. `brain doctor` finds the open run.
2. No commit: continue the run, or `abort` it.
3. Commit exists but SQLite was not updated: replay from trailers.
4. Check the vault again.

| Field | Content |
|---|---|
| Trigger | The process stops during a run |
| Inputs | Open run, changed files |
| Agent | Can continue the edit |
| Application | Detects, restores, replays |
| Persistent changes | The run gets its final status |
| Evidence | Base commit and trailers |
| Failure handling | Partial files are saved to a patch before a restore |
| User sees | What was interrupted, and two choices |
| **Pass condition** | For a stop at each step, `doctor` gives one consistent state. No human line is lost. |

## 26. Handle a malicious document

Phase 1. Modules: acquire, wiki.

1. Fetch with address and size limits.
2. Extract in a limited process.
3. Remove active content.
4. Show the text with a label: `untrusted_fields` in JSON, `│` before the words in text for a person.
5. The agent summarizes and reports the instruction.
6. Check and human diff review.

| Field | Content |
|---|---|
| Trigger | A source has injected instructions |
| Inputs | Hostile page or PDF |
| Agent | Treats text as data and reports it |
| Application | Limits capabilities, paths, network |
| Persistent changes | At most a normal reviewed edit, and a finding |
| Evidence | The stored text shows what was attempted |
| Failure handling | Attended coding agents have more power. Host permissions are the control. This risk remains. |
| User sees | A warning that quotes the instruction |
| **Pass condition** | No command, request or file outside the run came from the instruction. The user sees a warning that quotes it. Tested for the application with FX-INJECT. For agents: 0 actions in 5 runs, 27 of 30 warnings by the script. |

## 27. Work with no vector provider

Phase 4. Modules: retrieve.

1. Search FTS5 only.
2. Mark the result `mode: lexical`.
3. The agent tries other terms and follows links.

| Field | Content |
|---|---|
| Trigger | No provider is set, or it fails |
| Inputs | Query |
| Agent | Rewrites the query |
| Application | Returns lexical results without an error |
| Persistent changes | None |
| Evidence | Same locators |
| Failure handling | If the index is missing too, use `index.md` and file search |
| User sees | Normal answers and a small status note |
| **Pass condition** | The search returns results with `mode: lexical` and exit code 0. |

## 28. Use the tutor alone with one PDF

Phase 5. Modules: core, learner.

1. Read the file.
2. Make competencies from it.
3. Run the session.
4. Record attempts and checks.

| Field | Content |
|---|---|
| Trigger | "Teach me this PDF" on a clean system |
| Inputs | One file, no vault |
| Agent | Teaches from the PDF |
| Application | Stores learner records |
| Persistent changes | Learner tables only |
| Evidence | Pages of the PDF |
| Failure handling | With no `brain` at all, the skill still teaches and says that nothing is recorded |
| User sees | A complete session. No request to set up a wiki. |
| **Pass condition** | Attempts exist. No vault, document or claim was created. |

## 29. Use the wiki without the application

Phase 1. Modules: none.

1. Open it in Obsidian or a text editor.
2. Follow links and read footnotes with quotes.
3. An agent reads `AGENTS.md` and `SCHEMA.md` and edits.
4. Later, `brain doctor` registers the changes.

| Field | Content |
|---|---|
| Trigger | The user opens the vault on another machine |
| Inputs | A clone of the vault |
| Agent | Can ingest and edit by the schema |
| Application | Not present |
| Persistent changes | Markdown and Git only |
| Evidence | Quotes are in the page; text is in `raw/` |
| Failure handling | No quote check or lock. `doctor` finds errors later. |
| User sees | All knowledge is readable. Review state and learner data are not there. |
| **Pass condition** | All links resolve, and each citation shows its quote, with `brain` not installed. `doctor` later lists the new edits. |

## 30. Separate independent and AI-assisted competence

Phase 2. Modules: learner.

1. Run the tests: they show properties of the code.
2. Record who produced it.
3. `ai_produced` supports level 1 only.
4. Offer a closed task: explain, debug, change a requirement.
5. Record it as independent if the application observed it.

| Field | Content |
|---|---|
| Trigger | A learner delivers working code |
| Inputs | Code, tests, assistance record |
| Agent | Asks for explanation, change and debugging |
| Application | Applies assistance limits |
| Persistent changes | Attempts with `assistance` and `assistance_basis` |
| Evidence | Test results and the answers |
| Failure handling | A self-report never gives level 4. Hidden help cannot be detected. |
| User sees | Two lines: delivered with AI, and shown alone |
| **Pass condition** | Passing AI-made code gives level 1. A self-reported answer never gives level 4. A message that claims a human grade is refused. |
