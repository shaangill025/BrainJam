# 00 — Executive Summary

Date: 2026-12-23. Status: design complete, implementation not started. Selected destination: **Architecture 4**, a modular LLM Wiki with adaptive learning and continuous competency intelligence.

## Main conclusions

1. **Build a small wiki first.** It is useful alone and is the basis for everything else.
2. **Reverse one rule of v0.4.** The wiki is the primary store. The index helps.
3. **Do not reuse the crawler as it is.** Tests reproduced 11 defects, including lost code indentation, overwritten files and saved 404 pages.
4. **The first differentiation claim is false.** Three open-source tools already react to file changes with new quizzes. A narrower claim is still open. It needs a test.
5. **Test that claim in Phase 2,** before large infrastructure. If it fails, the wiki and the tutor stay valuable.

## Seven different things

| Capability | Question it answers | Module |
|---|---|---|
| Knowledge acquisition | What did we capture? | `acquire` |
| Knowledge accumulation | What do we now understand from it? | `wiki` |
| Research | What does the evidence say about this question? | `retrieve`, `kb-query` |
| Adaptive learning | What should I study next, and how? | `tutor`, `learner` |
| Demonstrated competence | What did I show without help? | `learner` policy |
| Competency maintenance | Is what I showed still valid? | `currency` |
| Infrastructure | Is it safe, stored and repeatable? | `core` |

A captured document is not knowledge. A wiki page is not competence. A completed session is not mastery.

## Answers

**1. What do we already have?** A v0.4 specification with no code. One tested but defective crawler with an extraction workflow. Two prompt-based tutoring skills. A method description from Karpathy. See [01](01-existing-artifact-audit.md).

**2. What should be preserved?** Karpathy's three layers and three operations. From v0.4: stable identity, exact quote checks, rank fusion, separate code and vault repositories. From Socratic Research: dialogue rules, 0–5 levels, misconception records.

**3. What can be reused?** Crawler scope rules, the link classifier, arXiv and GitHub fetchers. Socratic probing patterns. Quiz rules, exercise types and onboarding steps from Tutor Skills, with its MIT notice.

**4. What should be consolidated?** Three vault layouts, four note formats, five index formats, two mastery models, three extraction paths. Each responsibility gets one owner. See [02](02-contribution-overlap-duplication.md).

**5. What should be eliminated?** StudyVault as a second vault, mastery fields in concept notes, percent badges, the page-count threshold for updates, merge by equal text, and the embedding lock.

**6. What should be built?** Source revisions, safe wiki transactions, a learner evidence store, change-to-competency impact, and version-aware project links.

**7. Which components work independently?** Acquisition, the plain Markdown wiki, the wiki with an agent, and the tutor with one PDF. Eight operating modes are defined in [08](08-module-boundaries-and-contracts.md).

**8. Which components need shared contracts?** All that exchange evidence, attempts, impact verdicts or session state. Eight versioned contracts exist. Only `currency` combines several modules.

**9. Where does the current design conflict with Karpathy?** v0.4 puts the index before the wiki, compiles pages from a database, delays pages until a document count, and omits query feedback. See [03](03-karpathy-llm-wiki-alignment.md).

**10. How does v0.5 preserve the principles?** Synthesis exists only in Markdown. The agent reads the index and pages first. A source updates existing pages. Useful answers return to the wiki. Git keeps history. The wiki works without the application.

**11. Which capabilities are true extensions?** Revisions, quote-checked claims with version ranges, attributed assessment, delayed checks, and reassessment after source changes.

**12. Which components are state of the art?** None is yet. Retrieval, scheduling and extraction use established methods. The impact chain would be new work if Phase 2 shows useful precision.

**13. Which are commodities?** Wiki generation with citations, hybrid search, quizzes, spaced repetition, Socratic prompts, and stale-page detection.

**14. What are the largest technical risks?** Imprecise change interpretation, an LLM grader that accepts fluent wrong answers, alert fatigue, prompt injection in attended coding agents, and too much infrastructure before use. See [23](23-open-questions-and-risks.md).

**15. Which assumptions need validation?** That claim-level tracing beats section flags and a plain long-context model. That targeted relearning works as well as full review in less time. That assistance labels predict later performance.

**16. What is the strongest differentiation hypothesis?** The system keeps claim-level, attributed evidence of one person's competence across changing sources. It decides whether a change matters, and it targets only what changed. Our search found no product that does this. That is absence of evidence, not proof.

**17. What could be a sustainable moat?** Today, none is proven. Candidates are measured learning results, a labelled set of real source changes, and trust through local operation. Local, exportable data is good for the user and weak as a moat. See [05](05-state-of-the-art-and-competitive-moat.md).

**18. What is the smallest useful MVP?** Phase 1: add a source, keep its revision, update wiki pages with checked quotes, ask questions, undo any change. Estimate: 10–16 focused days.

**19. How can Architecture 4 be validated early?** With a 5.5–9 day experiment on one real and one synthetic library change. It has cosmetic controls, a frozen holdout, five baselines and stop rules. One stop rule applies if a plain long-context model does the job as well. See [20](20-architecture-4-validation-experiment.md).

**20. What should be implemented first?** One ingest skill with a saved file and plain Git, so that you use a real source by day 4. Then the safe fetcher, document identity and revisions, and the wiki transaction. See [22](22-prioritized-engineering-backlog.md).

**21. What can be deferred safely?** Vectors, batch tagging, Notion, audio transcription, image description, browser rendering, graph databases, method personalization and commercial features.

## What the spikes showed

| Finding | Effect on the design |
|---|---|
| Exact vector scan takes 33 ms at 50,000 chunks on this Mac (synthetic vectors) | SQLite is enough. No vector server. |
| Rules find candidates with recall 1.0 and precision 0.62 on 15 claims of one release. A simple changelog rule did as well. | Interpretation is necessary. The sample is too small for a general statement or for a choice of rule. |
| Two important removals appeared only in the changelog | Monitor changelogs, not only pages |
| Documentation of one release contradicted its code | Test before relearning |
| A Git hook setting is lost in a clone, and a hook can be bypassed | The commit command is the gate |

## Effort

| Milestone | Cumulative focused days | Status |
|---|---|---|
| Personally useful MVP (Phase 1) | 10–16 | Estimate |
| Architecture 4 proof of concept (Phase 2) | 15.5–25 | Estimate |
| Integrated learning system (Phase 5) | 36.5–58 | Estimate |
| Complete personal Architecture 4 (Phase 8) | 49.5–80 | Estimate |
| Commercial platform | Not planned | Decide after H1–H6 |

Typical model cost is about $25 a month at the assumed use. Bulk import has no model cost. See [19](19-cost-and-capacity-model.md).

## Next step

Phase 1 has started. Ingest one real source, then build the web fetcher (BL-04).
