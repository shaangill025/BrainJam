# 07 — System Design Specification v0.5

| | |
|---|---|
| Version | 0.5, design baseline, 2026-12-23 |
| Replaces | `local_first_knowledge_engine_llm_wiki_spec_v0_4.md` |
| Status | Phase 1 has started. [22](22-prioritized-engineering-backlog.md) shows which tasks are complete. Results named "S1–S10" come from isolated spikes in `experiments/spikes/`. |
| Normative annexes | [08 modules](08-module-boundaries-and-contracts.md), [09 data](09-data-model-and-ownership.md), [10 vault](10-wiki-schema-and-vault-structure.md), [11 ingest and retrieval](11-ingestion-and-retrieval.md), [12 wiki maintenance](12-knowledge-compilation-and-maintenance.md), [13 learning](13-learning-and-assessment.md), [14 currency](14-continuous-competency-intelligence.md), [15 time and projects](15-temporal-and-project-relationships.md), [16 skills and MCP](16-agent-skills-and-mcp-contracts.md), [17 security](17-security-privacy-and-recovery.md), DDL in [`schemas/`](schemas/) |

Words: **must** is a requirement. **Should** is a strong default. **May** is optional. Requirements have stable IDs. This document is the only place that defines them. An annex gives detail and never a second version of a requirement.

## 1. Purpose

The system maintains two connected bodies of information for one person:

1. What the collected external evidence establishes.
2. What the person has shown that they understand, remember and can do without help.

It finds the gap between them and helps to close it when knowledge, projects or goals change.

### 1.1 Goals

- G-1 Give a useful Markdown wiki that grows with each source, question and study session.
- G-2 Keep original evidence and its history.
- G-3 Teach and assess with recorded, attributable evidence.
- G-4 Find which demonstrated competencies a source change affects, and which it does not.
- G-5 Keep all knowledge and learner history portable and local.

### 1.2 Non-goals

- NG-1 A chat application. Host agents (Claude Code, Codex and others) provide the conversation.
- NG-2 Unattended scraping of X or any site that forbids it.
- NG-3 A validated psychometric score.
- NG-4 Multi-user operation, sync between machines, hosted service.
- NG-5 Two-way Notion sync.
- NG-6 A general knowledge graph of every entity.

## 2. Glossary

| Term | Definition | ID form |
|---|---|---|
| Source | The place a document comes from, for example a site or a feed | connector name |
| Document | One logical resource with a stable identity | `x_…`, `res_…`, `file_…` |
| Revision | One immutable normalized body of a document | `<doc_id>.r<N>` |
| Evidence | An exact quote in one revision | `(rev_id, quote)` |
| Page | One Markdown file in `wiki/` | `pg-<8>` in frontmatter |
| Topic, concept | Page types. A topic groups pages. A concept explains one idea. | – |
| Claim | A tracked statement in a page. Most sentences are not claims. | `clm-<8>` |
| Competency | Something the learner can do, written as a testable statement. It is also the learning objective. | `cmp-<8>` |
| Item | One question or task with a rubric | `itm-<8>` |
| Attempt | One recorded answer. Never changed. | `att-<ulid>` |
| Misconception | A recorded wrong mental model with its occurrences | `mis-<8>` |
| Change event | One detected difference between two revisions, at section level | `chg-<ulid>` |
| Impact | The verdict that a change does or does not affect a claim | `(change, claim)` |
| Reassessment | An open request to check a competency again | `rea-<ulid>` |
| Project dependency | A package and version found in a registered project | `(project, subject)` |
| Run | One operation that may change state, with actor, model and cost | `run-<ulid>` |
| Demonstrated level | 0–5, derived by code from attempts | – |
| Currency | `never_assessed`, `not_monitored`, `no_known_change`, `needs_recheck` | – |

`<8>` is 8 random lower-case base32 characters.

## 3. Invariants

