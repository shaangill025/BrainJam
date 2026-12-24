# R3: Technical verification

All items were checked on 2026-12-23. "v0.4" means `local_first_knowledge_engine_llm_wiki_spec_v0_4.md`. Experiments are labelled. Nothing was installed.

## Summary

- The Notion claims in v0.4 are correct, including the version, `markdown_version`, async writes and mention syntax.
- One locked decision rests on a false claim. ADR-04 says hooks "survive vault clones via `core.hooksPath`". The hook file is cloned; the setting that enables it is not. A fresh clone enforces nothing, silently.
- The v0.4 random delimiters stop delimiter spoofing. They do not stop prompt injection. Capability limits must do that work.
- PyMuPDF and pymupdf4llm are AGPL or commercial. That is a real blocker for a closed-source product. pypdfium2, pypdf and Docling are permissive.
- `sqlite-vec` is usable but pre-1.0. The last commit was in May 2026. The ANN indexes exist only in alpha releases. Brute force looks fine at 50k vectors, marginal at 100k-200k, and is likely to miss the v0.4 latency target at 500k.
- `bge-small-en-v1.5` still works but should not be "locked". A newer 384-dim Apache-2.0 model scores the same on short retrieval and much higher on long documents.
- MCP changed a lot in revision 2026-07-28. The Python SDK is now v2, and `FastMCP` was renamed `MCPServer`. Old v1 examples are out of date.
- Claude Code now reads `AGENTS.md` natively, but only if no project `CLAUDE.md` exists.
- xarchive exists and is MIT, but it calls X's private GraphQL API. X's terms prohibit that without consent.

## v0.4 claim check

