# 09 — Data Model and Ownership

DDL: [`schemas/state.sql`](schemas/state.sql) (authoritative) [`schemas/index.sql`](schemas/index.sql) (disposable) and [`schemas/index_vec.sql`](schemas/index_vec.sql) (only with a vector provider). They load on SQLite 3.53.4 (S5).

## 1. Logical graphs and physical stores

| Logical model | Where it lives |
|---|---|
| Evidence | `document`, `revision`, `claim_evidence`, `document_link` in SQLite; text in `raw/` |
| Knowledge | Wikilinks and typed frontmatter in Markdown. The index derives `page_link`. |
| Learning | `competency`, `competency_prereq`, `item` in SQLite; study text in `learning/` |
| Competency | `attempt`, `mastery_event`, `misconception*`, `review_schedule`, `reassessment` |
| Temporal | Columns on `revision`, `claim` and `change_event`. See [15](15-temporal-and-project-relationships.md). |
| Project | `project`, `project_dependency`; page in `wiki/projects/` |

```mermaid
erDiagram
  document ||--o{ revision : has
  document ||--o{ document_alias : "former IDs, URLs"
  revision ||--o{ claim_evidence : quoted_by
  claim ||--o{ claim_evidence : supported_by
  claim ||--o{ competency_claim : used_by
  competency ||--o{ competency_claim : requires
  competency ||--o{ item : tested_by
  item ||--o{ attempt : answered_in
  attempt ||--o{ grade_revision : corrected_by
  competency ||--o{ mastery_event : history
  misconception ||--o{ misconception_occurrence : seen_in
  attempt ||--o{ misconception_occurrence : shows
  revision ||--o{ change_event : "from / to"
  change_event ||--o{ claim_impact : assessed_as
  claim ||--o{ claim_impact : about
  change_event ||--o{ reassessment : causes
  competency ||--o{ reassessment : needs
  project ||--o{ project_dependency : pins
```

`claim.page_id` and `competency.page_id` point to Markdown pages, so SQLite cannot enforce them. `brain doctor` checks them.

## 2. Identity

| Entity | ID | Stable when |
|---|---|---|
| Document | `x_<post id>`, `res_<sha256(canonical URL)[:12]>`, `file_<sha256(bytes)[:12]>` | Title, file name or host path changes. After a merge, the old row stays and points to the surviving document with `merged_into`. |
| Revision | `<doc_id>.r<N>` | Always |
| Page | `id: pg-<8>` in frontmatter | The file is renamed or moved |
| Claim | `^clm-<8>` block ID | The page is renamed, or the claim moves to another page |
| Learner records | Random ID or ULID | Always |
| Project | `prj-<8>` | The folder is scanned again. A folder that was removed and added again gets a new ID. |

`project_dependency.version` holds all versions of the package, with a space between them; `?` is a version that is not clear. `meta` has the result of the last scan (`project:<id>`) and the packages that the user named for a source (`package:<subject or doc_id>`). So schema 5 is sufficient.

A changed meaning creates a new claim. Its line in the page has `[supersedes:: clm-…]`, and the commit step derives `successor_id` from it. A wording correction keeps the ID.

## 3. Ownership

Readers are all modules unless the row says otherwise.