| ID | Invariant | Enforced by |
|---|---|---|
| INV-01 | The wiki is the central knowledge store. Synthesis exists only in Markdown. | Data model: no synthesis columns in SQLite |
| INV-02 | Revisions never change. A new body is a new revision. | SQL trigger, commit gate |
| INV-03 | `state.sqlite` is authoritative for operations, evidence identity and learner records | Ownership table in 09 |
| INV-04 | `index.sqlite` can be deleted at any time | `brain rebuild` |
| INV-05 | The vault is readable and useful without the application | Plain Markdown, no required plugin |
| INV-06 | Attempts, grade revisions, level events and impact verdicts are append-only | SQL triggers on every column, with `recursive_triggers` on |
| INV-07 | Only code sets a demonstrated level, a grader type or an "observed" label | `learner` interface; the contract refuses these fields |
| INV-08 | A source change never lowers a demonstrated level. A wrong answer to a changed rule does not lower it either. | No write path from `currency` to `mastery_event`; policy `p1` |
| INV-09 | Learner errors never enter `wiki/` as facts | Directory ownership, commit gate |
| INV-10 | Generated text is never evidence for a `sourced` claim | Commit gate: evidence must be a `revision` |
| INV-11 | Every vault change by the application belongs to a run, and is never committed as human text | Commit trailers; `ingest` commits its own `raw/` files |
| INV-12 | No feature needs a cloud service, a GPU or a database server | Conformance test |
| INV-13 | Models are replaceable. No stored record depends on one provider's format. | Contracts in 08 and 16 |
| INV-14 | Text from sources is data, never instructions | Capability profiles in 17 |
| INV-15 | Each kind of information has one writable owner | 09 |

## 4. System context

```mermaid
flowchart TB
  U((User)) --- OBS[Obsidian]
  U --- H[Host agent: Claude Code, Codex, other]
  H -->|skills| CLI[brain CLI]
  H -->|MCP stdio| MCP[brain mcp: read / author / learn]
  subgraph APP[brain: one Python process per command]
    CLI --> CORE[core]
    MCP --> CORE
    CORE --- ACQ[acquire]
    CORE --- WIK[wiki]
    CORE --- RET[retrieve]
    CORE --- LRN[learner]
    CORE --- CUR[currency]
    CORE --- PRJ[project]
  end
  WEB[(Web, PDFs, exports)] --> ACQ
  OBS <--> V[(Vault: Markdown + Git)]
  WIK <--> V
  ACQ --> V
  ACQ --> B[(blobs/)]
  CORE <--> S[(state.sqlite)]
  RET <--> I[(index.sqlite, disposable)]
  PRJ -->|read lock files| R[(Registered projects)]
```

There is no background service. `brain work` drains queued jobs and exits. A user may start it from `launchd` or `cron`.

**Division of work.** The model interprets, writes, asks and judges binary criteria. The application identifies, stores, checks, schedules, derives levels and commits. Details: [16](16-agent-skills-and-mcp-contracts.md).

## 5. Functional requirements

Priority: **M** must for the phase shown, **S** should, **O** optional. Phases: [21](21-implementation-roadmap.md).

### 5.1 Acquisition (ACQ)

| ID | Requirement | P | Phase |
|---|---|---|---|
| ACQ-01 | Accept one URL, one local file or one folder without any other module configured | M | 1 |
| ACQ-02 | Store original bytes by SHA-256 in `blobs/` before extraction | M | 1 |
| ACQ-03 | Give each document one stable ID from its canonical URL, platform ID or file hash. Resolve former IDs and URLs through aliases. | M | 1 |
| ACQ-04 | Produce normalized Markdown that keeps headings, code whitespace, tables and page or time markers | M | 1 |
| ACQ-05 | Create a new revision only when the normalized body, the extractor or the declared subject version differs from the latest revision | M | 1 |
| ACQ-06 | Never store an HTTP error, a login page or a script shell as an extracted revision | M | 1 |
| ACQ-07 | Crawl a site section or course within a scope. Show a dry run first. Report pages left out by limits. | M | 3 |
| ACQ-08 | Obey robots.txt for every request, including assets, and limit the request rate per host | M | 1 |
| ACQ-09 | Import X bookmark exports and create a document for each linked resource, with the bookmark text as link context | M | 3 |
| ACQ-10 | Import PDF files with page markers (Phase 1), and YouTube transcripts with timestamps, arXiv papers and GitHub files (Phase 3) | M | 1, 3 |
| ACQ-11 | Repeat any import without duplicates. Resume after interruption. | M | 1 |
| ACQ-12 | Refresh monitored documents with conditional requests when possible, and compare normalized bodies | M | 2 |
| ACQ-13 | Use no LLM in acquisition | M | 1 |

