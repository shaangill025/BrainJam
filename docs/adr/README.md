# Architecture Decision Records

These records explain the change from v0.4 to v0.5. All have status **Accepted** (design baseline, 2026-12-23). The implementation has not started.

| ADR | Decision | Relation to v0.4 |
|---|---|---|
| [ADR-0001](0001-modular-monolith-with-separate-code-and-vault-repositories.md) | Modular monolith with separate code and vault repositories | Retains v0.4 ADR-01 |
| [ADR-0002](0002-the-wiki-is-the-primary-architecture.md) | The wiki is the primary architecture | Supersedes v0.4 invariant 8 |
| [ADR-0003](0003-one-authoritative-database-and-one-disposable-index.md) | One authoritative database and one disposable index | Amends v0.4 ADR-02 |
| [ADR-0004](0004-immutable-source-revisions.md) | Immutable source revisions | Supersedes v0.4 invariant 4. New. |
| [ADR-0005](0005-document-identity-and-merge.md) | Document identity and merge | Amends v0.4 merge rule |
| [ADR-0006](0006-sparse-tracked-claims.md) | Sparse tracked claims | New. Uses v0.4 ADR-04 span check. |
| [ADR-0007](0007-page-creation-and-page-maintenance-use-different-rules.md) | Page creation and page maintenance use different rules | Amends v0.4 earned pages |
| [ADR-0008](0008-git-is-the-transaction-log-for-the-wiki.md) | Git is the transaction log for the wiki | Amends v0.4 ADR-04 |
| [ADR-0009](0009-promotion-of-query-results.md) | Promotion of query results | New |
| [ADR-0010](0010-lexical-search-first-optional-vectors.md) | Lexical search first, optional vectors | Amends v0.4 ADR-03 |
| [ADR-0011](0011-append-only-attempts-and-coded-mastery-policy.md) | Append-only attempts and coded mastery policy | New. Formalizes the Socratic rubric. |
| [ADR-0012](0012-separate-learner-dimensions-fsrs-for-recall-items-only.md) | Separate learner dimensions, FSRS for recall items only | New |
| [ADR-0013](0013-change-detection-rules-find-candidates-people-or-models-inte.md) | Change detection: rules find candidates, people or models interpret | New |
| [ADR-0014](0014-project-intelligence-reads-lock-files-only.md) | Project intelligence reads lock files only | New |
| [ADR-0015](0015-mcp-profiles-separate-capabilities.md) | MCP profiles separate capabilities | Extends v0.4 invariant 9 |
| [ADR-0016](0016-external-publishing-is-deferred.md) | External publishing is deferred | Retains v0.4 ADR-05, defers ADR-06 |
| [ADR-0017](0017-reuse-and-licences.md) | Reuse and licences | New |
| [ADR-0018](0018-schema-md-is-the-only-authority-for-wiki-rules.md) | SCHEMA.md is the only authority for wiki rules | New |
| [ADR-0019](0019-end-to-end-tests-only.md) | End-to-end tests only | New. User instruction. |
| [ADR-0020](0020-permissive-pdf-extraction.md) | Permissive PDF extraction | Amends v0.4 extractor table |
| [ADR-0021](0021-no-graph-database.md) | No graph database | New |
| [ADR-0022](0022-other-tools-connect-through-sourceitem.md) | Other tools connect through SourceItem | New. User decision. |
| [ADR-0023](0023-full-go-for-currency-in-daily-use.md) | Full go for currency in daily use, with a checkpoint | New. User decision. |

## Material deviations from v0.4

| v0.4 element | v0.5 |
|---|---|
| Index is primary | Wiki is primary (0002) |
| One database | Two files with different backup rules (0003) |
| Raw re-extraction in place | New revision (0004) |
| Merge on `body_hash` | Merge on URL identity only (0005) |
| All factual claims need a verified quote | Declared citations are checked. Tracked `sourced` claims need one. (0006) |
| Page threshold N | Separate creation and maintenance rules (0007) |
| Hook is the enforcement point | Commit command is the enforcement point (0008) |
| `bge-small-en-v1.5` locked | Provider setting (0010) |
| `pymupdf4llm` | `pypdfium2`, optional Docling (0020) |
| Notion in Phase 5 | After Phase 8, optional (0016) |
| Batch metadata with a small model | Deferred until manual triage is too slow |
| Folder names `concepts`, `entities`, `syntheses` | See [10](../10-wiki-schema-and-vault-structure.md) |