| Information | Owner (only writable source) | Writers | Derived copies | Backup | Rebuild |
|---|---|---|---|---|---|
| Original bytes | `blobs/` | acquire | – | Required | Not possible if the site is gone |
| Normalized evidence | `raw/` files. `private` and `licensed` bodies: `restricted/` in the data folder, with a stub in `raw/`. | acquire | Chunks | Vault push or file backup | Extract again from blobs, as a new revision |
| Document and revision identity | SQLite | acquire, through `core` | Frontmatter of `raw/` | Required | Yes, from `raw/` frontmatter. The title, author and address of `private` and `licensed` sources come from `restricted/`. Aliases, links, refresh dates and refresh schedules are lost. |
| Synthesis, explanations, links | `wiki/` Markdown | Agent in a run, user | Index | Git remote | No |
| Human notes | `notes/`, and human lines in `wiki/` | User only | Index | Git remote | No |
| Claim text and version range | Markdown | Agent in a run, user | `claim.text_sha256`, `claim.applies` | Git | Registry rebuilt from Markdown |
| Claim review state, its history and verdicts | SQLite (`claim_state_event`, `claim_impact`) | currency, and wiki for revert | Dashboard | Required | No |
| Operation history | SQLite `run`, Git trailers | core | `log.md` lines | Required | Mostly from Git |
| Attempts, grades, misconceptions | SQLite (read only through `learner`) | learner | `personal/` notes | **Required, irreplaceable** | No |
| Levels | SQLite `mastery_event` | learner policy | Dashboard | Yes | Recompute from attempts |
| Session narrative | `personal/sessions/*.md` | Agent, user | – | File backup, Git if enabled | No |
| Study material | `learning/` | Agent, user | – | Git | Generate again |
| Search data | `index.sqlite` | retrieve | – | No | `brain rebuild` |
| Dashboards | `dashboards/` | Application only | – | No | `brain dashboards` |

Two cases need care:

- **`claim.applies`** exists in both stores. Markdown wins. The commit step copies it. `doctor` repairs a difference.
- **`log.md`** is for people and agents. `run` is the audit record. If they disagree, `run` and Git are correct.

## 4. Fields that prevent wrong conclusions

| Field | Prevents |
|---|---|
| `attempt.assistance`, `assistance_basis` | Assisted work that looks independent. Self-reports stay visible. |
| `attempt.purpose` | Practice counted as a delayed check |
| `item.validity` | An invalid question that lowers a level |
| `item.applies` | A question for 0.27 that is used for 0.28, or lost for a project that stays on 0.27 |
| `reassessment.release_key` | One release that opens many requests for one competency |
| `grade_revision` | Silent grade changes |
| `intervention.at` | Recall right after teaching counted as retention. If a teaching session has no intervention record, its answers count as just taught. |
| `trial_skill.method`, chosen at random and never changed | A method that looks better because it had the easier skills |
| `trial_grade`, apart from `attempt` and `grade_revision` | A grade by someone who knows the method. A blind grade also changes no level. |
| `mastery_event.policy_version` | Old levels compared with new rules without notice |
| `document.refresh_policy` and `last_checked_at` with `currency = not_monitored` | "No change found" when nobody looked. Each required claim needs a source that was checked on schedule. |
| `claim_impact.basis`, `decided_by`, `model` | A model guess read as a confirmed fact. The proposal and the person's verdict are separate rows, so the rate of corrections can be measured. |

## 5. Synchronization and conflict

| Case | Detection | Resolution |
|---|---|---|
| Stop after the Git commit, before the SQLite step | `doctor` finds a `Brain-Run` trailer whose run is not committed | Replay from the commit |
| Stop before the Git commit | Open run, reported by `doctor` | Continue the edit and commit, or `abort`. Human lines are already in the base commit. |
| User edits in Obsidian during a run | The agent did not name the file in `commit` | Stop. The agent adds the file or leaves it to the user. |
| User commits by hand | HEAD is not a recorded commit | `doctor` records a `human` run and reports check results as warnings |
| User deletes a page that has claims | `doctor` reports `CLAIM_MISSING` | The claim becomes `retired` after confirmation with `brain claim set`. Attempts stay. A claim that a run deletes is retired at once. |
| The registry differs from the pages | `doctor` reports `CLAIMS_DIFFER` | `doctor --repair` computes it again. The history stays. |
| Vault is restored to an older state | HEAD is an ancestor of the last recorded commit | `doctor` reports it and asks which side is correct |
| `raw/` file is changed by hand | Body hash differs from `revision` | Finding with severity error. Restore from Git or backup. |

## 6. Delete rules

Foreign keys have no cascade. A delete of evidence that something cites must fail.

`brain forget <source>` removes a document on purpose, for privacy or copyright (`src/brain/currency/forget.py`). Without a confirmation it only shows what it would do. A person confirms it in a terminal. It then removes the text and leaves a tombstone. Git history and backups still contain the text. The command says this and prints the steps for the user. It does not run them.

**Files**

