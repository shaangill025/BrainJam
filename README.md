# Local-First Knowledge, Adaptive Learning and Continuous Competency Intelligence

A design for a personal knowledge system. It keeps a Markdown wiki, teaches from it, records what you can do without help, and finds which of your skills a source change affects.

**Status:** design baseline v0.5, 2026-12-23. Phase 1 of the program has started. It can create a vault and store web pages, PDF files, saved HTML pages, Markdown files and text files as evidence. It checks each quote and link in the wiki before a Git commit. An agent edits the wiki in a run that can be aborted or undone, and it needs your approval to change a line that you wrote. `brain claim list --recheck` shows the tracked statements whose words are no longer in the newest version of a source. `brain search` finds passages in the wiki and the sources. `brain backup` and `brain restore` copy everything and bring it back.

## Start here

| If you want to | Open |
|---|---|
| See the architecture | [architecture-explorer.html](architecture-explorer.html), in a browser. It works offline. |
| Read the conclusions | [Executive summary](docs/00-executive-summary.md) |
| Continue the work, as a person or an agent | [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) |
| Build it | [Specification](docs/07-system-design-spec-v0.5.md), [roadmap](docs/21-implementation-roadmap.md), [backlog](docs/22-prioritized-engineering-backlog.md) |
| See the wiki format | [Sample vault](docs/examples/README.md) |

## Use the program

```bash
uv sync
```

```bash
uv run brain init --vault ../knowledge/vault
```

```bash
uv run brain ingest https://example.org/page
uv run brain import xarchive_export.json --dry-run   # X bookmarks, exported with xarchive
uv run brain crawl https://example.org/guide/ --dry-run   # one part of a site, or a course with --course
uv run brain work --max-minutes 30                    # download the pages that wait
uv run brain refresh                                  # fetch the cited pages again and show what changed
```

`init` refuses a folder that already has files. Then ask your agent to follow [skills/kb-ingest](skills/kb-ingest/SKILL.md) to add a source, [skills/kb-query](skills/kb-query/SKILL.md) to answer a question, [skills/kb-lint](skills/kb-lint/SKILL.md) to look for contradictions in the wiki, or [skills/tutor](skills/tutor/SKILL.md) to teach you a topic, record what you can do and which wrong idea is behind an error, ask again when it is due, or plan a session for the time that you have. [skills/study-material](skills/study-material/SKILL.md) writes a plan for a certification, a study guide or a page of exercises from your sources. [skills/relearn](skills/relearn/SKILL.md) teaches only the difference after a source changed, and checks it. `brain dashboards` writes a page in the vault that shows what needs attention. `brain project add <folder>` reads the lock files of a project, so that `brain change show` can say if a change matters for it. `brain forget` shows what the removal of a source would delete, and removes it only after you confirm in a terminal. Run the end-to-end tests with `uv run pytest`. GitHub runs them for each pull request.

## Documents

| Group | Documents |
|---|---|
| Analysis | [01 Artifact audit](docs/01-existing-artifact-audit.md), [02 Overlap](docs/02-contribution-overlap-duplication.md), [03 Karpathy alignment](docs/03-karpathy-llm-wiki-alignment.md), [04 Gaps](docs/04-gap-analysis.md), [05 State of the art and moat](docs/05-state-of-the-art-and-competitive-moat.md), [06 Alternatives](docs/06-architectural-alternatives.md) |
| Specification | [07 System design v0.5](docs/07-system-design-spec-v0.5.md), [08 Modules](docs/08-module-boundaries-and-contracts.md), [09 Data](docs/09-data-model-and-ownership.md), [10 Vault](docs/10-wiki-schema-and-vault-structure.md), [11 Ingestion and retrieval](docs/11-ingestion-and-retrieval.md), [12 Wiki maintenance](docs/12-knowledge-compilation-and-maintenance.md), [13 Learning](docs/13-learning-and-assessment.md), [14 Competency intelligence](docs/14-continuous-competency-intelligence.md), [15 Time and projects](docs/15-temporal-and-project-relationships.md), [16 Skills and MCP](docs/16-agent-skills-and-mcp-contracts.md), [17 Security](docs/17-security-privacy-and-recovery.md) |
| Evidence and plan | [18 Evaluation](docs/18-evaluation-and-benchmarking.md), [19 Cost and capacity](docs/19-cost-and-capacity-model.md), [20 Validation experiment](docs/20-architecture-4-validation-experiment.md), [21 Roadmap](docs/21-implementation-roadmap.md), [22 Backlog](docs/22-prioritized-engineering-backlog.md), [23 Questions and risks](docs/23-open-questions-and-risks.md), [24 Traceability](docs/24-requirements-traceability.md), [25 Scenarios](docs/25-end-to-end-scenarios.md) |
| Support | [ADRs](docs/adr/README.md), [diagrams](docs/diagrams/README.md), [schemas](docs/schemas/state.sql), research: [R1 learning](docs/research/R1-learning-science.md), [R2 competitors](docs/research/R2-competitive-landscape.md), [R3 technology](docs/research/R3-technical-verification.md) |
| Experiments | [Ten spikes](experiments/README.md) with raw results |

## How to read the claims

- **Measured** values come from a spike and have a result file.
- **Estimates** and **targets** have those labels.
- **Hypotheses** are listed in [23 §3](docs/23-open-questions-and-risks.md).

## Third-party material

The sample vault contains HTTPX documentation under the BSD-3-Clause licence. See [NOTICE](docs/examples/vault/raw/NOTICE.md). Licence decisions for reused skills are in [ADR-0017](docs/adr/0017-reuse-and-licences.md).
