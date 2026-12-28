# 24 — Requirements Traceability

Requirement text is defined only in [07](07-system-design-spec-v0.5.md). The short text here is for reading. All tests are end-to-end ([ADR-0019](adr/0019-end-to-end-tests-only.md)). The tests are in `tests/e2e/`, and each name holds its number. So far, E2E-10, 21, 22, 24, 25, 26, 29, 31, 32, 33, 36, 40, 41 and 43 exist **in part**, for web pages, PDF, HTML, Markdown and text files. The parts of E2E-26, 40 and 41 for `author`, the merge and the limits are in `test_author.py`, and the split of the index is in `test_index.py`. Of E2E-43, the part about `read` is in `test_mcp.py`. E2E-10 has the parts of the application (`test_material.py`), not the steps of an agent. No requirement is accepted yet. The spikes tested some assumptions. They do not accept requirements.

## 1. Requirement → component → test

| Requirement | Short text | Component | Tests | Phase |
|---|---|---|---|---|
| ACQ-01 | Accept one URL, one local file or one folder without any other module configured | `acquire` | E2E-29, 31 | 1 |
| ACQ-02 | Store original bytes by SHA-256 in `blobs/` before extraction | `acquire` | E2E-31, 32 | 1 |
| ACQ-03 | Give each document one stable ID from its canonical URL, platform ID or file hash | `acquire` | E2E-32 | 1 |
| ACQ-04 | Produce normalized Markdown that keeps headings, code whitespace, tables and page or time markers | `acquire` | E2E-31, 39 | 1 |
| ACQ-05 | Create a new revision only when the normalized body, the extractor or the declared subject version differs from the latest revision | `acquire` | E2E-14, 32 | 1 |
| ACQ-06 | Never store an HTTP error, a login page or a script shell as an extracted revision | `acquire` | E2E-31 | 1 |
| ACQ-07 | Crawl a site section or course within a scope | `acquire` | E2E-02, 03 | 3 |
| ACQ-08 | Obey robots.txt for every request, including assets, and limit the request rate per host | `acquire` | E2E-03, 31 | 1 |
| ACQ-09 | Import X bookmark exports and create a document for each linked resource, with the bookmark text as link context | `acquire` | E2E-01 | 3 |
| ACQ-10 | Import PDF files with page markers (Phase 1), and YouTube transcripts with timestamps, arXiv papers and GitHub files (Phase 3) | `acquire` | E2E-04, 31, 39 | 1, 3 |
| ACQ-11 | Repeat any import without duplicates | `acquire`, `core` | E2E-01, 32 | 1 |
| ACQ-12 | Refresh monitored documents with conditional requests when possible, and compare normalized bodies | `acquire` | E2E-14 | 2 |
| ACQ-13 | Use no LLM in acquisition | `acquire` | E2E-01, 31 | 1 |
| WIK-01 | Create a vault that works in Obsidian and in a plain text editor | `wiki` | E2E-29 | 1 |
| WIK-02 | Run agent edits inside a transaction: `begin`, `check`, `commit` or `abort` | `wiki` | E2E-25, 33 | 1 |
| WIK-03 | Save uncommitted human edits as a separate human commit before an agent edit starts | `wiki` | E2E-24, 37 | 1 |
| WIK-04 | Stop a commit that removes or changes human-written lines until the user approves | `wiki` | E2E-24 | 1 |
| WIK-05 | Check frontmatter, IDs, links, citation form, exact quotes and layer rules before a commit | `wiki` | E2E-33 | 1 |
| WIK-06 | Update `index.md` and append to `log.md` in the same commit as the pages | `wiki`, `kb-ingest` | E2E-06, 33 | 1 |
| WIK-07 | Update existing affected pages when a source is synthesized | `kb-ingest` | E2E-06 | 1 |
| WIK-08 | Give each page and claim an ID that survives a rename | `wiki` | E2E-34 | 1 |
| WIK-09 | Show evidence that is captured but not synthesized | `wiki` | E2E-33 | 1 |
| WIK-10 | Classify tracked claims and require the evidence that the class needs | `wiki` | E2E-33 | 1 |
| WIK-11 | Undo any application commit with one command | `wiki` | E2E-34 | 1 |
| WIK-12 | Split the index by domain when it passes the size limit | `wiki` | E2E-41 | 4 (built) |
| QRY-01 | Read the index and wiki pages before evidence search, unless the question needs evidence directly | `kb-query` | E2E-05 | 1 |
| QRY-02 | Search wiki and evidence lexically with filters, without vectors | `retrieve` | E2E-22, 27 | 4 |
| QRY-03 | Add vectors as an optional provider and combine ranks with RRF | `retrieve` | E2E-23 | 4 |
| QRY-04 | Verify an exact quote against a revision and return its locator | `core` | E2E-33 | 1 |
| QRY-05 | State in the answer when coverage is missing, stale or contradictory | `kb-query` | E2E-08, 35 | 1 |
| QRY-06 | Promote a useful result to an update, a new page, a hypothesis or the review queue, with provenance | `kb-query`, `wiki` | E2E-07 | 1 |
| QRY-07 | Limit results per document and include linked context | `retrieve` | E2E-22 | 4 |
| QRY-08 | Search the latest revision by default and any revision on request | `retrieve` | E2E-22 | 4 |
| LNT-01 | Run deterministic checks without a model: links, orphans, IDs, quotes, index drift, unsynthesized high-value sources | `wiki` | E2E-33 | 1 |
| LNT-02 | Run semantic checks as a separate skill: contradiction, unsupported conclusion, duplicate concept, missing prerequisite | `kb-lint` | E2E-08 | 4 (built) |
| LNT-03 | Store each finding with severity, basis and decision | `currency` | E2E-41 | 4 (built) |
| LNT-04 | Correct only link and index errors automatically | `wiki` | E2E-33, 34 | 1 |
| LRN-01 | Teach from one supplied file with no wiki and no corpus | `tutor`, `learner` | E2E-18, 28 | 5 |
| LRN-02 | Answer a plain question without starting a tutoring session | `tutor`, `kb-query` | E2E-35 | 1 |
| LRN-03 | Record each scored answer with item, response, criteria, outcome, assistance, grader and time | `learner` | E2E-30, 38 | 2 |
| LRN-04 | Derive levels in code with a named policy version and stored reasons | `learner` | E2E-38 | 2 |
| LRN-05 | Never raise a level above 1 from multiple-choice answers alone, or above 3 from assisted answers | `learner` | E2E-30, 38 | 2 |
| LRN-06 | Record misconceptions with occurrences, status and relapse | `learner` | E2E-13 | 5 |
| LRN-07 | Resume a session with a different model or host | `learner` | E2E-12 | 5 |
| LRN-08 | Schedule recall items with FSRS and competencies with delayed checks | `learner` | E2E-49 | 5 |
| LRN-09 | Build a session plan for a stated number of minutes and explain each choice | `learner` | E2E-18 | 5 |
| LRN-10 | Let the user dispute a grade or void an item | `learner` | E2E-42 | 5 |
| LRN-11 | Report learner dimensions separately | `learner` | E2E-38, 43 | 2 |
| LRN-12 | Generate study guides, quizzes and codebase onboarding material in `learning/` | `study-material`, `learner`, `tutor` | E2E-10, 11 | 6 (built) |
| LRN-13 | Export all learner records as JSON Lines and Markdown, and import them | `learner` | E2E-42 | 5 |
| LRN-14 | Send an evidence-checked discovery from a session to the wiki through the normal transaction | `tutor`, `wiki` | E2E-09 | 5 |
| CUR-01 | Compare revisions by section and assign a deterministic tier | `currency` | E2E-14 | 2 |
| CUR-02 | List candidate claims from vanished quotes, changed sections and changelog terms | `currency` | E2E-14, 15 | 2 |
| CUR-03 | Record an interpreted class and verdict with its basis | `currency` | E2E-15 | 2 |
| CUR-04 | Create a reassessment only for competencies that require an affected claim and have a level of 2 or more | `currency` | E2E-15 | 2 |
| CUR-05 | Keep attempts, levels and old evidence unchanged | `currency` | E2E-17 | 2 |
| CUR-06 | List affected pages, learning files and items | `currency` | E2E-15 | 7 (built) |
| CUR-07 | Propose a targeted relearning session for the affected claims only | `relearn` | E2E-16 | 2 |
| CUR-08 | Close a reassessment only with an observed, independent, correct attempt for the same competency and the new version, or a user waiver with a reason | `currency` | E2E-17 | 2 |
| CUR-09 | Separate the six states: claim changed, claim not applicable, forgotten, misunderstood, never assessed, item obsolete | `currency` | E2E-44 | 7 (built) |
| CUR-10 | Report monitored coverage and the date of the last check | `currency` | E2E-44 | 7 (built) |
| PRJ-01 | Read dependency versions from lock files in registered folders, without changes and without running code | `project` | E2E-19, 20 | 2 (`uv.lock` and `package-lock.json`, invented projects and one real one), 8 (six more files, invented projects) |
| PRJ-02 | Classify a change per project: affects now, affects a later upgrade, not relevant | `project` | E2E-20 | 2 (fixture), 8 |
| PRJ-03 | Link architecture decisions and competencies to a project page | `currency`, `project`, `wiki` | E2E-19 | 8 (invented projects) |
| EFF-01 | Record each intervention with method, reason and time | `learner` | E2E-16, 38 | 2 |
| EFF-02 | Support randomized matched-topic comparisons with a fixed primary outcome | `learner` | E2E-45 | 9 |
| EFF-03 | Never report session count, time or immediate quiz score as learning | `learner` | E2E-43 | 5 |
| OPS-01 | Rebuild `index.sqlite` from the vault and `state.sqlite` | `retrieve` | E2E-22 | 4 |
| OPS-02 | Back up `state.sqlite` with the SQLite backup API, plus blobs and vault | `core` | E2E-21 | 1 |
| OPS-03 | Detect and repair differences between Git and SQLite with `brain doctor` | `core` | E2E-25, 36 | 1 |
| OPS-04 | Permit one vault writer at a time | `core`, `wiki` | E2E-37 | 1 |
| OPS-05 | Apply a source, time and cost limit to unattended runs | `wiki` | E2E-41 | 4 (built, the cost is an estimate) |
| OPS-06 | Run each operating mode A–H with unused modules disabled | `all` | E2E-27, 28, 29, 47 | by mode |
| OPS-07 | Migrate the schema forward with a backup first | `core` | E2E-36 | 1 |
| SEC-01 | Offer no shell, network or free file access through MCP | `MCP server` | E2E-26, 40 | 4 (built) |
| SEC-02 | Return learner records only from the `learn` profile | `MCP server` | E2E-43 | 5 |
| SEC-03 | Block private, loopback and link-local addresses, including after redirects | `acquire` | E2E-31 | 1 |
| SEC-04 | Limit download size, decompressed size, page count and extraction time | `acquire` | E2E-31 | 1 |
| SEC-05 | Keep every file write inside configured roots | `core` | E2E-33 | 1 |
| SEC-06 | Label documents `public`, `licensed` or `private`. Keep `private` and `licensed` bodies outside the vault by default | `core` | E2E-33, 40 | 1 (storage), 4 (server) |
| SEC-07 | Store no secret in the vault or the database | `wiki` | E2E-33 | 1 |
| SEC-08 | Publish only allow-listed pages | `publishing` | E2E-46 | with publishing |
| NFR-01 | Lexical search p95 under 50 ms at 50k chunks on the reference machine (Apple M1, 8 GB) | `retrieve` | E2E-48 | 4 |
| NFR-02 | Hybrid search p95 under 150 ms at 50k chunks, without query embedding time | `retrieve` | E2E-48 | 4 |
| NFR-03 | `brain wiki check` under 2 s for a commit of 15 pages | `wiki` | E2E-33 | 1 |
| NFR-04 | Full index rebuild without vectors under 5 minutes at 10,000 documents | `retrieve` | E2E-48 | 4 |
| NFR-05 | Restore to a working state within 30 minutes from backup | `core` | E2E-21 | 1 |
| NFR-06 | Installation with one tool (`uv`) and no service | `package` | E2E-36 | 1 |
| NFR-07 | Python 3.12 or later that can load SQLite extensions | `core` | E2E-36 | 1 |
| NFR-08 | All commands accept `--json` and return stable error codes | `all` | E2E-36 | 1 |

