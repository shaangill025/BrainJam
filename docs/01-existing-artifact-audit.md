# 01 — Existing Artifact Audit

Status: complete. Date: 2026-12-23. All archives were extracted to a temporary folder and read in full. The originals are unchanged.

## 1. Evidence labels

| Label | Meaning |
|---|---|
| **V** Verified | Code exists and we ran it in this phase. |
| **I** Implemented, unverified | Code exists. We read it but did not run that path. |
| **P** Prompt-driven | Only Markdown instructions exist. The result depends on the model. |
| **R** Requirement | A specification states it. No code exists. |
| **A** Aspirational | The text claims a property that the code or the instructions do not enforce. |
| **M** Missing | Absent. |

**Main result: the four artifacts contain one program.** It is `crawl_site.py` (489 lines). All other behaviour is a specification or a prompt.

## 2. Inventory

| Artifact | Identity | Content |
|---|---|---|
| Knowledge Engine v0.4 | sha256 `1ddb8a8c…58f1` | 525-line specification, SQLite DDL, 6 ADRs, 7-phase roadmap. No code. |
| Website ingestor | zip sha256 `e2636cc5…d76e` | `SKILL.md`, 2 references, `scripts/crawl_site.py` |
| Socratic research | zip sha256 `5afbed5d…f428` | `SKILL.md`, `socratic-rubric.md`, `templates.md`, `vault-schema.md` |
| Tutor Skills | commit [`397110c`](https://github.com/bevibing/tutor-skills/tree/397110c9fefbc6bd5444277686600aec28063c05), 2026-02-28 | 2 skills, 5 references, install scripts, empty `examples/`. MIT, © 2026 tak |
| Karpathy LLM Wiki | gist `442a6bf5…`, read 2026-12-23 | 75-line idea file. No code by design. |

## 3. Website Source Obsidian Ingestor

### 3.1 Capabilities

| Capability | Location | Label | Disposition |
|---|---|---|---|
| Breadth-first crawl with depth and page limits | `main()` 310–376 | V | Refactor |
| URL classification into 7 classes | `classify_url` 132 | V | Refactor |
| Path-prefix scope | `main()` 284–288 | V | Reuse |
| Dry run | `--dry-run` | I | Reuse |
| robots.txt | `load_robots` 164 | V, partial (F4) | Refactor |
| arXiv metadata and optional PDF | `fetch_arxiv_metadata` 208 | I | Reuse |
| GitHub README or one file | `fetch_github_content` 235 | I | Reuse, extend |
| YouTube transcript | `fetch_youtube_transcript` 226 | I | Replace: it discards timestamps |
| PDF text with page markers | `extract_pdf_text` 196 | I | Adapt |
| Login-wall and script-shell detection | `is_auth_url` 101, `html_to_clean_text` 175 | I | Reuse |
| HTML to text | `html_to_clean_text` 175 | V, defective (F10, F11) | Replace |
| Manifest | `main()` 464–484 | V | Merge into `state.sqlite` |
| Course maps, source notes, 3 probing questions | `SKILL.md` step 4, `source-templates.md` | P | Adapt |
| Source-note deduplication | `SKILL.md` step 4.3 | P | Replace with code |

### 3.2 Defects reproduced by experiment

[Spike S1](../experiments/spikes/s1_crawler_audit.py) ran the unmodified crawler against a local fixture site, then changed the site and ran it again. Results: [s1.json](../experiments/spikes/results/s1.json).

| ID | Observed behaviour | Cause | Effect |
|---|---|---|---|
| F1 | An HTTP 404 page is stored as `extracted` | The crawl loop rejects only 401 and 403 (line 327) | Error pages become evidence |
| F2 | `?page=1` and `?page=2` write to one file | The file name uses only the URL path (343) | Silent data loss |
| F3 | `/w1/slides.txt` and `/w2/slides.txt` write to one file | The file name uses only the base name (396) | Silent data loss. Course sites often repeat names. |
| F4 | A robots-disallowed asset is downloaded | robots is checked only for queued HTML pages (314) | Policy breach |
| F5 | A second run downloads every HTML page again | Prior state is read only in the asset loop (382) | `SKILL.md` step 3 claims the opposite |
| F6 | A changed linked asset is never downloaded again | Any prior `extracted` item is copied forward (382–384) | Changes are missed. `--force` discards prior state, so it cannot compare either. |
| F7 | A changed page overwrites its old file | Fixed file name (346) | Old evidence is destroyed |
| F8 | The manifest has no change signal and no ETag | Not implemented | No refresh report |
| F9 | Unchanged text gets a new hash if HTML noise changes | The hash covers raw bytes (352) | False change signals |
| F10 | Code indentation is lost | `line.strip()` (183) | Python examples are corrupted |
| F11 | Heading levels are lost | `get_text` (183) | No section locators or section diffs |

**Answer to the brief's question:** the incremental mode does not detect changes. It downloads HTML again without a comparison, and it skips linked assets without a check.

Defects found by reading, not by running: redirects are followed to any host with no private-address check (298), response size has no limit, a seed that is neither HTML nor PDF is dropped silently (335), the `max-pages` cap does not report the remaining queue (310), and `root_domain` is wrong for suffixes such as `ac.uk` (96).

### 3.3 Assessment

- **Strengths:** good scope model, honest status codes (`auth_gated`, `needs_js_render`), small dependency set, inline `uv` metadata.
- **Hidden assumptions:** one vault path is hardcoded in every file; slugs are unique; pages are static HTML.
- **Integration conflicts:** a manifest per site competes with `documents`; `sources/src-*.md` competes with `raw/`; raw files live inside the vault.

## 4. Socratic Obsidian Research

Every capability is label **P**. No code enforces any rule.

| Capability | Location | Disposition | Reason |
|---|---|---|---|
| Intent guard | `SKILL.md` 17–23 | Retain (skill) | Prevents unwanted quizzes |
| Vault pre-flight | `SKILL.md` 35–41 | Adapt: `brain learner context` | Must not depend on the model scanning folders |
| Diagnostic: 3–5 questions, no teaching | `SKILL.md` 43–50 | Retain (skill) | Sound placement |
| One question, hard stop | `SKILL.md` 56, rubric rule 3 | Retain (skill) | Interaction rule. Code cannot enforce it. |
| Guided contradiction, then explain after 2–3 failures | rubric rule 4 | Retain (skill) | |
| 0–5 levels | rubric 5–16 | Retain, formalize | See [13](13-learning-and-assessment.md) |
| Two independent checks, one unprompted | rubric rule 1 | **Move to code** | A model can forget it or be persuaded |
| Downgrade on a missed review | rubric rule 6 | Move to code, amend | Current level falls. The highest demonstrated level stays. |
| `Overall %` formula | rubric 32 | Remove as a decision input | It hides which skill is weak |
| Misconception triplet | `templates.md` 134–138 | Refactor into records | Occurrence and relapse need queries |
| Resume block | `templates.md` 149–174 | Adapt: exported from state | Holds counts but not the evidence behind them |
| `mastery_level` in concept frontmatter | `vault-schema.md` 48 | **Remove** | Mixes learner state with factual knowledge |
| Domain probing patterns | rubric 44–64 | Retain | High-value content |

Weaknesses:

- `next_review_date` is a field with no algorithm. The model invents the date.
- Assistance is not recorded per answer. `just tell me` leaves no trace in the evidence.
- Nothing records the question, the answer or the grade. A level cannot be audited.
- `level: 4, checks: 2` in the resume block is a claim by the previous model.
- Placeholder text in `templates.md` and `source-templates.md` is scrambled, for example "`<Concrete defended derived, independently learner or proved, the thing>`" (line 132). The same damage appears in 14 or more placeholders. The text must be rewritten, not copied.

The rubric says it adapts Jane Street's `socratic-tutor`. Licence status is in [R2](research/R2-competitive-landscape.md) and [ADR-0017](adr/README.md).

## 5. Tutor Skills

Every capability is label **P**.

| Capability | Location | Disposition |
|---|---|---|
| Source-to-topic mapping before writing | `tutor-setup/SKILL.md` D1.4 | Adapt |
| Study guide, quick reference, exam traps | `templates.md` | Adapt as output formats for `learning/` |
| Practice files with hidden answers | `templates.md`, D7 | Adapt as an export of `item` rows |
| Zero-hint quiz rules, plausible distractors | `tutor/references/quiz-rules.md` | Reuse with attribution |
| Rephrase missed concepts | `quiz-rules.md` 35–40 | Reuse with attribution |
| Codebase workflow C1–C9 | `codebase-workflow.md` | Adapt: project pages and onboarding exercises |
| Exercise types trace, config, debug, extend | `codebase-templates.md` | Reuse with attribution |
| Dashboard and percent badges | `tutor/SKILL.md` 104–142 | Replace: "90% = Mastered" from four-option questions is not evidence of mastery |
| Separate `StudyVault/` | all | Remove |
| Equal Depth Rule: add textbook knowledge | `tutor-setup/SKILL.md` D2.5 | Remove: it adds unsourced statements |

Facts to note:

- The README installs from `RoundTable02/tutor-skills`. The reviewed repository is `bevibing/tutor-skills`.
- The quiz skill reads any `StudyVault/` folder. It does not use the practice files that `tutor-setup` writes.
- Several labels are Korean literals. Localize them.
- The MIT licence permits adaptation if the copyright and permission notice stay with substantial copies.

## 6. Knowledge Engine v0.4

Every capability is label **R**. The DDL loads without error on SQLite 3.53.4 with sqlite-vec 0.1.9 (**V**, [spike S4](../experiments/spikes/s4_v04_ddl_audit.py)).

### 6.1 Defects in the specification

| ID | Defect | Section | Evidence | Resolution |
|---|---|---|---|---|
| K1 | Two different posts with the same short text merge into one document | §5 stage 1 merge rule | S4 | Merge on URL identity only. Equal text becomes a link hint. ADR-0005 |
| K2 | After a merge, a citation to the deleted `doc_id` cannot be resolved | §5 merge step 2; `url_aliases` is keyed by URL | S4 | `document_alias` holds former IDs. ADR-0005 |
| K3 | There is no source revision model. A changed page has no place to go. | §3, §4.3 | S4 | `revision` table. ADR-0004 |
| K4 | Re-extraction changes a raw file in place | Invariant 4 | Reading | New revision instead. ADR-0004 |
| K5 | `UNIQUE (doc_id, stage)` blocks a second fetch job | §4.3 `jobs` | S4 | Key includes the input hash |
| K6 | "Survives vault clones via `core.hooksPath`" is false. The setting is not cloned, and `--no-verify` bypasses the hook. | ADR-04 | [S6](../experiments/spikes/s6_vault_write_e2e.sh) | The hook is a convenience. `brain wiki commit` is the gate. ADR-0008 |
| K7 | Over-fetching returns truncated lists for selective filters | §5 stage 4 (open choice) | S2: 3–8 of 50 rows at 1% selectivity | Use `chunk_id IN (…)`. ADR-0010 |
| K8 | Citations are not stored, so a source change cannot find affected pages | §4.3 | S4 | `claim`, `claim_evidence`, page citation scan. ADR-0006 |
| K9 | A topic must reach `N` documents before it gets a page. One authoritative source can wait forever unless it is compiled by hand. | §5 stage 4.3 | Reading | Split the maintenance rule from the page-creation rule. ADR-0007 |
| K10 | No query-to-wiki feedback path | §5 | Reading | ADR-0009 |
| K11 | `documents.status='failed'` duplicates `jobs.status` | §4.3 | Reading | Status is derived from jobs and revisions |
| K12 | Lexical tokenizer `porter` stems identifiers in code | §4.3 | Judgment | `unicode61` with `_` as a token character. Test in the retrieval evaluation. |

### 6.2 Review of the locked decisions

| v0.4 decision | Verdict | v0.5 record |
|---|---|---|
| ADR-01 Greenfield code repo and separate vault repo | **Retain** | ADR-0001 |
| ADR-02 Single SQLite file | **Amend**: one authoritative file and one disposable index file | ADR-0003 |
| ADR-03 Locked embedding model | **Amend**: configurable, recorded in `index_meta`, vectors optional | ADR-0010 |
| ADR-04 Exact span check and Git hook | **Retain** the check. **Amend** the enforcement point. | ADR-0006, 0008 |
| ADR-05 Assets local, Notion text only | **Retain** | ADR-0016 |
| ADR-06 Notion Markdown v2 | **Defer**. API claims are checked in [R3](research/R3-technical-verification.md). | ADR-0016 |

| v0.4 invariant | Verdict |
|---|---|
| 1 Connectors separate from extractors | Retain |
| 2 Each resource is its own document | Retain |
| 3 Lifecycle separation, type-neutral IDs | Retain |
| 4 Controlled immutability of raw | Supersede: strict immutability with revisions |
| 5 NFC and LF body normalization | Retain |
| 6 Stable citations, transient chunks | Retain, now `(rev_id, quote)` |
| 7 Two Git repositories | Retain |
| 8 Index is primary, wiki is earned | **Supersede**: the wiki is primary. The index is an aid. |
| 9 Untrusted input isolation | Retain and extend with capability separation |

## 7. Other limits

- Neither skill has a test, a version number or a schema migration.
- Neither skill handles two agents that write at the same time.
- No artifact measures a learning outcome.
- Your live vault exists at the configured path. This phase did not read or change it.
