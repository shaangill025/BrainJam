# 02 — Contribution, Overlap and Duplication

Labels V/I/P/R/A/M are defined in [01](01-existing-artifact-audit.md). Column names: **KW** Karpathy LLM Wiki, **KE** Knowledge Engine v0.4, **WI** Website Ingestor, **SR** Socratic Research, **TS** Tutor Skills, **CI** proposed competency intelligence.

## 1. Capability matrix

| Capability | KW | KE | WI | SR | TS | CI | Classification |
|---|---|---|---|---|---|---|---|
| Persistent synthesized wiki | P | R | – | P | – | – | KW unique contribution. SR concept notes are partial duplication. |
| Raw source layer | P | R | V | – | – | – | Conflicting: three layouts |
| Batch connectors (X, inbox, PDF folder) | – | R | – | – | – | – | KE unique |
| Site and course crawl | – | – | V | – | – | – | WI unique |
| Extraction | – | R | V | – | P | – | Direct duplication |
| Source identity | – | R | V (URL) | P (slug) | P (file name) | – | Conflicting |
| Deduplication | – | R | P | P | – | – | Conflicting |
| Source revisions | – | M | M | M | M | needed | **Missing in all** |
| Durable job queue | – | R | M | – | – | – | KE unique |
| Topic and concept pages | P | R | P | P | P | – | Partial duplication: four note formats |
| Index or map of content | P | R | P | P | P | – | Direct duplication |
| Log | P | R | – | – | – | – | Complementary |
| Contradiction and stale lint | P | R | – | – | P (checklist) | extends | Complementary |
| Query-to-wiki feedback | P | M | – | P (save note) | – | – | KW unique contribution |
| Hybrid retrieval | optional | R | – | – | – | – | KE unique |
| Exact quote verification | – | R | – | – | – | reuses | KE unique |
| MCP server | optional | R | – | – | – | – | KE unique |
| Notion publishing | – | R | – | – | – | – | KE unique, deferred |
| Curriculum and study guides | – | – | P | P | P | – | Complementary |
| Socratic dialogue | – | – | P (questions) | P | – | – | SR unique |
| Multiple-choice screening | – | – | – | – | P | – | TS unique |
| Codebase onboarding | – | – | – | P (mention) | P | extends | TS unique |
| Mastery model | – | – | copies SR | P | P | extends | **Conflicting**: 0–5 levels against percent badges |
| Misconception record | – | – | – | P | P (error notes) | extends | Partial duplication |
| Session resume | – | – | – | P | – | – | SR unique |
| Spaced review schedule | – | – | – | A | – | needed | Missing: a field without an algorithm |
| Assistance attribution | – | – | – | M | M | needed | Missing |
| Claim-to-competency impact | – | – | – | – | – | needed | Missing |
| Project dependency awareness | – | – | – | – | – | needed | Missing |
| Outcome measurement | – | M | – | – | – | needed | Missing |

## 2. Canonical owners

One owner per responsibility. All other components call the owner.

| Responsibility | Today | Canonical owner in v0.5 | Action |
|---|---|---|---|
| Acquisition | KE, WI | `acquire` | Merge. WI scope logic becomes the `site` connector. |
| Extraction | KE, WI, TS | `acquire` extractors | Replace the WI HTML path. Remove the TS path. |
| Source identity | KE, WI, SR, TS | `acquire` (`document`, `document_alias`) | Adapt KE rules |
| Deduplication | KE, WI, SR | `acquire` | URL identity in code. No model judgment. |
| Archival | KE, WI | `acquire` (`blobs/`, `raw/`) | Replace WI `assets/` |
| Concept extraction | KE, WI, SR, TS | Agent, through the `ingest` skill | Merge into one workflow |
| Note generation | KE, WI, SR, TS | Agent writes; `wiki` validates and commits | One set of page types |
| Topic classification | KE | Agent at ingest; `domain` field in frontmatter | Defer batch tagging until volume needs it |
| Wiki maintenance | KW, KE | `wiki` with the `lint` skill | KW operation, KE integrity checks |
| Maps of content | KW, KE, WI, SR, TS | `wiki/index.md` and domain indexes | Merge. No MOC per site. |
| Curriculum | WI, SR, TS | `tutor` skill; files in `learning/` | Merge |
| Assessment items | SR, TS | `learner` (`item`) | Merge |
| Mastery | SR, TS | `learner` policy | SR levels with coded rules. Remove TS badges. |
| Session persistence | SR | `learner` (`session`, `attempt`) and `personal/sessions/` | Refactor |
| Spaced review | SR (field only) | `learner` scheduler | Build |
| Agent instructions | all | `SCHEMA.md` and skills | Merge. See [ADR-0018](adr/README.md). |
| Data storage | all | [09](09-data-model-and-ownership.md) | Merge |

## 3. Disposition summary

| Class | Items |
|---|---|
| **Retain** | KW three layers and three operations. KE identity rules, NFC/LF bodies, exact quote check, RRF, per-document cap, two repositories, backup. SR dialogue rules, probing patterns, misconception triplet. |
| **Reuse** | WI classifier, scope flags, arXiv and GitHub fetchers. TS quiz rules and exercise types. |
| **Refactor** | WI crawler into a connector plus shared fetcher. SR misconception log into records. |
| **Adapt** | KE merge rule, earned pages, MCP tools. TS study guide formats and codebase workflow. WI course map. |
| **Merge** | Three vault schemas, four note formats, five index formats, two mastery models. |
| **Replace** | WI HTML extraction, manifest and transcript fetch. TS dashboard. KE embedding lock. |
| **Remove** | StudyVault, per-site `assets/` in the vault, `mastery_level` in concept notes, `Overall %` as a decision input, Equal Depth Rule. |
| **Defer** | Notion, RSS, batch tagging, Whisper, vision models, Playwright. |

```mermaid
flowchart LR
  WI[Website Ingestor] -->|scope, classifier| ACQ[acquire]
  KE[Knowledge Engine v0.4] -->|identity, jobs| ACQ
  KE -->|RRF, quote check, MCP| RET[retrieve]
  KW[Karpathy LLM Wiki] -->|3 layers, 3 operations| WIK[wiki]
  KE -->|earned pages, Git| WIK
  SR[Socratic Research] -->|dialogue rules| SK[tutor skill]
  SR -->|levels, misconceptions| LRN[learner]
  TS[Tutor Skills] -->|quiz rules, onboarding| SK
  NEW[New work] --> CUR[currency]
  NEW --> PRJ[project]
  NEW -->|assistance, evidence| LRN
```
