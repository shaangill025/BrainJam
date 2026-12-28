# 21 — Implementation Roadmap

Estimates are focused days for one experienced engineer with coding agents. They are judgments with a wide range. Calendar time is longer.

## 1. Order and reasons

| Phase | Name | Days | Milestone |
|---|---|---|---|
| 0 | Design and spikes | Done, except two checks | – |
| 1 | Wiki you can use | 10–16 | **Personally useful MVP** |
| 2 | Architecture 4 experiment | 5.5–9 | **Proof of concept, go or no-go** |
| 3 | Bulk acquisition | 6–9 | |
| 4 | Search, MCP, maintenance | 7–11 | |
| 5 | Socratic learning and retention | 8–13 | **Integrated adaptive learning system** |
| 6 | Study material and onboarding | 3–5 | |
| 7 | Currency in daily use | 6–10 | |
| 8 | Projects | 4–7 | **Complete personal Architecture 4** |
| 9 | Effectiveness trials | 3–5, plus months of data | |
| – | Commercial platform | Not planned | Decide after H1–H6 |

Total for Phases 1–8: 49.5–80 days. The Phase 1 estimate was raised from 6–10 after a review compared it with the task sizes in [22](22-prioritized-engineering-backlog.md), which add up to 17 days at most.

**Changes to the proposed order**

1. Acquisition and wiki are one phase. An archive without a wiki is not useful, and a wiki needs only one-source ingest.
2. The Architecture 4 experiment moves from Phase 8 to Phase 2.
3. Query promotion moves into Phase 1, because it is part of the original pattern.
4. Hybrid search comes after bulk import, when the corpus is large enough to need it.
5. Rapid assessment follows the Socratic work, because both use the same item and attempt records.

```mermaid
flowchart LR
  P0[0 Spikes] --> P1[1 Wiki MVP]
  P1 --> P2[2 A4 experiment]
  P1 --> P3[3 Bulk acquisition] --> P4[4 Search and MCP]
  P2 --> P5[5 Learning]
  P5 --> P6[6 Study material]
  P2 -->|go| P7[7 Currency]
  P5 --> P7 --> P8[8 Projects] --> P9[9 Trials]
  P4 --> P7
```

**The user decided full go on 2026-12-26** ([ADR-0023](adr/0023-full-go-for-currency-in-daily-use.md)). It sets the order inside Phase 7, and a checkpoint after the second test.

If Phase 2 says no-go, Phases 3 to 6 are still valuable, and Phase 7 becomes a small "source changed" notice.

## 2. Phases

