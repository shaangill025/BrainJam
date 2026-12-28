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
  learning/                        Study guides, curricula, maps of codebases
  personal/                        goals.md, sessions/
  dashboards/                      Generated: knowledge, competency, exercises to work alone, one page for each registered project. Planned: changes, review-queue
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
| `learning/assessments` | `item` rows. `brain learner exercises` writes a page with the questions only | An answer key in the vault is visible to the learner and to search |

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

`raw/` files have fixed provenance fields: `rev_id`, `doc_id`, `kind`, `title`, `author`, `canonical_url`, `published_at`, `observed_at`, `subject`, `subject_version`, `extractor`, `body_sha256`, `sensitivity`, and for recovery `seq`, `cause`, `origin` and `blob_sha256`. `brain doctor` can register a document and its revisions again from these fields. For `private` and `licensed` sources, `title`, `author` and `canonical_url` are empty here and complete in the copy in `restricted/`.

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

A decision of the user is a line with `[decision:: DATE]` in a page of `wiki/projects/`. It links the claims that it depends on. It needs no source, because it is not a statement about the world. The rules are in [15 §5](15-temporal-and-project-relationships.md#5-project-page).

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

## 6b. Study files in `learning/`

`brain learner material check [FILE…]` checks each file whose properties have `type: curriculum` or `type: guide`. Other files stay free. The check changes nothing in the vault.

```markdown
---
type: curriculum
goal: Pass the network operator exam
date: 2027-03-01                                      # only if there is one
hours: 12                                             # only if there is a limit
objectives: "[[res_0123456789ab.r1#Exam objectives]]" # only if there is an official list
---

## Read timeouts
- objective: "Explain what a read timeout limits"
- hours: 3
- skill: cmp-aaaaaaaa
- page: [[httpx-timeouts]]
- claim: [[httpx-timeouts#^clm-aaaaaaaa]]

## Proxies
- objective: "Configure a proxy with a password"
- after: Read timeouts
- no source: How the client sends the password
```

| Rule | Checked by code |
|---|---|
| Topics are in the order of learning. `after` names a topic above | Yes, also against the skills that the records say come first |
| Each topic has a `skill` or `no source` | Yes |
| A topic with a skill has a `page`, a `claim`, a `source` with an exact quote, or `no source` | Yes: the link, the claim and its state, the quote |
| Each point of the official list is in a topic, word for word | Yes, if the source has the points as a Markdown list. A table or plain text gives a warning |
| The hours of the topics are not more than the hours of the user | Yes |
| No level, score, percentage or mark for finished work | A field: yes. Free text gives a warning, because `level 3` can also be a word of the subject |
| No name of a private source, or of a skill about one | Yes, for the exact words |
| A guide: each statement has a footnote with a quote, or the words `(no source)` | Yes, by the form only. Code cannot know if a quote supports a statement |

The levels in the output come from the recorded answers. They are never in the file, so they cannot be old there.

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

Split when `wiki/index.md` passes 40 kB or 200 pages. These limits are judgments. Karpathy reports that one index works for hundreds of pages. `brain wiki check` verifies that each page is listed once and that each entry exists.

**The split, working now** (`brain wiki split-index`, `src/brain/wiki/index.py`, 2026-12-27):

| Point | Rule |
|---|---|
| When | `brain wiki check` warns with `INDEX_LARGE`. Below the limit, the command refuses. Nothing splits by itself. |
| What moves | Each list item whose first link is a page with a `domain`. Its words do not change, only the space before it. |
| What stays | Headings, sentences, code, and items without such a page |
| Name of a file | `wiki/index/<domain>.md`. If a page has the same name, `wiki/index/<domain>-index.md`, because links use the name of the page |
| Lines of the user | They stay lines of the user, so a later change still needs the approval |
| Undo | It is one normal run: `brain wiki revert RUN`. Later entries stay |
| An older run or proposal after a split | `revert` and `merge` find each entry in its new file |
| A new page after the split | Its line goes into the file of its domain. A line in `wiki/index.md` is also correct |
| More entries later | The same command moves them, when `wiki/index.md` passes the limit again |

Before the commit, the command compares all links and stops if one is absent. `INDEX_UNLISTED` warns of an index file that `wiki/index.md` does not link. A file of one domain has no limit of its own yet.

`log.md` keeps the format `## [2026-12-23] ingest | HTTPX timeouts`. At the end of each year it moves to `wiki/log/<year>.md`.

## 9. Git

- `raw/` text of `public` documents is tracked. The body of a `licensed` or `private` document is in `restricted/`, outside the vault, and `raw/` has a stub with the provenance fields, without title, author and address. A clone then has the quotes but not the full text. Configuration can also exclude large public sources.
- `dashboards/` is ignored by Git, because the application makes it again.
- `personal/` is tracked only if `personal_in_git = true`. The default is false. Local backup covers it.
- Commit messages look like `ingest: HTTPX timeouts`, with trailers `Brain-Run`, `Brain-Op`, `Brain-Actor`, `Brain-Model` and `Brain-Source`.

## 10. Dashboards

`brain dashboards` writes the generated pages. Today there are four kinds from this command: `dashboards/knowledge.md` ([example](examples/vault/dashboards/knowledge.md)), `dashboards/competency.md` ([example](examples/vault/dashboards/competency.md)), `dashboards/coverage.md` ([11 §5](11-ingestion-and-retrieval.md#dashboards)), and `dashboards/project-<name>-<id>.md` for each registered project ([15 §5](15-temporal-and-project-relationships.md#5-project-page)). `brain learner exercises` writes a fifth one, `dashboards/exercises-<name>.md` ([13 §13](13-learning-and-assessment.md#13-study-material-and-exercises)). It is here and not in `learning/`, because the user can write answers in it, and `learning/` is in Git. `changes.md` and `review-queue.md` are not built. The table below is about `knowledge.md`; the parts of `competency.md` are in [13 §5](13-learning-and-assessment.md#5-separate-dimensions). The other rules are the same for all.

**The page does not update itself.** It shows the moment that the line under its title names. Run the command again for new numbers.

| Part | Content | Comes from |
|---|---|---|
| Needs attention | What asks for work, each with the command that shows the details | All parts below |
| Sources by state | Each source in exactly one state ([11 §5](11-ingestion-and-retrieval.md#5-triage)) | `state.sqlite` |
| Checks for new versions | Overdue, due, not due yet, and not checked at all | Schedules |
| Wiki pages | Pages by type and status, and the result of `brain wiki check` on the files as they are now | `wiki/`, `raw/` |
| Tracked claims | Claims by state, decisions that wait, and which claims are not monitored and why | `state.sqlite` |
| Open findings | What a model found in the pages, pages that could not be read, and sources with the same text | `state.sqlite` |
| Backup | The age of the last backup. The copy itself is not checked. | `state.sqlite` |

There is no total score and no percentage. A list shows 10 entries. `brain dashboards --json` has the complete lists of sources and findings.

**What it changes.** Only files in `dashboards/`. It requests nothing, starts nothing and does not write to the database. Other commands bring the claims and the changes up to date when they run. This one does not, so it says where they are older than the pages or not checked, and names the command that does it.

**Changes by hand.** The last line of the page has a hash of the text before it. If the page is not exactly as the program wrote it, the next run does this:

1. It renames the page to `dashboards/knowledge.edited-<time>.md`. Nothing is deleted.
2. It writes a new page, which links to the copy until the user deletes it.
3. The command reports `DASHBOARD_EDITED`.

The copy is in `dashboards/`, so it is not in Git and not in the backup. Move text that you want to keep to `notes/`. A program that changes line ends, for example a sync tool, also counts as a change by hand. If the page or its folder is a symbolic link, the command stops with `DASHBOARD_LINK` or `PATH_OUTSIDE_ROOT` and changes nothing.

**Text from sources.** Titles, addresses and reasons are shown as words only. Characters that Markdown, Obsidian or a common plugin can act on, such as `[`, `<`, `#` and `` ` ``, become their wide forms (`［`, `＜`, `＃`, `｀`). They look similar and have no effect. The program tests this on the text of the page, not in Obsidian itself. A page whose file name has one of `# ^ | [ ]` is shown without a link, because Obsidian cannot link to it.

**Private sources.** Their titles, addresses and texts never appear, also not with `--json`. They are counted, and a list shows "(private source)". The page also does not say which public source has the same text as a private one. If a page was refused before it was stored, nothing records that it is public, so its address is not shown. Titles of `licensed` sources appear, as they do in `raw/`. Titles of wiki pages appear: a private title that someone wrote into `wiki/` is not detected.

**Speed.** With a generated vault of 10,000 sources (78 MB on disk), 200 pages and 400 tracked claims, three runs took 5.2 to 5.6 seconds on one Mac (2026-12-24). More than half is the page check, which reads each stored source and compares its hash. `brain wiki check` alone took 3.4 seconds.

**A new dashboard** needs one module that collects the data and makes the lines, and one entry in `_dashboards` in `src/brain/cli.py`. `src/brain/core/dashboards.py` has the safe text, the links and the protected write.
