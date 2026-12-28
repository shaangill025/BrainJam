# 05 — State of the Art and Competitive Moat

This document gives conclusions. Evidence, URLs and access limits are in [R2](research/R2-competitive-landscape.md) (products), [R1](research/R1-learning-science.md) (learning) and [R3](research/R3-technical-verification.md) (technology).

## 1. Result

**The first form of the differentiation hypothesis is false.** Three MIT-licensed tools already connect a file change to one developer's understanding: Shikhu, Grok-map and Understanding Map (R2-01 to R2-03). Shikhu marks mastered questions as stale when a file changes, asks them first, and removes mastery after a wrong answer. Veeva links document revisions to training impact assessments in regulated industry (R2-05).

A narrower form is still open:

> The system keeps claim-level, attributed evidence of one person's competence across changing sources of any type. It decides whether a change matters, uses past misconceptions to select the recheck, and tests whether targeted relearning improves later independent work.

We found no product with this combination. The search was limited, so this is absence of evidence.

## 2. Commodity, differentiating, unproven

| Capability | Position | Basis |
|---|---|---|
| Sources to linked wiki with citations and lint | Commodity | R2-10 to R2-18 |
| Stale page detection | Commodity | R2-13, R2-35 to R2-37 |
| Local hybrid search | Commodity | R2-11 |
| Socratic tutoring, quizzes, 0–5 maps | Commodity | R2-20 to R2-30 |
| Spaced repetition | Commodity | R2-31 |
| Re-quiz when a code file changes | Exists, early stage | R2-01 to R2-03 |
| Materiality: does the change alter what I must know? | Open problem | Tools use hashes, lines or people |
| Claims across documents, versions and projects | Not found | R2 gaps 1–2 |
| Misconception-aware recheck | Not found | R2 gap 3 |
| Assistance recorded per piece of evidence | Rare, prompt-level | R2-20, R2-25 |
| Proof that targeted relearning beats review | Not found anywhere | R1 "Not established" 1 |

**Which parts of this design are state of the art?** The retrieval, wiki and scheduling parts use established methods. They are not state of the art and do not need to be. The change-impact chain would be new work if it reaches useful precision. That is not yet shown.

## 3. Useful is not the same as defensible

| Lens | Assessment |
|---|---|
| Useful functionality | Strong for one person in fast-moving fields |
| Technical sophistication | Moderate. All parts are known. |
| Difficult engineering | Low false-alarm rate, stable claim identity, trustworthy grading |
| Personal utility | Can be high with no market at all |
| User retention | Evidence history gains value with use |
| Exclusive data | Weak by design. The user owns the data and can export it. |
| Commercial defensibility | Weak today |

Local ownership lowers switching cost and prevents network effects. We accept this for the personal product. Shared packs of public source changes are the only natural network effect, and others can copy them.

**What could create a lasting advantage**

1. Measured evidence that the method improves delayed independent performance.
2. A labelled set of real source changes with their effect on competence.
3. Workflow integration in regulated or security-sensitive teams.
4. Trust: local operation, honest uncertainty, full export.

**Main threat.** Gemini Notebook already syncs sources, makes quizzes and stores progress. Its help page says that outputs do not change after a source update (R2-27). Closing that gap looks like a product decision.

## 4. Distribution

| Option | Judgment |
|---|---|
| Fully open source | **Start here.** Matches the field and builds trust. |
| Open core | Keep possible. Needs permissive dependencies (ADR-0020). |
| Individual commercial app | Weak: free tools and bundled study modes compete |
| Local-first subscription | Possible with monitored change packs and sync |
| Enterprise self-hosted | Defer until precision and learning benefit are shown |
| Managed enterprise | Conflicts with local ownership. Risk of worker surveillance. |

Parts that can ship alone: the acquisition CLI, the wiki transaction tool, the learner evidence store with its policy, and the change-impact tool. The integration is the only distinctive part.

## 5. Tests that can disprove the hypothesis

| ID | Test | The hypothesis fails if |
|---|---|---|
| H1 | Label real revisions. Compare the system with hash-only and plain-LLM baselines. | False alarms are not clearly lower at equal recall |
| H2 | Run Shikhu and the prototype on one changing repository for four weeks | The prototype finds no additional important gap |
| H3 | Randomize matched changed topics to targeted relearning or full review. Test later without help. | No equal-or-better score in less time |
| H4 | Predict delayed performance with and without assistance labels | Labels do not improve the prediction |
| H5 | Give the same tasks to a folder, a coding agent, qmd, Anki and one short skill | Results are equal with little effort |
| H6 | Remove reminders after eight weeks | The user keeps the wiki and ignores the competency layer |

**H2, 2026-12-28:** the rules are compared, and the use for four weeks has not started: [`experiments/shikhu`](../experiments/shikhu/README.md). The two programs look at different changes. H2 is not decided.

H1 runs in Phase 2 ([20](20-architecture-4-validation-experiment.md)). H2, H3 and H5 start after Phase 7.

No commercial requirement from this document enters the v0.5 specification, except the choice of permissive dependencies.
