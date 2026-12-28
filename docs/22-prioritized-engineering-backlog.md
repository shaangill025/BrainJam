# 22 — Prioritized Engineering Backlog

Priority: **1** necessary, **2** important, **3** optional. Size: S up to 0.5 day, M up to 1.5 days, L up to 3 days. The order inside a phase is the build order. Tests are defined in [24](24-requirements-traceability.md).

**Status, 2026-12-25:** BL-00, 01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 11, 14, 15, 19, 20, 21 and 22 are complete. BL-18 is complete, and the candidate rules failed on its holdout ([`experiments/claim-rules`](../experiments/claim-rules/README.md)). A model comparison was better on the same claims, so it replaced two of the three rules of BL-21 (`brain change compare` and `propose`). **BL-16 and BL-17 are complete** (2026-12-27): permission examples for Claude Code and Codex, [a second trial](../experiments/injection/second/README.md) with hostile documents (0 actions, warnings not passed by the script), [40 questions to 20 real pages](../experiments/real-sources/README.md), and [`netkit`](../experiments/netkit/README.md), which found one error in `brain change decide`, now corrected. BL-57 is complete (`brain schedule coverage`). BL-59 is complete (`brain change effect`). BL-58 is complete (`brain digest`). BL-61 is complete (`src/brain/currency/states.py`). BL-41 is complete ([`skills/kb-lint`](../skills/kb-lint/SKILL.md), `brain review`). BL-60 is complete ([`skills/relearn`](../skills/relearn/SKILL.md)). BL-62 is complete: the second independent test found 25 of 25 affected claims. BL-37 is complete: the keyword search missed nothing on FX-QA ([`experiments/search-quality`](../experiments/search-quality/README.md)). By its own condition, BL-38 is closed and not built. BL-25 is complete: the user decided full go on 2026-12-26 ([ADR-0023](adr/0023-full-go-for-currency-in-daily-use.md)). BL-39 and BL-52 are complete: `brain mcp` with the profiles `read` and `learn` ([16 §5](16-agent-skills-and-mcp-contracts.md#5-mcp-server)), without the mode `onboard`. No skill was tested with it. BL-40, BL-42 and BL-43 are complete: the profile `author`, `brain wiki merge` and `brain wiki split-index` ([12 §3](12-knowledge-compilation-and-maintenance.md#3-batch-synthesis)). They were tested with a scripted client, not with a real model. BL-23 is complete. BL-28 and BL-29 are complete (`brain crawl`, [document 11, section 2](11-ingestion-and-retrieval.md#working-now-a-part-of-a-site-or-a-course-srcbrainacquirecrawlpy)). They were tested only with the local test site, not with a real one. BL-30 is complete: E2E-04 and the arXiv and GitHub parts of E2E-39 have tests. The steps of E2E-04 that an agent does were not tested. BL-24 is complete for invented projects (`brain project`). BL-64 and BL-66 are complete: three real folders of two repositories are registered, and the most urgent one sets the urgency ([15 §4](15-temporal-and-project-relationships.md#4-project-applicability)). BL-63 is complete: eight lock files are read ([15 §4](15-temporal-and-project-relationships.md#4-project-applicability)). BL-65 is complete: `brain dashboards projects` writes a page for each registered project, with the decisions to examine again. Both were tested only with invented projects. The relearning steps of BL-60 are a part of the `tutor` skill. BL-45, BL-47, BL-48, BL-49 and BL-51 are complete, but the planner knows the use in projects only for checks after a source change. BL-44, BL-46 and BL-55 are complete: the mode `onboard` asks about exact places in the code of a registered project at one commit ([13 §12](13-learning-and-assessment.md#12-learn-a-codebase)). One trial with a simulated learner on an invented project was done; no real codebase and no real learner. BL-53 is complete (`dashboards/competency.md`). BL-54 and BL-56 are complete ([`skills/study-material`](../skills/study-material/SKILL.md), `brain learner material check` and `exercises`, [13 §13](13-learning-and-assessment.md#13-study-material-and-exercises)). They were tried once with invented sources. The condition "both outputs were used" of Phase 6 is open: no person used them. Refresh schedules (`weekly`, `monthly`) work with `brain schedule` and `brain refresh --due`; nothing starts them by itself. The replay and `revert` of BL-12 work, also for claims. Of BL-50, dispute and void work, and the accuracy test was done once ([`experiments/grade-accuracy`](../experiments/grade-accuracy/README.md)). The official result is "not passed". The first labels had errors, so a clean second test is open. BL-35 and BL-36 (search and read) were built early, because the user asked for them. BL-13 was tested once with agents on an invented knowledge base ([`experiments/query-skill`](../experiments/query-skill/README.md)): passed, not proven. The agents also searched for questions that the wiki answers. E2E-05 did not permit this at that time; the user permitted it after the run. For promotion (E2E-07), the code checks run and citations, but only the skill asks the user, and a statement without a citation is accepted. `brain` now gives a warning for it (`NO_SOURCE`, [document 12, section 5](12-knowledge-compilation-and-maintenance.md)). BL-16 is partly complete. All three parts exist: permission examples for Claude Code, FX-INJECT ([`experiments/injection`](../experiments/injection/README.md)) and FX-QA with invented sources. On FX-INJECT, no agent did what a document said in 5 runs, but by the rule 3 of 30 warnings are missing. Open: FX-QA from 20 real sources, a permission example for Codex, and a trial without a hint and with the permission examples in use. `uv run pytest` runs the tests. GitHub runs them for each pull request on Linux, and after each merge also on macOS (`.github/workflows/tests.yml`).

## Phase 0, remaining checks

| ID | Task | P | Size | Done when |
|---|---|---|---|---|
| BL-00 | Install `uv` after approval. Load sqlite-vec in its Python. Test trafilatura on five real pages. | 1 | S | **Complete.** Results are in S10. OQ-1 and OQ-5 are closed. |

## Phase 1, usable wiki

| ID | Task | P | Size | Depends on | Tests |
|---|---|---|---|---|---|
| BL-01 | Package, `brain.toml`, `safe_path`, IDs, JSON errors, CI with the E2E runner | 1 | S | BL-00 | E2E-36 |
| BL-02 | `state.sqlite` with its schema (now 6), forward migrations, `doctor` base checks | 1 | S | 01 | E2E-36 |
| BL-03 | `brain init`: vault layout, `SCHEMA.md`, `AGENTS.md`, `CLAUDE.md`, hook path | 1 | S | 01 | E2E-29 |
| BL-08 | **First real use:** `kb-ingest` skill with plain Git and one source file that the user saved by hand | 1 | S | 03 | E2E-29 |
| BL-04 | Safe fetcher: address checks at each redirect, robots, rate, size, status gate | 1 | M | 01 | E2E-31 |
| BL-05 | Identity, aliases and canonical URL | 1 | M | 02 | E2E-32 |
| BL-06 | HTML, Markdown and PDF extraction in a limited subprocess | 1 | M | 04 | E2E-31, 32 |
| BL-07 | Blobs, revisions, `raw/` files with recovery fields, registration from `raw/` | 1 | S | 05, 06 | E2E-32 |
| BL-09 | Quote verification with locators | 1 | S | 07 | E2E-33 |
| BL-10 | `wiki begin, check, commit, abort`, one writer | 1 | L | 09 | E2E-25, 33, 37 |
| BL-20 | Claim registry, claim classes, `supersedes`, state history | 1 | S | 10 | E2E-33, 34 |
| BL-11 | Human-line protection | 1 | S | 10 | E2E-24 |
| BL-12 | Crash replay from trailers in `doctor`; `revert` | 1 | M | 20 | E2E-25, 34 |
| BL-13 | `kb-query` skill with promotion and abstention | 1 | M | 10 | E2E-05, 06, 07, 35 |
| BL-14 | Deterministic lint and `dashboards/knowledge.md` | 1 | S | 10 | E2E-33 |
| BL-15 | Backup, restore, `forget` | 1 | S | 02 | E2E-21 |
| BL-16 | Host permission templates, FX-INJECT, FX-QA from 20 real sources | 1 | M | 13 | E2E-26 |

## Phase 2, Architecture 4 experiment

| ID | Task | P | Size | Depends on | Tests |
|---|---|---|---|---|---|
| BL-17 | FX-SYN library, documents, truth table | 1 | M | 07 | E2E-14 |
| BL-18 | FX-HTTPX with 60 claims; frozen labels; FX-HOLDOUT selected last | 1 | M | 07 | E2E-14 |
| BL-19 | Refresh and section tiers. Protect numbers and code. | 1 | M | 07 | E2E-14 |
| BL-21 | Candidate rules and changelog parser | 1 | S | 19, 20 | E2E-15 |
| BL-22 | Competency, item, attempt, intervention, policy `p1` | 1 | M | 02 | E2E-30, 38 |
| BL-23 | Decisions, impact, reassessment | 1 | M | 21, 22 | E2E-15, 16, 17 |
| BL-24 | Project applicability for the fixture (**done** 2026-12-25, invented projects only) | 1 | S | 23 | E2E-20 |
| BL-25 | Baselines, runs, written result, go or no-go | 1 | M | 23 | – |

## Phase 3, bulk acquisition

| ID | Task | P | Size | Tests |
|---|---|---|---|---|
| BL-26 | Durable jobs, leases, retry, `brain work` (**done** 2026-12-24 for downloads) | 1 | M | E2E-01 |
| BL-27 | `brain import`: xarchive reader, `SourceItem/1` lines, configured tools (**done** 2026-12-24) | 1 | S | E2E-01 |
| BL-28 | `site` connector with dry run and limit report (**done** 2026-12-26) | 1 | M | E2E-03 |
| BL-29 | `course` connector with order and sections (**done** 2026-12-26) | 1 | S | E2E-02 |
| BL-30 | arXiv and GitHub resolvers (**done** 2026-12-26) | 1 | S | E2E-04, 39 |
| BL-31 | YouTube captions with time windows (**done** 2026-12-27 for files of the user; no download, because YouTube does not permit it) | 2 | S | E2E-39 |
| BL-32 | `clipper` connector (**done** 2026-12-27) | 2 | S | E2E-39 |
| BL-33 | Triage rules and coverage dashboard (**done** 2026-12-27) | 1 | S | E2E-01 |
| BL-34 | Optional Docling extractor (**closed** 2026-12-28, not built: the PDF files that the user stored give readable text. Signal to start again: an important PDF gives text that cannot be used) | 3 | S | E2E-39 |

## Phase 4, search, MCP, maintenance

| ID | Task | P | Size | Tests |
|---|---|---|---|---|
| BL-35 | `index.sqlite`, chunks, FTS5, rebuild | 1 | M | E2E-22, 27 |
| BL-36 | `search` and `read` with filters and separate layers | 1 | M | E2E-22 |
| BL-37 | Baselines B1–B4 on FX-QA | 1 | S | – |
| BL-38 | Vector provider and RRF, only if B4 shows a gain | 3 | M | E2E-23 |
| BL-39 | MCP profile `read` | 1 | S | E2E-40 |
| BL-40 | MCP profile `author` on a worktree (**done** 2026-12-27) | 2 | M | E2E-26, 40 |
| BL-41 | Semantic `kb-lint`, finding lifecycle, review queue | 1 | M | E2E-08, 41 |
| BL-42 | Unattended synthesis with limits, `wiki merge` (**done** 2026-12-27) | 2 | M | E2E-41 |
| BL-43 | Domain indexes, sensitivity rules (**done** 2026-12-27, `licensed` text is not decided) | 2 | S | E2E-40 |

## Phase 5, learning

| ID | Task | P | Size | Tests |
|---|---|---|---|---|
| BL-44 | `tutor` skill: diagnose, Socratic loop, modes | 1 | L | E2E-09, 18 |
| BL-45 | Sessions, `SessionState`, resume | 1 | S | E2E-12 |
| BL-46 | Assistance capture in all tutor modes | 1 | S | E2E-30 |
| BL-47 | Misconceptions, occurrences, relapse, root hypothesis | 1 | M | E2E-13 |
| BL-48 | FSRS for recall items, delayed checks for skills | 1 | M | E2E-49 |
| BL-49 | Planner with reasons | 1 | M | E2E-18 |
| BL-50 | Dispute, void, calibration on FX-GRADE (second set is ready since 2026-12-28; the labels of the user are missing) | 1 | M | E2E-42 |
| BL-51 | Export and import | 1 | S | E2E-42 |
| BL-52 | MCP profile `learn`, privacy checks | 1 | S | E2E-43 |
| BL-53 | `dashboards/competency.md` | 2 | S | E2E-43 |

## Phases 6 to 9

| ID | Phase | Task | P | Size | Tests |
|---|---|---|---|---|---|
| BL-54 | 6 | `study-material` skill, curriculum format (**done** 2026-12-27, invented sources only) | 2 | M | E2E-10 |
| BL-55 | 6 | Codebase onboarding | 2 | M | E2E-11 |
| BL-56 | 6 | Exercise set from items (**done** 2026-12-27) | 2 | S | E2E-10 |
| BL-57 | 7 | Monitored subjects, coverage report | 1 | M | E2E-44 |
| BL-58 | 7 | Weekly digest with urgency | 1 | M | E2E-44 |
| BL-59 | 7 | Impact on pages, learning files, items | 1 | M | E2E-15 |
| BL-60 | 7 | `relearn` skill | 1 | M | E2E-16, 17 |
| BL-61 | 7 | Six states in reports | 1 | S | E2E-44 |
| BL-62 | 7 | Second holdout and precision review | 1 | S | – |
| BL-63 | 8 | Python and npm lock readers (**done** 2026-12-27, eight files) | 2 | M | E2E-20 |
| BL-64 | 8 | Register and scan projects (**done** 2026-12-27) | 2 | S | E2E-19 |
| BL-65 | 8 | Project page, decisions to reconsider (**done** 2026-12-27, invented projects only) | 2 | M | E2E-19 |
| BL-66 | 8 | Urgency from several projects (**done** 2026-12-27, two real projects) | 2 | S | E2E-20 |
| BL-67 | 9 | Matched-pair assignment and blind grading (**done** 2026-12-27, tested with a simulated learner; no real trial yet) | 2 | M | E2E-45 |
| BL-68 | 9 | Report and comparison with Shikhu (`brain learner trial result` is the report, and [the rules are compared](../experiments/shikhu/README.md); a real trial and the four weeks of use are missing) | 2 | M | E2E-45 |

## First two to three weeks

BL-00 → 01 → 03 → **08 (use it with a real saved source)** → 02 → 04 → 05 → 06 → 07 → 09 → 10. BL-08 is complete by day 4 at the latest. Then change the schema from what you learn, before BL-20. The sizes are upper limits, so their sum is higher than a typical result.

## Deferred, with the signal that restarts them

| Item | Signal |
|---|---|
| Notion publishing | Another person asks to read a page |
| Playwright | More than 10% of wanted pages are script shells |
| Whisper | More than 10 wanted videos have no captions |
| Vision descriptions | Diagram questions fail in FX-QA |
| Batch tagging | Filters by domain are needed for unsynthesized documents |
| Fitted FSRS | 512 next-day reviews exist |
| Method personalization | Phase 9 shows a stable difference |
| Docling | An important PDF gives text that cannot be used |