## 2. Invariant → test

| Invariant | Tests |
|---|---|
| INV-01 | E2E-29, schema review |
| INV-02 | E2E-32, 33 |
| INV-03 | E2E-21, 25 |
| INV-04 | E2E-22 |
| INV-05 | E2E-29 |
| INV-06 | E2E-17, 38 (checked in S5) |
| INV-07 | E2E-30, 38, 40 |
| INV-08 | E2E-16, 17, 38 (checked in S5 and S7) |
| INV-09 | E2E-09, 33 |
| INV-10 | E2E-07, 33 |
| INV-11 | E2E-24, 25, 34 |
| INV-12 | E2E-27, 47 |
| INV-13 | E2E-12, 23 |
| INV-14 | E2E-26, 40 |
| INV-15 | E2E-47, schema review |

## 3. Goal → requirements

| Goal | Requirements |
|---|---|
| G-1 Growing wiki | WIK-01 to WIK-12, QRY-01 to QRY-08, LNT-01 to LNT-04 |
| G-2 Evidence and history | ACQ-02 to ACQ-06, ACQ-12, CUR-05 |
| G-3 Teaching and assessment | LRN-01 to LRN-14, EFF-01 to EFF-03 |
| G-4 Affected competencies | WIK-10, CUR-01 to CUR-10, PRJ-01 to PRJ-03 |
| G-5 Portable and local | WIK-01, LRN-13, OPS-01 to OPS-07, NFR-06 |