### Phase 0 — remaining checks (0.5 day)
- Install `uv` (needs the user's approval). Check that its Python loads sqlite-vec.
- Test trafilatura on code blocks and tables from five real pages.

### Phase 1 — Wiki you can use
| | |
|---|---|
| Objective | Add a source, ask questions, trust and undo changes |
| Scope | `core`, `acquire` (`url`, `file` including PDF text), `wiki` transaction, checks and claim registry, skills `kb-ingest`, `kb-query`, `kb-lint` (deterministic part), backup, `doctor`, security rules for fetch and paths |
| Excluded | Crawling, vectors, MCP, learner records, unattended runs |
| Depends on | Phase 0 |
| Reuse | `crawl_site.py`: URL and status rules, arXiv and GitHub fetchers. `state.sql`. Draft `SCHEMA.md`. |
| Tasks | BL-01 to BL-16, BL-20 |
| Acceptance | 20 real sources; every citation passes; 15 of 20 covered questions answered from the wiki; forced stop at each commit step is recovered; human text is never lost; vault is readable without `brain` |
| Tests | E2E-05, 06, 07, 21, 24, 25, 26, 29, 31–37 |
| Risks | Too much infrastructure before use. Rule: ingest a real source by day 4, with a saved file, the skill and plain Git (BL-08). |
| Done | The user has used it for one week without a workaround |

### Phase 2 — Architecture 4 experiment
| | |
|---|---|
| Objective | Test the differentiation hypothesis early |
| Scope | [20](20-architecture-4-validation-experiment.md): refresh, tiers, candidates, decisions, minimal items, attempts and interventions, policy `p1`, lock-file fixture |
| Excluded | Schedules, dashboards, semantic lint, automatic verdicts |
| Depends on | Phase 1 |
| Reuse | S3, S5 and S7 as references. Socratic rubric. |
| Tasks | BL-17 to BL-19, BL-21 to BL-25 |
| Acceptance | Document 20, section 8 |
| Tests | E2E-14, 15, 16, 17, 20 (fixture), 30, 38 |
| Risks | Label bias; a strong B-LLM baseline |
| Done | Written result and a go or no-go decision by the user |

### Phase 3 — Bulk acquisition
| | |
|---|---|
| Objective | Bring in bookmarks, courses, documentation trees |
| Scope | Job queue, `site`, `course`, `x_export`, `clipper`, YouTube, arXiv, GitHub, triage, coverage dashboard |
| Excluded | Playwright, Whisper, OCR, RSS |
| Depends on | Phase 1; an export file from the user (OQ-3) |
| Reuse | Crawler scope logic, course map format |
| Tasks | BL-26 to BL-34 |
| Acceptance | 5,000 bookmarks imported, stopped and resumed with no duplicates; each failure has a reason; no model cost |
| Tests | E2E-01, 02, 03, 04, 39 |
| Risks | Dead links, rate limits, YouTube changes |
| Done | The real archive is in the system |

### Phase 4 — Search, MCP and maintenance
| | |
|---|---|
| Objective | Find knowledge at scale and keep it correct |
| Scope | `index.sqlite`, FTS5, optional vectors after test B4, `read` and `author` profiles, semantic lint, review queue, unattended synthesis on branches, cost limits |
| Excluded | Learner tools |
| Depends on | Phase 3 |
| Tasks | BL-35 to BL-43 |
| Acceptance | Retrieval targets on FX-QA; rebuild from nothing; works with no vector provider; FX-INJECT passes |
| Tests | E2E-08, 22, 23, 27, 40, 41, 48 |
| Risks | Vectors give no gain. Then leave them out. |
| Done | Decision on vectors is recorded with numbers |

### Phase 5 — Socratic learning and retention
| | |
|---|---|
| Objective | Teach, record and schedule with honest evidence |
| Scope | `tutor` skill, full `learner`, misconceptions, FSRS, delayed checks, planner, `learn` profile, export and import, resume, grade calibration |
| Excluded | Method personalization |
| Depends on | Phase 2 schema. Not on Phases 3 and 4. |
| Reuse | Socratic dialogue rules and probing patterns; quiz rules from Tutor Skills |
| Tasks | BL-44 to BL-53 |
| Acceptance | Session with one PDF and no wiki; resume with another model; LLM grader false passes ≤ 5% on FX-GRADE |
| Tests | E2E-09, 12, 13, 18, 28, 30, 42, 43, 49 |
| Risks | Grading quality; recording slows the dialogue |
| Done | 10 real sessions with complete records |

### Phase 6 — Study material and onboarding
| | |
|---|---|
| Objective | Curricula, study guides, quizzes and codebase onboarding |
| Scope | `study-material` skill, `learning/` formats, `onboard` mode |
| Excluded | A second vault, percent badges |
| Depends on | Phase 5 |
| Reuse | Tutor Skills templates and exercise types, with MIT notice |
| Tasks | BL-54 to BL-56 |
| Acceptance | One certification plan and one onboarding path, both linked to competencies |
| Tests | E2E-10, 11 |
| Risks | Many files with little value. Limit per run. |
| Done | Both outputs were used |

### Phase 7 — Currency in daily use
| | |
|---|---|
| Objective | Keep competence current with little noise |
| Scope | Monitored subjects, weekly digest, learning-file and item impact, `relearn` skill, coverage report, dashboards |
| Excluded | Automatic `affected` verdicts |
| Depends on | Go decision, Phases 4 and 5 |
| Tasks | BL-57 to BL-62 |
| Acceptance | 3 real releases processed; ≤ 20% "not relevant"; targets on a new holdout |
| Tests | E2E-14 to 17 on real data, 44 |
| Risks | Alert fatigue; missing changelogs |
| Done | One month of use |

### Phase 8 — Projects
| | |
|---|---|
| Objective | Connect change and competence to real projects |
| Scope | Lock readers for Python and npm, project pages, decisions to reconsider |
| Excluded | Code analysis, running project code |
| Depends on | Phase 7 |
| Tasks | BL-63 to BL-66 |
| Acceptance | Correct applicability for 3 real projects; no write in a project folder |
| Tests | E2E-19, 20 |
| Risks | Unused packages cause noise |
| Done | Complete personal Architecture 4 |

### Phase 9 — Effectiveness trials
| | |
|---|---|
| Objective | Learn if the interventions work for this person |
| Scope | Matched-pair assignment, blind grading, report, comparison with B7 and B5 |
| Excluded | Statistical personalization until data supports it |
| Depends on | Months of Phase 5 and 7 data |
| Tasks | BL-67, BL-68 |
| Acceptance | A report with raw data, also if the result is negative |
| Tests | E2E-45 |
| Risks | Too few topics |
| Done | Decision to keep, change or remove targeted relearning |

## 3. Feature status

| Status | Features |
|---|---|
| Necessary | Revisions, transaction, quote check, ingest, query, lint, attempts, policy, backup |
| Optional | Unattended synthesis, project module. Vectors and Docling were closed and not built |
| Experimental | Tracked claims, change interpretation, relearning, cross-domain misconceptions |
| Deferred | Notion, RSS, Whisper, vision, Playwright, batch tagging, EPUB, fitted FSRS, personalization |
| Not planned | Hosted service, multiple users, mobile application, graph database |

## 4. Standing rules

- Each phase leaves a working system.
- E2E-47 (operating modes) runs in every phase for the modes that exist. E2E-46 (publishing) applies only if publishing is built.
- Some scenario steps are marked "from Phase N". They are not part of an earlier acceptance.
- No phase starts before the previous acceptance result is written.
- If a phase passes its upper estimate by 50%, reduce its scope.