### 5.2 Wiki (WIK)

| ID | Requirement | P | Phase |
|---|---|---|---|
| WIK-01 | Create a vault that works in Obsidian and in a plain text editor | M | 1 |
| WIK-02 | Run agent edits inside a transaction: `begin`, `check`, `commit` or `abort` | M | 1 |
| WIK-03 | Save uncommitted human edits as a separate human commit before an agent edit starts | M | 1 |
| WIK-04 | Stop a commit that removes or changes human-written lines until the user approves | M | 1 |
| WIK-05 | Check frontmatter, IDs, links, citation form, exact quotes and layer rules before a commit | M | 1 |
| WIK-06 | Update `index.md` and append to `log.md` in the same commit as the pages | M | 1 |
| WIK-07 | Update existing affected pages when a source is synthesized. A creation threshold must not block this. | M | 1 |
| WIK-08 | Give each page and claim an ID that survives a rename | M | 1 |
| WIK-09 | Show evidence that is captured but not synthesized | M | 1 |
| WIK-10 | Classify tracked claims and require the evidence that the class needs | M | 1 |
| WIK-11 | Undo any application commit with one command | M | 1 |
| WIK-12 | Split the index by domain when it passes the size limit | S | 4 |

### 5.3 Query and research (QRY)

| ID | Requirement | P | Phase |
|---|---|---|---|
| QRY-01 | Read the index and wiki pages before evidence search, unless the question needs evidence directly | M | 1 |
| QRY-02 | Search wiki and evidence lexically with filters, without vectors | M | 4 |
| QRY-03 | Add vectors as an optional provider and combine ranks with RRF | O | 4 |
| QRY-04 | Verify an exact quote against a revision and return its locator | M | 1 |
| QRY-05 | State in the answer when coverage is missing, stale or contradictory. Abstain when evidence is insufficient. | M | 1 |
| QRY-06 | Promote a useful result to an update, a new page, a hypothesis or the review queue, with provenance | M | 1 |
| QRY-07 | Limit results per document and include linked context | S | 4 |
| QRY-08 | Search the latest revision by default and any revision on request | M | 4 |

### 5.4 Lint (LNT)

| ID | Requirement | P | Phase |
|---|---|---|---|
| LNT-01 | Run deterministic checks without a model: links, orphans, IDs, quotes, index drift, unsynthesized high-value sources | M | 1 |
| LNT-02 | Run semantic checks as a separate skill: contradiction, unsupported conclusion, duplicate concept, missing prerequisite | M | 4 |
| LNT-03 | Store each finding with severity, basis and decision. A dismissed finding does not return unless its text changes. | M | 4 |
| LNT-04 | Correct only link and index errors automatically | M | 1 |

### 5.5 Learning and assessment (LRN)

| ID | Requirement | P | Phase |
|---|---|---|---|
| LRN-01 | Teach from one supplied file with no wiki and no corpus | M | 5 |
| LRN-02 | Answer a plain question without starting a tutoring session | M | 1 |
| LRN-03 | Record each scored answer with item, response, criteria, outcome, assistance, grader and time | M | 2 |
| LRN-04 | Derive levels in code with a named policy version and stored reasons | M | 2 |
| LRN-05 | Never raise a level above 1 from multiple-choice answers alone, or above 3 from assisted answers | M | 2 |
| LRN-06 | Record misconceptions with occurrences, status and relapse | M | 5 |
| LRN-07 | Resume a session with a different model or host | M | 5 |
| LRN-08 | Schedule recall items with FSRS and competencies with delayed checks | M | 5 |
| LRN-09 | Build a session plan for a stated number of minutes and explain each choice | M | 5 |
| LRN-10 | Let the user dispute a grade or void an item. Keep the original record. | M | 5 |
| LRN-11 | Report learner dimensions separately. Show counts and uncertainty. Show "not assessed" instead of 0. | M | 2 |
| LRN-12 | Generate study guides, quizzes and codebase onboarding material in `learning/` | S | 6 |
| LRN-13 | Export all learner records as JSON Lines and Markdown, and import them | M | 5 |
| LRN-14 | Send an evidence-checked discovery from a session to the wiki through the normal transaction | S | 5 |

### 5.6 Currency (CUR)