| Place | What happens |
|---|---|
| `raw/` files of the document | Deleted, in a commit by `brain` with the trailer `Brain-Forgets` |
| `restricted/` copies | Deleted |
| `blobs/` | An original is deleted if no other document uses it. Other documents with the same original or the same text are listed and not touched. |
| `index.sqlite` | Deleted as a whole. The next search makes it again. |
| `aborted/` patches that name or quote the document | Deleted. They are in the list first. |
| Generated pages in `dashboards/` that name or quote the document | Deleted. They are in the list first. `brain dashboards` makes them again, and a removed source is not counted there. |
| Pages in `dashboards/` that you changed by hand, and their copies `<name>.edited-<time>.md` | Not changed, because they have your text. The command lists each line that names or quotes the document. |
| `wiki/`, `notes/`, `learning/`, `personal/` | Not changed. The command lists each line that names or quotes the document. `brain wiki check` reports `SOURCE_FORGOTTEN` for wiki pages until the user edits them. |

**Tables.** The schema does not change. After the last change, `VACUUM` writes `state.sqlite` again, because SQLite keeps deleted text in free pages.

| Table | What happens | Reason |
|---|---|---|
| `document` | The row stays without address, title, author and dates of the source, with `origin = 'forgotten'`. ID, `subject`, `sensitivity` and `captured_at` stay. Rows that were merged into it get the same treatment. | Other tables point to it. Open checks of the learner need `subject`. |
| `revision` | Stays: ID, dates and hashes, no text | `change_event` points to it. A number is never used twice, so an old quote cannot point to a new text. |
| `document_alias` | Each address is replaced by its SHA-256 hash | An address is known again, but cannot be read |
| `document_link` | Links from the document are deleted. Links to it stay. | `context` of a link is text of the document where the link starts |
| `collection_member`, `job` | Deleted | – |
| `collection` of a crawl | In `scope_json`, the address of the page is replaced by its hash; link words and section are deleted. For the first page, also `seed_url` and `title`. Without other pages, the row is deleted. | The other pages keep their order, and the page is known again |
| `finding` | Deleted if it is about the document or its addresses | It can contain an address |
| `claim`, `claim_state_event` | Stay. The state does not change. | Nobody judged the claim. It can be true without this source. `wiki check` reports a claim without evidence. |
| `claim_evidence` | Rows of the document are deleted | They are quotes |
| `change_event` | Stays, without the section name. A version that came from a heading is first saved in `effective_version`. | Verdicts and learner checks point to it |
| `claim_impact` | Stays. The reason of a rule or a model is replaced, because it quotes the source. The user's own reasons stay. | The table is append-only. This is the only exception: its update trigger is dropped and made again in the same transaction. |
| All learner tables | Not changed | They cannot be created again. An answer or a question can contain words of the source. |
| `run`, `project*`, `publication` | Not changed | No text of a source |
| `meta`, `package:<doc_id>` | Deleted | It says what the source was about |

**Tombstone.** One row in `meta`, `forgotten:<doc_id>`, has the time, the last removed revision and a state: `open`, `done` or `allowed`. `ingest`, `import`, `work` and `refresh` then refuse the source. `ingest` refuses a known address before it asks the site.

- To take a source back: `brain forget <source> --allow`, then ingest or import it again. It gets the next revision number. The old revisions stay removed.
- `brain` knows the source by its ID, its known addresses, and for a file without an address by its bytes. It does not know the same text at a new address, or a changed file.
- If a new address leads to the source, `brain` learns this only from the site. The page is then requested, but not stored.
- Pages that a removed post links to are documents of their own. They stay, and `work` still downloads them.
- The tombstone is only in `state.sqlite`. If that is lost without a backup, the source can come back.

**Interruption.** The confirmation is recorded first, as `open`. Each later step can run twice. After a stop, `doctor` reports `FORGET_UNFINISHED`, and `brain doctor --repair` or the same command completes the removal.

| `doctor` code | Meaning |
|---|---|
| `RAW_FORGOTTEN` | The file of a removed source is in `raw/` again, for example after `git revert`. It is not registered. |
| `FORGOTTEN_IN_GIT` | The database is from a backup that is older than the removal. A trailer in Git is not a confirmation, so the user must run `brain forget` again. |