## 4. Test catalogue

E2E-01 to E2E-30 are the scenarios in [25](25-end-to-end-scenarios.md) with the same number. Each scenario there has a pass condition. Each runs with local fixtures and recorded model output.

| Test | Steps | Pass condition |
|---|---|---|
| E2E-31 Safe single ingest | Ingest FX-SITE pages: good, 404, login, script shell, robots-blocked, redirect to a private address, oversized file, compressed file that expands past the limit, PDF with too many pages, page with code and tables, normal PDF. Then 10 pages from one host. | Only the good pages have revisions. Each other page has the correct reason. Code whitespace and PDF page markers are intact. The time between requests obeys the rate limit. No model call was made. |
| E2E-32 Identity and repeat | Ingest the same page through three URLs; then again; then changed; then with noise only; then with the first body again. Ingest two pages with one file name. | One document, three revisions, three aliases. The noise-only fetch adds none. No file is overwritten. |
| E2E-33 Commit gate | Submit edits with a false quote, broken link, missing index entry, duplicate ID, changed `raw/` file, learner key, secret, a path outside the vault, a symbolic link that leaves the vault, and each claim class without its evidence. Ingest one `private` file. Then commit 15 pages. | Each is stopped with its own code. The corrected edit passes. An unsynthesized source is listed. The private body is not in the vault. The check time is recorded against NFR-03. |
| E2E-34 Rename and revert | Rename a page, correct links, commit, then revert the run. Also: supersede a claim that is under review, revert, and revert the revert. | Page and claim IDs stay. Revert restores the text and claim state. |
| E2E-35 Plain question | Ask a covered question, then one without evidence | Direct answer with citation and no quiz. The second answer abstains. No attempt is written. |
| E2E-36 Install and migrate | Install in a clean environment; migrate an older database; start with a newer schema and with a Python that cannot load extensions | Backup exists before migration. The newer schema is refused. `doctor` names the Python problem. All commands return valid JSON. |
| E2E-37 Two writers | Start a second run during an open run; save a human edit first | The second gets `BRAIN_E_WIKI_LOCKED`. The human edit is a separate commit. |
| E2E-38 Policy | Record the S7 histories through the CLI, with unrecorded teaching and a failed probe among them. Try to change a stored attempt. | Levels, reasons and counts match S7. The change is refused. |
| E2E-39 Formats | Ingest FX-DOCS: PDF, transcript from a captions file, arXiv v1 and v2, GitHub file, clipped page | Locators resolve: `brain read` with the locator shows the words. For code, `brain quote` also gives the line. arXiv versions are revisions of one document. |
| E2E-40 MCP limits | List tools in each profile. Try a path escape, a level change, an attempt that claims a human grade, a human verdict, and a `private` read with a provider that is not allowed. | No such tool, or refused. |
| E2E-41 Unattended work | Run synthesis with a low limit while an attended run is open. Merge the proposal. Dismiss a finding and lint again. Pass the index size limit. | Stops at the limit. The attended run is not blocked. Claims enter the registry only at the merge. The finding does not return. The index is split. |
| E2E-42 Dispute and exchange | Dispute a grade, void an item, export, import into an empty system | Original attempt remains. The level is computed again. Both systems report the same status. |
| E2E-43 Learner privacy and reports | Read reports; search for a misconception through `read` | No result. Reports show separate dimensions and "not assessed", and no learning claim from time or session count. The search through the MCP profile `read` belongs to BL-52. |
| E2E-44 Six states and coverage | Create one example of each state | Six different texts. Unmonitored subjects and last check dates are shown. |
| E2E-45 Matched trial | Assign six pairs, record outcomes, make the report | Assignment is random and fixed. The grader input hides the condition. Raw data is shown. |
| E2E-46 Publishing | Publish one allowed page and one private page | Only the allowed page leaves. Applies only if publishing is built. |
| E2E-47 Operating modes | Run modes A to H with other modules disabled | Each mode works. No disabled module's data changes. |
| E2E-48 Performance | Time the commands on a corpus of 10,000 documents and 50,000 chunks | Values are recorded against NFR-01, NFR-02 and NFR-04. |
| E2E-49 Schedules | With a controlled clock: answer a recall item wrong, with help and correctly; complete a skill check; move time by 7, 30 and 90 days; fail one check | Due dates follow FSRS for the item and the ladder for the skill. The failed check opens a `forgotten` reassessment. No row has both schedulers. |