| ID | Requirement | P | Phase |
|---|---|---|---|
| CUR-01 | Compare revisions by section and assign a deterministic tier | M | 2 |
| CUR-02 | List candidate claims from vanished quotes, changed sections and changelog terms | M | 2 |
| CUR-03 | Record an interpreted class and verdict with its basis. `uncertain` is a valid verdict. | M | 2 |
| CUR-04 | Create a reassessment only for competencies that require an affected claim and have a level of 2 or more | M | 2 |
| CUR-05 | Keep attempts, levels and old evidence unchanged | M | 2 |
| CUR-06 | List affected pages, learning files and items | M | 7 |
| CUR-07 | Propose a targeted relearning session for the affected claims only | M | 2 |
| CUR-08 | Close a reassessment only with an observed, independent, correct attempt for the same competency and the new version, or a user waiver with a reason | M | 2 |
| CUR-09 | Separate the six states: claim changed, claim not applicable, forgotten, misunderstood, never assessed, item obsolete | M | 7 |
| CUR-10 | Report monitored coverage and the date of the last check | M | 7 |

### 5.7 Projects (PRJ)

| ID | Requirement | P | Phase |
|---|---|---|---|
| PRJ-01 | Read dependency versions from lock files in registered folders, without changes and without running code | O | 8 |
| PRJ-02 | Classify a change per project: affects now, affects a later upgrade, not relevant | M | 2 (fixture), 8 |
| PRJ-03 | Link architecture decisions and competencies to a project page | O | 8 |

### 5.8 Effectiveness (EFF)

| ID | Requirement | P | Phase |
|---|---|---|---|
| EFF-01 | Record each intervention with method, reason and time. Treat a teaching session with no such record as just taught. | M | 2 |
| EFF-02 | Support randomized matched-topic comparisons with a fixed primary outcome | S | 9 |
| EFF-03 | Never report session count, time or immediate quiz score as learning | M | 5 |

### 5.9 Operations (OPS)

| ID | Requirement | P | Phase |
|---|---|---|---|
| OPS-01 | Rebuild `index.sqlite` from the vault and `state.sqlite` | M | 4 |
| OPS-02 | Back up `state.sqlite` with the SQLite backup API, plus blobs and vault. Test the restore. | M | 1 |
| OPS-03 | Detect and repair differences between Git and SQLite with `brain doctor` | M | 1 |
| OPS-04 | Permit one vault writer at a time | M | 1 |
| OPS-05 | Apply a source, time and cost limit to unattended runs. Stop at the limit. | M | 4 |
| OPS-06 | Run each operating mode A–H with unused modules disabled | M | by mode |
| OPS-07 | Migrate the schema forward with a backup first | M | 1 |

### 5.10 Security (SEC)

| ID | Requirement | P | Phase |
|---|---|---|---|
| SEC-01 | Offer no shell, network or free file access through MCP | M | 4 |
| SEC-02 | Return learner records only from the `learn` profile | M | 5 |
| SEC-03 | Block private, loopback and link-local addresses, including after redirects | M | 1 |
| SEC-04 | Limit download size, decompressed size, page count and extraction time | M | 1 |
| SEC-05 | Keep every file write inside configured roots. Reject symbolic links that leave them. | M | 1 |
| SEC-06 | Label documents `public`, `licensed` or `private`. Keep `private` and `licensed` bodies outside the vault by default. Return `private` text only through a server that the user bound to an allowed provider. | M | 1 (storage), 4 (server) |
| SEC-07 | Store no secret in the vault or the database. Scan staged pages for secrets. | M | 1 |
| SEC-08 | Publish only allow-listed pages | M | with publishing |

## 6. Non-functional requirements

| ID | Requirement | Basis |
|---|---|---|
| NFR-01 | Lexical search p95 under 50 ms at 50k chunks on the reference machine (Apple M1, 8 GB) | Target. S2 measured 7.4 ms for the FTS query alone. |
| NFR-02 | Hybrid search p95 under 150 ms at 50k chunks, without query embedding time | Target. S2 measured 43 ms for the vector scan. |
| NFR-03 | `brain wiki check` under 2 s for a commit of 15 pages | Target |
| NFR-04 | Full index rebuild without vectors under 5 minutes at 10,000 documents | Target. Not measured. |
| NFR-05 | Restore to a working state within 30 minutes from backup | Target. Tested by drill. |
| NFR-06 | Installation with one tool (`uv`) and no service | Constraint |
| NFR-07 | Python 3.12 or later that can load SQLite extensions. `brain doctor` checks this. | macOS system Python cannot ([R3](research/R3-technical-verification.md) C9) |
| NFR-08 | All commands accept `--json` and return stable error codes | Contract in 08 |

