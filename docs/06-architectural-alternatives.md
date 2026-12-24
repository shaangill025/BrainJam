# 06 — Architectural Alternatives

The ratings are engineering judgments: Low, Medium, High. They are not measurements. Architecture 4 is the selected destination. The comparison decides order and boundaries.

## 1. Comparison

| Criterion | A1 Pure LLM Wiki | A2 RAG and graph | A3 Wiki with learning | A4 Wiki with competency intelligence |
|---|---|---|---|---|
| Implementation complexity | Low | Medium–High | Medium | High |
| Development effort (solo, cumulative, focused days) | 10–16 | 16–25 | 34–54 | 50–80 |
| Maintenance burden | Low | Medium | Medium | Medium–High |
| Reliability | Depends on the model | High for retrieval | Medium–High | Limited by change interpretation |
| Retrieval quality | High while the index fits in context | High at scale | High | High |
| Knowledge accumulation | High | Low | High | High |
| Learning effectiveness | None by design | None | Plausible, must be measured | Hypothesis, must be tested |
| Scalability | Hundreds of pages | 100k documents | Thousands of pages | Same as A3 |
| Extensibility | High | Medium | High | High |
| Component independence | High | Medium | High if contracts hold | High if contracts hold |
| Portability | Highest | Low: value sits in indexes | High | High with exports |
| Operating cost | Agent tokens | Embeddings, small | Agent tokens | A3 plus refresh and interpretation |
| User experience | Simple | Search box | Rich | Rich, with a risk of alert fatigue |
| Commercial potential | Low alone | Low: crowded | Medium: crowded | Unproven |
| Karpathy alignment | Full | Low | High | High with extensions |

**How the effort was calculated.** The values add the phase estimates in [21](21-implementation-roadmap.md). A1 is Phase 1. A2 is Phases 3 and 4, plus 3–5 days for storage and identity from Phase 1. A3 is Phases 1, 3, 4, 5 and 6. A4 is Phases 1 to 8. Calendar time is longer than focused days.

## 2. What the comparison decides

| Question | Decision |
|---|---|
| Implement first | A1 with revisions and safe writes |
| Boundaries to set early | Document and revision identity, page IDs, claim IDs, append-only attempts. These are costly to add later. |
| Infrastructure to defer | Vectors, batch queue, MCP write tools, scheduler |
| Assumptions that need experiments | Impact precision, targeted against full review, grading consistency |
| Components to redesign | HTML extraction, merge rule, mastery storage |
| Currently unnecessary | Graph database, knowledge tracing models, personalization, Notion, vision models |

## 3. Smallest architecture with a credible path to A4

1. A vault with `raw/`, `wiki/`, `SCHEMA.md`, `index.md`, `log.md`.
2. `state.sqlite` with `document`, `revision` and `run`.
3. One fetcher and one HTML and Markdown extractor.
4. `brain wiki begin | check | commit | abort`.
5. The `ingest`, `query` and `lint` skills.

This is A1 with stable identity and revisions. A3 and A4 add tables and skills. They do not change these five parts.

## 4. Rejected structures

| Structure | Reason |
|---|---|
| Wiki pages stored in SQLite and exported | Breaks use without the application |
| One evidence, knowledge, learning and competency graph database | Queries need one to three joins. [S5](18-evaluation-and-benchmarking.md) ran the impact chain in plain SQL. |
| Event-sourced core | Append-only attempts and Git already give history where it matters |
| One service per module | One user, one machine |
| Agent framework inside the application | The host agent already plans and calls tools. An internal framework ties the system to one provider. |