| # | Claim | Verdict | Evidence | Consequence |
|---|---|---|---|---|
| C1 | `Notion-Version: 2026-12-01` exists; v2 markdown is the default and v1 fails | Confirmed | [Upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2026-12-01.md), [migration guide](https://developers.notion.com/guides/data-apis/migrate-to-notion-flavored-markdown.md) | Keep the pin. The error is documented: `400 validation_error`. |
| C2 | `PATCH /v1/pages/:id/markdown` with `replace_content` and `allow_async` | Confirmed | [Endpoint reference](https://developers.notion.com/reference/update-page-markdown.md) | Async returns `202` and an `async_task`. Deleting child pages needs `allow_deleting_content`; leave it off. |
| C3 | `<mention url="...">Label</mention>` | Confirmed | [Format reference](https://developers.notion.com/guides/data-apis/notion-flavored-markdown.md) | Safe to use. |
| C4 | Inline images are rejected in v2 | Confirmed | [Migration guide](https://developers.notion.com/guides/data-apis/migrate-to-notion-flavored-markdown.md) | Put images in their own block. Also log `warnings`. |
| C5 | ADR-04: hook enforcement survives clones via `core.hooksPath` | **False** | Experiment E1; [git-config](https://git-scm.com/docs/git-config) | Add a setup step, a `doctor` check and a check that does not depend on hooks. |
| C6 | The pre-commit hook "blocks" unverified citations | Partly | [githooks](https://git-scm.com/docs/githooks): `--no-verify` bypasses it | It is a convenience check, not a guarantee. |
| C7 | Random delimiters isolate untrusted text | Partly | [arXiv 2510.09023](https://arxiv.org/html/2510.09023v1) | Keep them as a minor layer. Do not count them as a control. |
| C8 | `chunk_id IN (...)` pre-filters KNN | Confirmed in source; not benchmarked | [Architecture](https://github.com/asg017/sqlite-vec/blob/main/ARCHITECTURE.md), [v0.1.9 source](https://raw.githubusercontent.com/asg017/sqlite-vec/v0.1.9/sqlite-vec.c) | Only one `IN` is allowed per query. The KNN docs page omits it, so cover it with an E2E test. |
| C9 | macOS system Python cannot load extensions | Confirmed | [Python guide](https://github.com/asg017/sqlite-vec/blob/main/site/using/python.md); experiment E2 | Fail early in a `doctor` command. |
| C10 | `uv`-managed Python can load `sqlite-vec` | Partly: the build flag is present; not run here | [Build script](https://github.com/astral-sh/python-build-standalone/blob/main/cpython-unix/build-cpython.sh) | Keep the Phase 0 check. `uv` was not found on this machine. |
| C11 | Search p50 < 50 ms, p95 < 100 ms | Unverifiable; plausible to about 100k chunks | R3-02, R3-03 | State a corpus size with every latency target. |
| C12 | bge-small: 384 dims, truncates at 512 tokens, short-query prefix | Confirmed | [Model card](https://huggingface.co/BAAI/bge-small-en-v1.5) | The card says omitting the prefix costs little. A/B test it. |
| C13 | RRF with k=60 | Confirmed as a default, not an optimum | [Cormack 2009](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf) | Make k and weights configurable. |
| C14 | xarchive has Quick update and Full refresh, with the tab kept open | Confirmed | [README](https://github.com/sytelus/xarchive) | See R3-10 for the terms risk. |
| C15 | `extractor_version: "pymupdf4llm-0.2"` | Outdated | [PyPI](https://pypi.org/pypi/pymupdf4llm/json): 2.3 | Record the real package version at run time. |
| C16 | Tagging costs "pennies / 100 docs" | Confirmed by calculation | [Claude pricing](https://platform.claude.com/docs/en/about-claude/pricing) | About $0.05 per 100 docs. |

**E1 (isolated temporary repo, Git 2.56.0).** The origin had a tracked `.githooks/pre-commit` that always fails, and `core.hooksPath` set. The commit in the origin was blocked. After `git clone`, `core.hooksPath` was empty and the commit succeeded with no warning.

**E2 (this Mac, an Apple M1 with 8 GB RAM).** `/usr/bin/python3` 3.9.6 lacks `enable_load_extension`. Homebrew Python 3.13.13 (SQLite 3.53.4) has it. `sqlite-vec` itself was not loaded.

## Findings

| ID | Finding | Source | Confidence |
|---|---|---|---|
| R3-01 | sqlite-vec stable is 0.1.9 (2026-03-31). The latest alpha is 0.1.10-alpha.4 (2026-05-18), which is also the last commit. DiskANN, IVF and rescore indexes are alpha only; IVF is "not enabled". The ANN tracking issue is still open. | [Releases](https://github.com/asg017/sqlite-vec/releases), [issue 25](https://github.com/asg017/sqlite-vec/issues/25) | High |
| R3-02 | 100k x 384 float32 took 67.84 ms per full scan on an M1 Pro. The author is a competitor. | [Bambini](https://marcobambini.substack.com/p/the-state-of-vector-search-in-sqlite) | Medium |
| R3-03 | The sqlite-vec author's 2024 tests on an 8 GB M1 mini: 100k vectors at up to 1024 dims stayed under 75 ms. At 1M, even 192 dims took 192 ms. **Our linear estimate** for 384 dims: 50k about 35 ms, 500k about 200-340 ms. | [v0.1.0 post](https://alexgarcia.xyz/blog/2024/sqlite-vec-stable-release/index.html) | Medium; estimate is low |
| R3-04 | `vec0` supports up to 16 metadata columns, 4 partition keys and 16 auxiliary columns. Documented metadata filters are `=`, `!=`, `<`, `<=`, `>`, `>=`. `LIKE` and `IS NULL` do not work. Partitions should hold hundreds of vectors each. | [vec0 docs](https://github.com/asg017/sqlite-vec/blob/main/site/features/vec0.md) | High |
| R3-05 | SQLite's own site now hosts Vec1, an ANN extension, at version 0.8. It uses IVF with product quantization. Partition keys are still on its roadmap. You compile it yourself. | [Vec1](https://sqlite.org/vec1.html) | High; too young to adopt |
| R3-06 | Artifex says you cannot deploy the open-source build in a server application without disclosing your full source to its users. Otherwise a commercial licence is needed. | [Artifex licensing](https://artifex.com/licensing) | High on the vendor's position; not legal advice |
| R3-07 | pymupdf4llm 2.3 now depends on `pymupdf_layout`. Neither package declares a licence in its PyPI metadata. | [pymupdf4llm](https://pypi.org/pypi/pymupdf4llm/json), [pymupdf-layout](https://pypi.org/pypi/pymupdf-layout/json) | High |
| R3-08 | Trafilatura is Apache-2.0. Versions before 1.8.0 were GPLv3+. | [README](https://github.com/adbar/trafilatura) | High |
| R3-09 | yt-dlp now needs `yt-dlp-ejs` and a JavaScript runtime such as Deno for full YouTube support. youtube-transcript-api warns of IP blocks, mostly for cloud IPs or heavy use. | [yt-dlp](https://github.com/yt-dlp/yt-dlp), [transcript API](https://github.com/jdepoix/youtube-transcript-api) | High |
| R3-10 | xarchive exports JSON (schema v2): text, author, media URLs, metrics, quoted posts and folders. It does not save media files. It replays session credentials against a private API. X's terms ban scraping "in any form" without written consent. | [README](https://github.com/sytelus/xarchive), [format](https://github.com/sytelus/xarchive/blob/main/docs/incremental-archives.md), [X terms](https://x.com/en/tos) | High on facts; legal effect not assessed |
| R3-11 | `granite-embedding-small-english-r2`: 47M params, 384 dims, 8192 tokens, Apache-2.0. IBM reports MTEB-v2 retrieval 53.9, equal to bge-small, and LongEmbed 61.9 against 32.1. The repo lists no ONNX file. | [Model card](https://huggingface.co/ibm-granite/granite-embedding-small-english-r2) | Medium; vendor numbers |
| R3-12 | `granite-embedding-97m-multilingual-r2`: 384 dims, 32k tokens, Apache-2.0, ships ONNX. | [Model card](https://huggingface.co/ibm-granite/granite-embedding-97m-multilingual-r2) | High |
| R3-13 | EmbeddingGemma-300m: 768 dims, 2048 tokens, Gemma licence with gated access. Qwen3-Embedding-0.6B: up to 1024 dims, 32k tokens, Apache-2.0. | [Gemma](https://huggingface.co/google/embeddinggemma-300m), [Qwen](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) | High |
| R3-14 | FastEmbed runs ONNX models on CPU. It lists bge-small at 0.067 GB. It does not list Granite, but supports custom models. | [Model list](https://github.com/qdrant/fastembed/blob/main/fastembed/text/onnx_embedding.py), [README](https://github.com/qdrant/fastembed) | High |
| R3-15 | The current MCP revision is 2026-07-28. It is stateless: no `initialize` handshake and no sessions. Servers must implement `server/discover`. Roots, Sampling and Logging are deprecated. | [Changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog.md) | High |
| R3-16 | Tools support `outputSchema` and `structuredContent`. Annotation defaults are pessimistic: `readOnlyHint` false, `destructiveHint` true, `openWorldHint` true. Clients must treat annotations as untrusted unless the server is trusted. | [Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools.md), [schema](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/schema/2026-07-28/schema.ts) | High |
| R3-17 | Servers must validate inputs, control access, rate limit and sanitize outputs. Local servers should prefer `stdio`. Clients should sandbox them. | [Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools.md), [security guide](https://modelcontextprotocol.io/docs/tutorials/security/security_best_practices.md) | High |
| R3-18 | Claude Code 2.1.277+ reads `AGENTS.md` directly if there is no `CLAUDE.md` or `CLAUDE.local.md` in the working directory or above. Otherwise import it with `@AGENTS.md`. | [Memory docs](https://code.claude.com/docs/en/memory.md) | High |
| R3-19 | Agent Skills is an open spec. `SKILL.md` needs `name` (max 64 characters, matching the folder) and `description` (max 1024). Keep the file under 500 lines. `allowed-tools` is experimental. | [Specification](https://agentskills.io/specification.md) | High |
| R3-20 | If `If-None-Match` is sent, servers must ignore `If-Modified-Since`. `Last-Modified` is implicitly a weak validator. | [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.txt) | High |
| R3-21 | **Experiment E3.** Of 8 documentation URLs, 3 sent an ETag, and all 3 returned `304`. The other 5 sent none, including Notion, MCP, Claude Code and uv docs. `If-Modified-Since` was not tested. | Direct requests | High; small sample |
| R3-22 | Google uses `lastmod` only if it is verifiably accurate. **Experiment E4:** all 84 URLs in uv's sitemap share one date, which suggests a build stamp. | [Google](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap), [uv sitemap](https://docs.astral.sh/uv/sitemap.xml) | High |
| R3-23 | llms.txt is a proposal that also asks sites for `.md` page versions. Notion, MCP, Claude Code and Agent Skills docs all served `.md` pages here. | [llmstxt.org](https://llmstxt.org/) | High |
| R3-24 | RRF set k=60 in a pilot and found the choice "not critical". A later study found RRF sensitive to its parameters, and a tuned convex combination beat it with few training examples. | [Cormack](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf), [Bruch](https://arxiv.org/abs/2210.11934) | High |
| R3-25 | BEIR found BM25 a robust baseline; dense models often underperformed. Elastic reports RRF at +18% average nDCG@10 over BM25, using its own sparse model. | [BEIR](https://arxiv.org/abs/2104.08663), [Elastic](https://www.elastic.co/search-labs/blog/improving-information-retrieval-elastic-stack-hybrid) | Medium; vendor test |
| R3-26 | Contextual retrieval cut top-20 failures from 5.7% to 2.9%, and to 1.9% with reranking. Below 200k tokens, Anthropic suggests skipping retrieval. | [Anthropic](https://www.anthropic.com/research/contextual-retrieval) | Medium; vendor test |
| R3-27 | Zep/Graphiti stores four timestamps per fact: created, expired, valid and invalid. An LLM detects contradictions. The old fact is closed, not deleted. | [Zep paper](https://arxiv.org/html/2501.13956v1) | High on design |
| R3-28 | Finding stale docs with an LLM is weak on recall. In one plain-Markdown repo, a single audit found about 50% of known drift, with at least 93% of findings correct. | [arXiv 2610.32578](https://arxiv.org/abs/2610.32578) | Medium; one repo |
| R3-29 | DocPrism reached 0.63 precision on code and docs. Standard prompting flagged 98% of pairs. A README-update tool found half of the needed updates at 28% user-facing accuracy. | [DocPrism](https://arxiv.org/abs/2511.00215), [README study](https://arxiv.org/abs/2603.00489) | Medium |
| R3-30 | Grounding checkers top out near 79.5% on LLM-AggreFact. Bespoke-MiniCheck-7B scores 77.4; MiniCheck-Flan-T5-L (0.8B) scores 75.0. | [Leaderboard](https://llm-aggrefact.github.io/) | High |
| R3-31 | FActScore's estimator has under 2% error on the aggregate score, for biographies. That is not per-claim accuracy. Splitting claims adds noise and can hurt when evidence is not aligned to each sub-claim. | [FActScore](https://arxiv.org/abs/2305.14251), [Decomposition](https://arxiv.org/abs/2411.02400), [Alignment](https://arxiv.org/abs/2602.10380) | High |
| R3-32 | Adaptive attacks beat Spotlighting (delimiters) and prompt sandwiching with over 95% success. Static tests had shown rates as low as 1%. | [arXiv 2510.09023](https://arxiv.org/html/2510.09023v1) | High |
| R3-33 | CaMeL separates control flow from untrusted data. It solved 77% of AgentDojo tasks with provable security, against 84% undefended. Other patterns include Dual LLM, plan-then-execute and context minimization. | [CaMeL](https://arxiv.org/abs/2503.18813), [Patterns](https://arxiv.org/html/2506.08837v3) | High |
| R3-34 | The "lethal trifecta" is private data, untrusted content and external communication in one agent. This system has the first two by design. | [Willison](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/) | High |
| R3-35 | Obsidian Git uses native Git on desktop and isomorphic-git on mobile, where it is "very unstable". Its desktop code allows a custom hooks path. A 2025 report said hooks were skipped; the reporter closed it the same day without explanation. | [README](https://github.com/Vinzent03/obsidian-git), [source](https://github.com/Vinzent03/obsidian-git/blob/master/src/gitManager/simpleGit.ts), [issue 929](https://github.com/Vinzent03/obsidian-git/issues/929) | Medium; needs a test |
| R3-36 | Obsidian's properties view does not support nested properties. Property names must be unique, Markdown is not rendered, and wikilinks must be quoted. | [Obsidian help](https://github.com/obsidianmd/obsidian-help/blob/master/en/Editing%20and%20formatting/Properties.md) | High |

## Dependencies

Versions and dates come from each package's PyPI JSON page.

| Package | Version | Licence | Last release | Risk |
|---|---|---|---|---|
| sqlite-vec | 0.1.9 | MIT or Apache-2.0 | 2026-03-31 | **Medium-high**: pre-1.0, quiet since May |
| PyMuPDF | 2.3 | AGPL-3.0 or commercial | 2026-12-18 | **High if commercial** |
| pymupdf4llm | 2.3 | Not declared on PyPI; depends on PyMuPDF | 2026-12-18 | **High if commercial** |
| pypdfium2 | 5.16.0 | BSD-3-Clause, Apache-2.0, plus bundled licences | 2026-12-21 | Low; no Markdown layout |
| pypdf | 7.4.2 | BSD-3-Clause | 2026-12-19 | Low |
| docling | 2.159.2 | MIT code; models licensed separately | 2026-12-23 | Medium: heavy, fast-moving |
| trafilatura | 2.4.0 | Apache-2.0 | 2026-11-23 | Low |
| readability-lxml | 0.9 | Apache-2.0 | 2026-08-27 | Low; fallback only |
| yt-dlp | 2026.12.12 | Unlicense | 2026-12-13 | Medium: breaks when YouTube changes |
| youtube-transcript-api | 1.2.6 | MIT | 2026-12-03 | Medium: IP blocks |
| faster-whisper | 1.2.1 | MIT | 2025-10-31 | Low-medium: 14 months since release |
| fastembed | 0.10.0 | Apache-2.0 | 2026-12-14 | Low |
| onnxruntime | 1.32.0 | MIT | 2026-11-13 | Low |
| mcp | 2.4.1 | MIT | 2026-12-23 | Medium: recent v2 break |
| graphiti-core | 1.0.1 | Apache-2.0 | 2026-12-17 | Reference only |
| minicheck | 0.4.0 | MIT on PyPI; Apache-2.0 on GitHub | 2026-07-30 | Low; licence labels differ |
| xarchive (extension) | Last commit 2026-09-05 | MIT | No GitHub release | **High**: private API and X terms |

## Cost model inputs

Prices are USD per million tokens. Batch is 50% off for both vendors.

| Tier | Model | Input | Cache read | Output |
|---|---|---|---|---|
| Small | Claude Haiku 5.5 (prompts up to 100k tokens) | 0.10 | 0.01 | 0.50 |
| Small | gpt-6-luna | 0.10 | 0.01 | 0.50 |
| Mid | Claude Sonnet 5.6 | 2 | 0.10 | 10 |
| Frontier | Claude Opus 5.6 | 4 | 0.20 | 20 |
| Frontier | Claude Fable 5.2 | 8 | 0.20 | 40 |
| Frontier | gpt-6.3-astra | 8 | 0.40 | 40 |

Sources: [Claude](https://platform.claude.com/docs/en/about-claude/pricing), [OpenAI](https://developers.openai.com/api/docs/pricing). Haiku 5.5 costs five times more once a prompt passes 100k tokens. Google's Gemini 3.8 Flash price doubles on 2027-01-01, from 0.75/3.75 to 1.50/7.50 ([Gemini](https://aistudio.google.com/docs/pricing)).

Our estimates, with assumed token counts and no caching:

- Tag one document (3k in, 300 out) on Haiku 5.5: $0.00045.
- Compile one wiki page (40k in, 4k out): $0.24 on Opus 5.6, or $0.48 on Fable 5.2.
- A month of 300 documents and 40 compiles, using Haiku 5.5 and Opus 5.6: about $9.74. Compilation is almost all of it.

## Recommendations

1. Replace ADR-04's clone claim. Add a setup command that sets `core.hooksPath`, a `doctor` check, and verification inside the publish and compile commands.
2. Put PDF extraction behind one interface. Default to pypdfium2 or Docling. Offer PyMuPDF only as an optional install until licensing is settled.
3. Keep `sqlite-vec` 0.1.9, pinned, behind a small vector interface. Store embeddings so the index can be rebuilt. Do not use the alpha ANN indexes.
4. Benchmark at 50k, 100k, 250k and 500k on the 8 GB M1. Test binary quantization with rescoring before looking at another engine.
5. Unlock ADR-03. Record model, dims and prefix per index. Compare bge-small with the two Granite R2 models on your own queries.
6. Build on MCP SDK v2 and revision 2026-07-28 over `stdio`. Set annotations explicitly and return `structuredContent` with source IDs.
7. Treat all ingested text as hostile. The agent that reads it must have no network, shell or write tools. Route writes through validated proposals that a person approves.
8. Detect change by content hash first. Use ETags when present. Treat `lastmod` as a hint only. Prefer `.md` pages when they exist.
9. Store four times per claim: valid from, valid to, recorded and superseded. Never delete old claims.
10. Use deterministic source-to-claim links to find affected pages. Use an LLM only to rank or explain. Show "possibly stale", never "verified current".
11. Ship BM25 plus vectors with RRF k=60 as a baseline. Tune weights only after you have labelled queries.
12. Keep one `AGENTS.md`, plus a one-line `CLAUDE.md` containing `@AGENTS.md`. Make xarchive an optional import, not a core dependency.

## Access limits

- No `sqlite-vec` benchmark was run, because nothing could be installed. No independent 500k x 384 result was found.
- `uv` was not on PATH, in Homebrew or in `~/.cargo/bin`, so C10 rests on build flags.
- The ACM page for RRF returned 403. The author's PDF was read instead.
- Several papers were read as abstracts only: BEIR, Bruch, FActScore, CaMeL, both decomposition papers, DocPrism, the README study and 2610.32578.
- The Vec1 user manual was not reached. Its licence was not confirmed.
- Whether Obsidian Git runs a `core.hooksPath` hook was not tested.
- The Gemini page was only partly read. Only the prices quoted above were used.
- Licence notes are engineering observations, not legal advice.