## 7. State machines

```mermaid
stateDiagram-v2
  direction LR
  state "Run (vault transaction)" as R {
    [*] --> open: begin
    open --> open: check fails
    open --> proposed: submit
    proposed --> committed: merge
    proposed --> rolled_back: reject
    open --> committed: commit
    open --> rolled_back: abort
    open --> failed: crash
    failed --> rolled_back: restore
    failed --> open
  }
```

A failed run returns to `open` when the user resumes it.

```mermaid
stateDiagram-v2
  direction LR
  state "Tracked claim" as C {
    [*] --> current
    current --> under_review: person confirms affected
    under_review --> current: verdict corrected
    under_review --> superseded: successor written
    under_review --> retired: withdrawn
    superseded --> [*]
  }
```

```mermaid
stateDiagram-v2
  direction LR
  state "Reassessment" as A {
    [*] --> open_: affected required claim and level >= 2
    open_ --> satisfied: observed independent correct attempt, new version
    open_ --> open_: failed attempt, then relearn
    open_ --> waived: user decision
  }
```

| Entity | States | Owner |
|---|---|---|
| Job | pending → running → done, or pending with a later `not_before`, or dead | core |
| Document triage | indexed → queued → synthesized, or skipped | acquire, wiki |
| Misconception | suspected → confirmed → corrected → relapsed, or rejected | learner |
| Finding | open → accepted → fixed, or dismissed | wiki |

A superseded claim can still be true for an older version. `applies` holds the range, for example `>=0.18,<0.28`.

## 8. Processing sequences

### 8.1 Attended ingest

```mermaid
sequenceDiagram
  actor U as User
  participant A as Host agent
  participant B as brain
  participant V as Vault
  U->>A: ingest URL
  A->>B: brain ingest URL --json
  B->>B: fetch, store blob, extract, resolve identity
  B->>V: write and commit raw/web/res_x.r1.md (actor brain)
  B-->>A: rev_id, outline, related pages
  A->>B: brain wiki begin --op ingest
  B->>V: commit human edits, record base commit
  A->>V: edit pages, index.md, log.md
  A->>B: brain wiki check
  B-->>A: findings (bad quote on page P)
  A->>V: correct
  A->>B: brain wiki commit
  B->>V: git commit with trailers
  B->>B: register claims, mark run committed
  A-->>U: pages changed, contradictions, open questions
```

### 8.2 Source change to reassessment

```mermaid
sequenceDiagram
  participant B as brain
  participant A as Agent
  actor U as User
  B->>B: refresh: new body, revision r2
  B->>B: section tiers, candidate claims
  B-->>A: candidates with old and new text
  A->>B: class and verdict per candidate, with reason
  U->>B: confirm affected verdicts
  B->>B: claims under review, items get a version range, reassessments open
  A->>B: wiki transaction: new claim, old claim gets version range
  U->>A: relearn (20 minutes)
  A->>B: probe, teach difference, new item, attempt
  B->>B: policy: independent and correct for the new version?
  B-->>U: reassessment satisfied. Old evidence unchanged.
```

## 9. Core algorithms

### 9.1 Revision decision

```text
fetch(doc):
  send If-None-Match / If-Modified-Since if known
  304 -> record last_checked_at; stop
  status not 2xx, login page, or script shell -> finding; stop (no revision)
  blob = store(bytes); body = normalize(extract(bytes))        # NFC, LF, trailing space removed outside code
  if (sha(body), extractor, subject_version) equals the LATEST revision -> stop   # NULL equals NULL here
  insert revision(seq+1, cause = first_capture | source_changed | reextracted)   # same transaction as the comparison
```

### 9.2 Wiki commit (crash-safe order)

