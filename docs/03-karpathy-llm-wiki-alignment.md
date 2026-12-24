# 03 — Karpathy LLM Wiki Alignment

Source: [gist 442a6bf5](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f), read in full on 2026-12-23. The gist calls itself an idea file. It says that everything in it is optional and modular.

## 1. What the source states

| Principle | Statement in the source (paraphrased) |
|---|---|
| Accumulation | Knowledge is compiled once and kept current. It is not derived again for each question. |
| Three layers | Immutable raw sources, a wiki that the LLM writes, and a schema that people and the LLM improve together. |
| Three operations | Ingest, query, lint. |
| Breadth of an update | One source can touch 10–15 pages. |
| Feedback | Good answers go back into the wiki. |
| Navigation | The LLM reads `index.md` first. This works at about 100 sources and hundreds of pages. |
| Search | Optional, when the wiki outgrows the index. |
| Human role | Select sources, direct the analysis, ask questions. |
| Supervision | The author prefers one source at a time. Batch work is allowed. |

## 2. Alignment of v0.5 choices

| Choice | Class | Reason |
|---|---|---|
| Three layers in the vault | Directly aligned | `raw/`, `wiki/`, `SCHEMA.md` |
| Agent writes wiki pages directly in Markdown | Directly aligned | Pages are not rendered from a database |
| Index-first query | Directly aligned | Search is a fallback. See [11](11-ingestion-and-retrieval.md). |
| Query promotion | Directly aligned | Restores what v0.4 lost |
| `log.md` with parseable prefixes | Directly aligned | Same prefix format |
| Git history | Directly aligned | |
| Obsidian as the reading tool | Directly aligned | |
| FTS5 and optional vectors | Compatible implementation choice | The source suggests a search tool as the wiki grows |
| SQLite for jobs and learner records | Compatible implementation choice | It holds no synthesized knowledge |
| Commit gate that checks structure and quotes | Intentional extension | Adds integrity. It does not judge the synthesis. |
| Source revisions | Intentional extension | The source calls raw immutable but does not describe refresh |
| Tracked claims | Intentional extension, **risk of rigidity** | Limited to volatile or tested statements |
| Learn, Assess, Relearn | Intentional extension | The source is about knowledge, not the learner |
| Project dependency links | Intentional extension | Optional module |

## 3. Investigated conflicts

| Topic | v0.4 position | Conflict? | v0.5 resolution |
|---|---|---|---|
| SQLite as truth | All state in SQLite, including topics and summaries | Partial | Synthesis lives only in Markdown. SQLite holds operations, evidence identity and learner state. |
| Markdown as generated output | Wiki "compiled" from topics | **Yes** | The page is the source. The registry is parsed from it. |
| Retrieval first | "Index Is Primary; Wiki Is Earned" | **Yes, the central conflict** | Reversed. The agent reads the wiki first. |
| Earned thresholds | `N` documents before a page exists | **Yes** | Threshold is a hint for low-value bulk sources only. An existing page is always updated. |
| Chunk reasoning | Agent receives chunks | Partial | Agents receive whole pages. Chunks only locate pages and evidence. |
| Query feedback | Absent | **Yes** | Added with promotion rules |
| Graph modelling | None | No | Links stay in Markdown. No graph database. |
| Rigid claims | Not present in v0.4. Requested in the brief. | Potential | Prose stays free. Only tracked claims have IDs. |
| Strict citations | Every factual claim needs a verified quote, and the hook blocks | **Yes, in part** | Only declared citations are checked. Missing citations are a warning except on tracked `sourced` claims. |
| Automated ingest | Batch by default | Partial | Attended ingest is the default for synthesis. Batch archives and indexes. |
| Agent autonomy | Agent writes, hook blocks | No | Same, with an explicit transaction |
| Instruction files | `SCHEMA.md` plus skill files with copies of paths and rules | **Yes** | `SCHEMA.md` is canonical. Others point to it. |
| Infrastructure | Queue, vectors, MCP before the wiki exists | **Yes** | Wiki first. Vectors and batch queue come later. |

## 4. How knowledge accumulates

| Activity | What stays in the system |
|---|---|
| Ingest | New or improved pages, new evidence |
| Research | Promoted comparisons, open questions, hypotheses |
| Learning | Better explanations and examples in the wiki after evidence checks. Attempts and misconceptions in the learner store. |
| Practical work | Experiment and debugging results as `experiment` or `observation` pages |
| Maintenance | Resolved contradictions, superseded statements with history |

## 5. Additions and their measurable value

Each addition must beat the minimal wiki on a stated measure. If it does not, remove it.

| Addition | Measure | Removal rule |
|---|---|---|
| Quote verification | Unsupported factual claim rate | No reduction on the fixture set |
| Lexical search | Page Recall@5 against index-only navigation | Gain below 5 points at the real corpus size |
| Vectors | Recall@10 against lexical search | Same rule |
| Tracked claims | Precision and recall of affected competencies | No better than section-level flags |
| Commit gate | Broken links, broken quotes, lost human lines | No event caught in 3 months |
| Relearn | Delayed correct performance per minute | No better than full review |

**Position:** the minimal LLM Wiki is a complete product. Phase 1 delivers it. Each later module must leave it usable on its own.