## 5. Brief → design

| Section of the brief | Where |
|---|---|
| Artifact audit, overlap | [01](01-existing-artifact-audit.md), [02](02-contribution-overlap-duplication.md) |
| Karpathy alignment, gaps | [03](03-karpathy-llm-wiki-alignment.md), [04](04-gap-analysis.md) |
| State of the art, moat | [05](05-state-of-the-art-and-competitive-moat.md) |
| Four architectures | [06](06-architectural-alternatives.md) |
| Specification | [07](07-system-design-spec-v0.5.md) |
| Modules and independence | [08](08-module-boundaries-and-contracts.md) |
| Data, ownership | [09](09-data-model-and-ownership.md) |
| Wiki, ingestion, maintenance | [10](10-wiki-schema-and-vault-structure.md), [11](11-ingestion-and-retrieval.md), [12](12-knowledge-compilation-and-maintenance.md) |
| Learning, currency, time, projects | [13](13-learning-and-assessment.md), [14](14-continuous-competency-intelligence.md), [15](15-temporal-and-project-relationships.md) |
| Agents, MCP, security | [16](16-agent-skills-and-mcp-contracts.md), [17](17-security-privacy-and-recovery.md) |
| Evaluation, cost, experiment | [18](18-evaluation-and-benchmarking.md), [19](19-cost-and-capacity-model.md), [20](20-architecture-4-validation-experiment.md) |
| Roadmap, backlog, risks | [21](21-implementation-roadmap.md), [22](22-prioritized-engineering-backlog.md), [23](23-open-questions-and-risks.md) |
| Scenarios | [25](25-end-to-end-scenarios.md) |
| Explorer | [`architecture-explorer.html`](../architecture-explorer.html) |
