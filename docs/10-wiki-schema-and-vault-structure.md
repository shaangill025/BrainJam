# 10 — Wiki Schema and Vault Structure

[`examples/vault/`](examples/vault/SCHEMA.md) contains a small example and the draft `SCHEMA.md`. After Phase 1 starts, the vault's `SCHEMA.md` is the only authority for wiki rules.

## 1. Layout

```text
$BRAIN_VAULT_PATH/                 Git repository
  SCHEMA.md                        Rules (canonical)
  AGENTS.md                        Short start guide, points to SCHEMA.md
  CLAUDE.md                        One line: @AGENTS.md
  .githooks/pre-commit             Calls `brain wiki check --staged`
  raw/<kind>/<rev_id>.md           Immutable evidence or a stub: web, post, pdf, video, book, repo, note, changelog
  wiki/
    index.md                       Catalog, or list of domain indexes
    log.md                         Append-only history
    topics/  concepts/  entities/  comparisons/  projects/  questions/
  notes/                           Written by the user only
  learning/                        Study guides, curricula, exercises
  personal/                        goals.md, sessions/
  dashboards/                      Generated: knowledge, competency, changes, review-queue
  assets/<doc_id>/                 Images that pages use

$BRAIN_DATA_DIR/                   Outside the vault
  state.sqlite   index.sqlite   blobs/<aa>/<sha256>   restricted/   backups/   locks/   brain.toml
```

## 2. Changes to the proposed structure

| Proposal in the brief | Decision | Reason |
|---|---|---|
| `raw/articles`, `papers`, `books` … | `raw/<kind>/`, by format and not by genre | Code decides the kind. Genre needs judgment and would move files. |
| `wiki/sources/` | Not a default folder. `raw/` frontmatter and the index list sources. | A summary page per source repeats concept pages. A source that is itself studied, such as a paper, gets a `topics/` page. |
| `wiki/syntheses/` | Merged into `topics/` and `comparisons/` | Every wiki page is a synthesis |
| `wiki/open-questions/` | `wiki/questions/` for questions, hypotheses and contradictions | One place for unresolved matters |
| `maintenance/*` folders | One generated `dashboards/review-queue.md` | `finding` owns this state. A second editable copy would compete. |
| `personal/misconceptions`, `mastery`, `reviews` | SQLite, shown in `dashboards/competency.md` | Same reason |
| `learning/assessments` | `item` rows, exported on request | An answer key in the vault is visible to the learner and to search |

## 3. Page types

| Type | Folder | Use | Create when |
|---|---|---|---|
| `topic` | topics | Overview that links concepts and gives the current synthesis | Two or more related concepts |
| `concept` | concepts | One mechanism: how it works, guarantees, failure modes, trade-offs | Rules in ADR-0007 |
| `entity` | entities | Technology, library, organization or person | It has its own versions, or several pages use it |
| `comparison` | comparisons | Decision between options, with criteria | Promoted from research |
| `project` | projects | Project knowledge, architecture decisions, assumptions | The user registers a project |
| `question` | questions | Open question, hypothesis or contradiction | Evidence is missing or conflicts |

Assumptions, trade-offs and failure modes are sections, not page types. A keyword or a name that is only mentioned gets no page.

## 4. Frontmatter

Values are flat, because Obsidian's properties view does not support nesting ([R3-36](research/R3-technical-verification.md)).

```yaml
---
id: pg-7k2m6qxa
type: concept
title: HTTPX client defaults
summary: Default timeout, redirect, retry and TLS behaviour of the HTTPX client.
domain: python-networking
status: active            # draft | active | disputed | archived
updated: 2026-12-23
aliases: [httpx defaults]
subjects: ["pkg:pypi/httpx"]
prerequisites: ["[[tls-certificates]]"]
---
```

Forbidden here: mastery, review dates and processing status.

`raw/` files have fixed provenance fields: `rev_id`, `doc_id`, `kind`, `title`, `author`, `canonical_url`, `published_at`, `observed_at`, `subject`, `subject_version`, `extractor`, `body_sha256`, `sensitivity`, and for recovery `seq`, `cause`, `origin` and `blob_sha256`. `brain doctor` can register a document and its revisions again from these fields.

## 5. Citations and claims

A plain citation is a standard Markdown footnote:

```markdown
HTTPX sets a timeout on every request.[^1]

[^1]: [[res_d971caabd13a.r1|HTTPX docs: Timeouts]] — "HTTPX is careful to enforce timeouts everywhere by default."
```

A tracked claim adds inline fields and an Obsidian block ID:

```markdown
- The default is to raise `TimeoutException` after 5 seconds of network inactivity.[^2] [class:: sourced] [applies:: pkg:pypi/httpx >=0.18] ^clm-tmdflt25
```

A claim that replaces another one adds `[supersedes:: clm-…]`.

A reader without the application sees the statement, the version range and the quote. Dataview can query the fields. Nothing requires it.

| Class | Needs | Checked by code |
|---|---|---|
| `sourced` | One or more verified quotes from a revision | Quote, revision, locator |
| `synthesis` | Two or more revisions, reasoning in the text | Revisions exist |
| `derivation` | Premises and steps | Premise links exist |
| `judgment` | Stated reasons and author | Class is present |
| `hypothesis` | A way to test it | Page type or class |
| `observation` | Date and context | Class is present |
| `experiment` | Procedure, environment, result, file link | File or revision exists |

An unresolved contradiction is a `questions/` page that links both claims. A learner misconception is never a wiki class.

## 6. Relationships

A wikilink in text means "related". Three typed relations are lists in frontmatter: `prerequisites`, `supersedes`, `part_of`. Add a type only when code or a query uses it.

## 7. Human edits

- Everything in `notes/` belongs to the user. Agents read it and never write it.
- In `wiki/`, Git blame shows who wrote each line. Uncommitted human text is saved in a commit by `human` before an agent run. If an agent removes or changes such a line, the commit stops and asks (WIK-04). S6 showed that `git blame` can detect this.
- `begin` saves as `human` only changes in `wiki/`, `notes/`, `learning/` and `personal/`. `brain` commits its own `raw/` files, and `dashboards/` is not in Git.
- Limits: a person who edits through the agent is recorded as the agent. An agent that edits without `brain` is recorded as `human`, and its text is then protected like human text. Reformatted text looks changed. Therefore the check asks and does not decide.

## 8. `index.md` and `log.md` at scale

| Pages | Index |
|---|---|
| Up to about 200 | One `index.md` with link, one-line summary, type and date. The agent writes it. |
| 200 to 2,000 | `index.md` lists domains. `wiki/index/<domain>.md` lists pages. |
| More than 2,000 | Same files. Agents use `search` first and the index to browse. |

Split when an index file passes 40 kB or 200 entries. These limits are judgments. Karpathy reports that one index works for hundreds of pages. `brain wiki check` verifies that each page is listed once and that each entry exists.

`log.md` keeps the format `## [2026-12-23] ingest | HTTPX timeouts`. At the end of each year it moves to `wiki/log/<year>.md`.

## 9. Git

- `raw/` text of `public` documents is tracked. The body of a `licensed` or `private` document is in `restricted/`, outside the vault, and `raw/` has a stub with the provenance fields. A clone then has the quotes but not the full text. Configuration can also exclude large public sources.
- `dashboards/` is ignored by Git, because the application makes it again.
- `personal/` is tracked only if `personal_in_git = true`. The default is false. Local backup covers it.
- Commit messages look like `ingest: HTTPX timeouts`, with trailers `Brain-Run`, `Brain-Op`, `Brain-Actor`, `Brain-Model` and `Brain-Source`.
