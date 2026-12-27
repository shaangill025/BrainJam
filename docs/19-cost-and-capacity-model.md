# 19 — Cost and Capacity Model

Labels: **M** measured in a spike, **C** calculated from a measurement or a listed price, **A** assumption, **T** target.

## 1. Units

These numbers differ and must not be mixed:

bookmarks → resolved documents → revisions → chunks → wiki pages → tracked claims → competencies

| Assumption (A) | Value |
|---|---|
| Links per bookmark that resolve to a new document | 0.8 |
| Chunks per post / average linked document | 1 / 10 |
| Revisions per monitored document per year | 4 |
| Share of bulk documents that get synthesis | 3–5% |
| Wiki pages per synthesized source | 0.5 new, 3 updated |
| Tracked claims per page | 0–5 |

Phase 3 replaces the first two with counts from the real export.

## 2. Capacity

Index size is 3.3 kB per chunk for FTS and vectors (M, S2). Chunk text adds about 1.5 kB (A). Scan time is linear from the 200k result (C).

| Corpus | Chunks (A) | Index size (C) | Vector scan p50 (C) | FTS p50 (C) | Original files (A) |
|---|---|---|---|---|---|
| 100 documents | 900 | 5 MB | 1 ms | < 1 ms | 0.1 GB |
| 1,000 documents | 8,000 | 40 MB | 5 ms | < 1 ms | 1 GB |
| 5,000 bookmarks, 9,000 documents | 45,000 | 220 MB | 30 ms | 2 ms | 4–8 GB |
| 10,000 documents | 80,000 | 390 MB | 53 ms | 3 ms | 10 GB |
| 100,000 documents | 800,000 | 3.9 GB | 530 ms | 29 ms | 100 GB |

**Conclusion.** SQLite is sufficient to 10,000 documents. At 100,000 documents, lexical search still works, and exact vector scan does not meet its target. Options at that time: filter first, binary quantization with rescoring, or another provider. Do not build for this now.

The vault has a different limit. Obsidian and Git with 100,000 small files are not tested. The option to keep `raw/` outside Git exists for this case.

`state.sqlite` stays small: 10,000 attempts with answers use about 20 MB (A).

## 3. Time

| Work | Estimate | Basis |
|---|---|---|
| Fetch 4,000 links | 1–3 h | A: 1 request per second per host, several hosts in parallel, slow and dead links |
| Extract 4,000 pages | 10–30 min | A |
| Insert 50,000 chunks with FTS and given vectors | 7 s | M |
| Compute 50,000 embeddings on an M1 CPU | **Not measured** | Phase 4 must measure it. The user must approve the model download. |
| Daily refresh of 50 documents | 1–2 min | A |
| Attended ingest of one source | 3–10 min | A, with user discussion |

## 4. Model prices

USD per million tokens, input / output, read on 2026-12-23. Sources in [R3](research/R3-technical-verification.md).

| Tier | Example | Input | Output |
|---|---|---|---|
| Small | Claude Haiku 5.5 (prompts up to 100k tokens) | 0.10 | 0.50 |
| Middle | Claude Sonnet 5.6 | 2 | 10 |
| Frontier | Claude Opus 5.6 | 4 | 20 |

A subscription to a host agent changes the cost per token but uses its limits.

## 5. Cost per operation (C, from assumed token counts)

| Operation | Tokens in / out (A) | Small | Frontier |
|---|---|---|---|
| Archive and index one document | 0 | $0 | $0 |
| Classify one document (deferred feature) | 3k / 0.3k | $0.0005 | – |
| Synthesize one source into the wiki | 40k / 4k | – | $0.24 |
| Answer from the wiki | 15k / 1k | $0.002 | $0.08 |
| Semantic lint, 50 pages | 100k / 5k | – | $0.50 |
| Interpret one change candidate | 1.5k / 0.2k | $0.0003 | $0.01 |
| 45-minute Socratic session | 60k / 8k | – | $0.40 |
| Change interpretation for one release, 10 candidates | 15k / 2k | $0.003 | $0.10 |

Agent sessions send their context again at each turn. Without prompt caching, the real input can be several times higher. Measure this in Phase 1.

## 6. Scenarios

| Scenario | Calculation | Cost |
|---|---|---|
| Import 5,000 bookmarks, index only | No model | **$0** |
| Same, classify all 9,000 documents on a small model | 9,000 × $0.00045 | $4 |
| Same, synthesize 300 selected sources | 300 × $0.24 | $72 |
| Same, synthesize all 9,000 | 9,000 × $0.24 | **$2,160**. The reason for selective synthesis. |
| One month: 40 sources, 100 questions, 4 lints, 12 sessions, 5 releases | 9.6 + 8 + 2 + 4.8 + 0.5 | about $25 |

Synthesis dominates. Change detection is almost free. Its real cost is the user's attention.

## 7. Cost controls

- Hash and ETag checks before extraction. Section comparison before a model call.
- No model call for a candidate-free change.
- `max_cost_usd` for each unattended run and `max_cost_usd_month` for each month. `brain` estimates the cost at each call and stops at the limit ([12 §3](12-knowledge-compilation-and-maintenance.md#3-batch-synthesis)).
- Wiki pages are the cache for synthesis.
- Batch prices are half of normal prices at both checked vendors. Use them for unattended synthesis.
- `brain status --cost` shows cost by operation.

## 8. Machine limits

The reference machine has 8 GB of memory. Do not run a local LLM, Docling models and Whisper at the same time. Local models large enough for reliable synthesis are not realistic on this machine. Private documents therefore stay unsynthesized, unless the user approves a hosted provider.