```text
commit(run):
  require HEAD == run.base_commit and run is open               # otherwise a person committed; rebase or abort
  findings = check(diff(base, worktree)); stop on error
  lost = human_lines(base) not in worktree; stop unless approved
  git commit  (trailers: Brain-Run, Brain-Op, Brain-Actor, Brain-Model, Brain-Source)   # point of no return
  one SQLite transaction: upsert claims and evidence, triage states, run.result_commit, status = committed
  enqueue index job
doctor: 1. register documents and revisions that exist in raw/ but not in SQLite, from their frontmatter
        2. for each commit with Brain-Run whose run is not committed -> replay the SQLite step from the commit

merge(proposal run):                                          # only a person starts it
  require HEAD of main is clean; merge the branch in a run on main; check again; then the same steps as commit
  claims of a proposal enter the registry here, not at submit
```

Git is first because the SQLite step can be replayed from the files. The opposite order cannot be repaired.

A page may return to an earlier body (A, then B, then A). That is a third revision, because the comparison uses only the latest one. `raw/` frontmatter, with `restricted/` for closed sources, holds every field that the identity tables need, so step 1 of `doctor` also works after a restore from an old backup.

### 9.3 Quote verification

```text
verify(rev_id, quote):
  length >= 25 characters and >= 5 words, or the body is shorter, or the quote is a code span
  collapse whitespace in both texts and keep an offset map to the original body
  exact match -> offsets -> heading, page or time locator
  no match -> fail; return the nearest passage as a hint, never as a pass
```

This proves that the quote exists in that revision. It does not prove the conclusion, the authority or the present validity.

### 9.4 Mastery policy `p1` and change impact

Defined in [13 §4](13-learning-and-assessment.md) and [14 §3](14-continuous-competency-intelligence.md). Prototypes: S7 and S5.

## 10. Errors, idempotency and concurrency

| Topic | Rule |
|---|---|
| Error codes | `BRAIN_E_<AREA>_<NAME>`, with exit code 1 for user errors, 2 for failed checks, 3 for external failures, 4 for state conflicts |
| Idempotency | Jobs are unique on `(stage, target_id, input_key)`. A revision equal to the latest one is not stored again. A repeated command returns the first result. |
| Retry | 4 attempts with exponential delay and jitter, then `dead`. HTTP 4xx except 408 and 429 does not retry. |
| Leases | A worker holds a lease and renews it. An expired lease returns the job to pending. |
| SQLite | WAL, `busy_timeout` 5 s, short write transactions, no network call inside a transaction |
| Vault | One open writer run on the main working copy, enforced by a unique index and a lock file with a process ID. Proposal runs do not take this lock. |
| Human edits during a run | The commit checks the base commit and the hash of each touched file. A conflict stops the commit and shows a three-way diff. |
| Parallel agents | Readers are unlimited. A second writer gets `BRAIN_E_WIKI_LOCKED`. An unattended author uses a Git worktree (`run.workspace = proposal`). Its run waits in `proposed` until a person runs `brain wiki merge`. |

## 11. Configuration

`brain.toml` in the application data folder holds `vault_path`, `data_dir`, allowed model providers per sensitivity, limits, `vector_provider`, `personal_in_git` and refresh policies. Environment variables override it: `BRAIN_VAULT_PATH`, `BRAIN_DATA_DIR`. No path is hardcoded.

## 12. Migration

| From | To |
|---|---|
| v0.4 | No deployed data exists. The DDL starts at schema version 5. Version 6 adds the trials. |
| Existing Research vault | Optional, read-only import: `sources/` become documents, `concepts/` become draft pages for review, `sessions/` become historical notes. A `mastery_level` in frontmatter becomes a **self-reported note**. It is not converted to attempts, because the evidence does not exist. Requires separate permission. |
| Schema changes | Numbered forward-only SQL files. `brain migrate` makes a backup first. |
| Index changes | No migration. Rebuild. |

## 13. Acceptance

A phase is accepted when all its **M** requirements pass their E2E tests in [24](24-requirements-traceability.md), and the metrics for that phase in [18](18-evaluation-and-benchmarking.md) are recorded. A target that was not met is reported. It is not removed.

## 14. Assumptions and open decisions

| ID | Assumption |
|---|---|
| AS-1 | One user, one main machine, English sources |
| AS-2 | The host agent can run a shell command or an MCP client |
| AS-3 | Synthesis happens mostly in attended sessions |
| AS-4 | Fewer than 20 volatile subjects are monitored at first |

Open decisions, risks and their deadlines are in [23](23-open-questions-and-risks.md).
