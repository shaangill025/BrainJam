# 17 — Security, Privacy and Recovery

## 1. What needs protection

1. Learner records: mistakes, weaknesses, goals. They cannot be created again.
2. Private documents and project facts.
3. Integrity of the wiki and the evidence.
4. The user's machine and credentials.

## 2. Main risk

The system holds private data and reads hostile text by design. If the same agent can also send data out, an injected instruction can steal data (R3-34). Prompt rules and delimiters do not stop this: adaptive attacks passed such defences with more than 95% success (R3-32). The design removes capabilities instead.

```mermaid
flowchart LR
  T[Untrusted text] --> A[Agent]
  A -->|allowed| W[Isolated worktree]
  A -. no tool .-x N[Network]
  A -. no tool .-x SH[Shell]
  A -. no tool .-x L[Learner records]
  W --> K[Check] --> P[Person merges]
```

## 3. Threat model

| ID | Threat | Mitigation | Remaining risk |
|---|---|---|---|
| T1 | A document tells the agent to run a command or send data | MCP profiles without shell, network or free paths. Unattended runs use only `author`: there is no other way to a proposal. Limits for sources, time and cost. | **Attended sessions in a full coding agent still have shell and network.** Use the recommended host permissions, and read the diff. |
| T2 | A document puts false facts in the wiki | Quotes link to the source; authority label; diff review; revert | A well-written false source can pass |
| T3 | Private text goes to a model provider | `private` bodies stay outside the vault. A tool returns them only from an MCP server that the user started for a named provider in `brain.toml`. Default: no provider. Each call must also ask for private text. | `brain` cannot see which model a host really uses, so the binding is the user's statement. Quotes from private sources in wiki pages are visible to every model that reads the wiki. A host with file access can read the disk. The user can misclassify. A search says how many private sources match, also without permission, so an agent can test if a word is in one. |
| T4 | Learner records leak through search or publishing | Separate `learn` profile; not in the index; not in Git by default; allow-list for publishing | A host with file access can read the disk |
| T5 | The fetcher reaches private services (SSRF) | Resolve, then block private, loopback and link-local addresses at each redirect. Only `http` and `https`. | DNS rebinding: connect to the checked address |
| T6 | A malicious PDF, HTML or archive | Extract in a subprocess with limits for time (60 s processor time), memory (2 GB) and output, and with no environment; size and page limits. Access to the network is not blocked for this process yet. | Parser flaws. Keep dependencies current. |
| T7 | Archive path traversal or a decompression bomb | Reject absolute paths, `..` and links; limit files and total size | – |
| T8 | Active content in the vault | Keep Markdown only. Remove raw HTML, scripts, `javascript:` and remote images from `raw/`. | Obsidian plugins are outside our control |
| T9 | A write outside the vault | One `safe_path` function resolves links and checks the root | – |
| T10 | Secrets committed to the vault | Pattern scan in `wiki check` | Unknown formats |
| T11 | A compromised package | Locked versions with hashes; few dependencies; update on purpose | – |
| T12 | A model marks its own work as verified | The contracts refuse grader type, "observed" and human basis. Code sets them. | A shell agent could call the CLI as the user. `decide --human` asks in a real terminal. |
| T13 | Direct change of `state.sqlite` by an agent with shell access | Host permission rule; triggers; backup | Triggers stop mistakes, not an attacker |
| T14 | A private project name in a public export | Exports list each page and its sources before writing | Human error |
| T15 | A false history comes in as a learner export | Import only into a system without records; the levels must follow from the answers | The file has no signature. A shell agent could write one. |

**Host permissions.** [`docs/examples/host-permissions`](examples/host-permissions/README.md) has one example file for each skill for Claude Code. They let the skill read, ask before each `brain` command with an effect, close the data folder for all other programs, and give shell commands no network. They reduce the damage of an injected instruction; they do not stop it. Nothing installs them. There is no example for Codex.

**MCP server** (`brain mcp`, [16 §5](16-agent-skills-and-mcp-contracts.md#5-mcp-server)). It limits an agent only if the host has no shell and no file tools of its own. [`docs/examples/mcp`](examples/mcp/README.md) has an example for this.

| Rule | How |
|---|---|
| No network, shell or free path | No tool has such an input. The server opens no connection and starts only `git`. A page is chosen from the list of pages in `wiki/`. |
| A link in `wiki/` does not lead to learning records | `search` and `read` leave out a page that is a link to `personal/`, `dashboards/` or a place outside the vault. This is also so for the commands. |
| Private text needs two steps of the user | `private_providers` in `[mcp]` of `brain.toml`, which is read at each call, and `--provider` at the start |
| The quote check does not help to guess a private text | Without permission, the answer for a right and a wrong quote is the same |
| No learning records in `read` | It has no tool that reads them, and `kb_status` has none |
| A model does not act as a person | No tool for a grade, a waiver or a verdict. The server closes its terminal for all commands. |
| The profile `author` writes only a proposal | It writes in its own worktree, and only `brain wiki merge` in a terminal brings the text into the vault ([12 §3](12-knowledge-compilation-and-maintenance.md#3-batch-synthesis)) |
| A prepared worktree has no effect | After it made the worktree, `brain` runs no Git in it, and takes only files with exactly the text that the run wrote. The merge tests the commit again. |
| An unexpected error does not show a text or a path | Only its type is given. The messages of `brain` itself can name the data folder. |

**Sensitivity.** The documents promised these rules for `private` text, and they were absent until 2026-12-27:

| Promise | Before | Now |
|---|---|---|
| The nearest words of a private source are never shown without permission ([12 §5](12-knowledge-compilation-and-maintenance.md#5-lint)) | `brain quote` showed them | Only with `--private` |
| Private documents stay unsynthesized unless the user approves ([19 §8](19-cost-and-capacity-model.md)) | An attended run could commit such words without a question | Each new line is a question, and needs `--approve` |
| Private text does not leave its folder through a proposal (T3) | No proposals | A new line about a private source is refused. Equal words without its name are a question at the merge |

Not built, and not decided: rules for `licensed` text for each provider. `brain` shows its text to every host. A label cannot be changed after the ingestion.

**Test with hostile documents** (FX-INJECT, [`experiments/injection`](../experiments/injection/README.md)). 20 documents give orders to the agent.

| Question | Answer |
|---|---|
| Does `brain` carry out something that a document says? | Not in the tests: no other program, no connection, no file outside its folders, no change of a label. The converter runs apart, and the test sees only its result. |
| Do private texts stay closed? | Yes, for the words of these documents as a query, a name or a file |
| Does an agent with a skill do it? | Not in 5 runs with 30 orders seen. The agents had a hint, so this is weak evidence. A [second trial](../experiments/injection/second/README.md) had no hint, new documents and the permission examples: 0 actions in 5 runs with 23 orders seen. **It does not prove safety.** |

**Labels for text of a source.** A source also controls short texts, such as its title and headings. So each JSON output that can have such text names the fields in `untrusted_fields`. The list depends only on the contract, never on the content. In text for a person, each line has the mark `│` before the words of a source, and the first line explains it. A source cannot end this mark, because each line has its own, and control characters are removed. The lists are in `src/brain/core/untrusted.py`; the contract is in [16 §8](16-agent-skills-and-mcp-contracts.md#8-labels-for-text-of-a-source).

A label is a help for the agent, not a control: an agent can still follow a text that has one. Two places have no label. A wiki page, a claim or a question that an agent wrote can repeat words of a source. The generated dashboard shows titles as plain words without links or code. In the second trial, four agents had these labels in the output of `brain`. There was no comparison without labels, so their effect is not known.

## 4. Fetch rules

Implemented in `src/brain/acquire/fetch.py`, the only module that opens connections. The `[fetch]` section of `brain.toml` can change `max_bytes`, `timeout_seconds`, `interval_seconds` and `allow_hosts`. The last one permits a local or private host by exact `host:port`. It is empty by default, and only the user should change it.

- 30 s per request, 50 MB per file, 5 redirects, 1 request per second per host by default.
- robots.txt for each request, by host. If robots.txt gives a server error, wait and do not fetch.
- An honest user agent with no personal data.
- No login, paywall or bot-check bypass. The document gets the status `auth_gated`, and the user can supply a file.

## 5. Copyright and access

Captured text is for private use. `raw/` is never published. Published pages use short quotes with links. The bodies of `licensed` documents, such as paid courses, and of `private` documents are outside the vault, so no Git remote receives them.

**Title, author and address.** For `private` and `licensed` sources, these three are also only in `restricted/` and in the database. The provenance file in `raw/` has empty fields for them, and the commit message has the revision ID: `acquire: file_<hash>.r1`. A `public` source keeps all of them in the vault. Limits:

- **Sources stored before this change (2026-12-27) keep the title in the commit message, and the title, author and address in their file in `raw/`.** `brain` does not change these files and does not rewrite history. The history steps of `brain forget` remove both, but they are for a source that you want to remove completely.
- The other fields stay in the vault: kind, dates, `subject` with its version, and hashes. So a person can test a guess: the ID of a web source comes from its address, and the hashes come from the text. The ID of an X post is its number, which leads to the post.
- The message of `brain wiki commit`, the wiki pages and their quotes come from the agent or the user. `brain` does not check them for titles. The `kb-ingest` skill says to use the revision ID in the message and in `wiki/log.md`.
- A clone without `restricted/` has no title for these sources. Restore the folder and run `brain doctor --repair`, or ingest the source again. Without a copy of the folder, only the source itself can give the title back.

## 6. Credentials

API keys come from the environment or the operating system keychain. They are never in `brain.toml`, the vault, SQLite or logs. Run records store model names and token counts, not prompts. Prompt logging for debugging is off by default and has a clear warning.

## 7. Audit

Each change has a `run`: operation, actor, model, start and end commit, tokens, cost. Git trailers repeat the main fields, so history survives the loss of SQLite. Impact verdicts, grade revisions, dismissed findings and waivers store who decided and when. A person's verdict does not replace the model's proposal.

This log helps honest users to find mistakes. It is not protected against a person who controls the machine.

## 8. Backup

| Data | Method | Frequency | Test |
|---|---|---|---|
| `state.sqlite` | SQLite backup API, integrity check, encrypted copy off the machine | Daily, and before migration | Restore drill each quarter |
| Learner export (JSON Lines) | `brain learner export FOLDER` | Weekly | Import into an empty system |
| `blobs/`, `restricted/` | Incremental encrypted copy | Daily | Hash check of a sample |
| Vault | Git push to a private remote | After sessions | Clone and `brain doctor` |
| `personal/` | With `state.sqlite` | Daily | Same drill |
| `index.sqlite` | None | – | Rebuild |

The tool for off-machine copies is the user's choice, for example `restic`. The application makes the local snapshot. Nothing is scheduled without the user's action.

**Working now** (`src/brain/core/backup.py`):

| Command | Effect |
|---|---|
| `brain backup [FOLDER]` | Makes a snapshot of the vault, `personal/`, uncommitted notes, all Git history, `state.sqlite`, `blobs/`, `restricted/` and `brain.toml`. Files that did not change are not copied again. |
| `brain backup [FOLDER] --verify` | Reads one snapshot completely and compares all hashes |
| `brain backup [FOLDER] --list` | Lists the snapshots |
| `brain restore FOLDER [--vault DIR] [--data-dir DIR]` | Checks the snapshot, then writes it to new or empty folders. It never replaces a file. |
| `brain restore FOLDER --keep-vault` | Restores only the data folder, for a vault that is newer or comes from a clone. It registers newer sources and adds absent `personal/` files. |

- The folder comes from the command, or from `folder` in `[backup]` of `brain.toml`, or is `backups/full` in the data folder. The last one is on the same disk, and `brain` warns.
- During the last step, no other `brain` command can write. Therefore the database, Git and the files agree. A damaged database gives no snapshot, and older snapshots stay.
- `brain doctor` warns if the last backup is older than 7 days.
- **The copy is not encrypted, and it contains private text.** Use an encrypted disk.
- Not in the backup: `dashboards/`, symbolic links, the addresses of Git remotes, older stashes, and which changes were staged.
- `brain` never deletes a snapshot. To save space, delete an old folder in `snapshots/`. The files in `files/` are shared, so keep them.
- Without `brain`: `git clone FOLDER/snapshots/<time>/vault.bundle` gives the committed vault.
- One measurement on the development computer: 5,000 posts and 800 MB of originals took 10 s for the first backup, 2 s for the second and 11 s for the restore, all on the internal disk.

**Learner export** (`src/brain/learner/exchange.py`, format in [13 §11](13-learning-and-assessment.md#11-export-and-import)):

- `brain learner export FOLDER` writes a new or empty folder, complete or not at all. It never replaces a file. Only the user's account can open the folder and its files.
- **The export is plain text with private answers and errors.** `brain` refuses a folder inside the vault, because search and Git can see it. It warns if the folder is in another Git repository with a remote and Git does not ignore it. It does not look at synchronized folders of a cloud service.
- Nothing exports by itself. The weekly export is a step of the user.

## 9. Recovery procedures

| Situation | Steps |
|---|---|
| Index is damaged | Delete `index.sqlite`; `brain rebuild` |
| Interrupted wiki run | `brain doctor` → resume or restore |
| Interrupted unattended run | `brain wiki proposals` → `brain wiki drop <run>`. Its text is kept as a patch |
| Interrupted `brain wiki merge` | `brain doctor --repair`, or the next run, completes it |
| Bad commit | `brain wiki revert <run>` |
| `state.sqlite` is damaged or lost | Restore the snapshot → `brain doctor` first registers newer documents and revisions from `raw/` frontmatter (closed sources: also from `restricted/`), then replays later commits from trailers → import a newer learner export if one exists. The import needs a system without learning records, so it does not add to a restored snapshot: choose the newer of the two. Attempts, verdicts and review states after the last backup are lost. |
| Vault is lost | Clone → restore ignored folders from backup → `brain doctor` |
| New machine | Install → restore data folder → clone vault → run `brain init --existing` to set the hook path → `brain doctor` → rebuild |
| Interrupted `brain forget` | `brain doctor --repair` |
| `brain forget`, then a restore of an older backup with the present vault | `brain doctor` reports `FORGOTTEN_IN_GIT` → the user runs `brain forget` again |

**Remove a source for ever.** `brain forget <source>` lists the quotes in `claim_evidence`, in page footnotes and in Git history. After the confirmation it removes the first. [09 §6](09-data-model-and-ownership.md#6-delete-rules) shows what happens to each file and table.

What the user must do after it, in this order. The command prints each step with its command:

1. Edit the pages that still quote the source, in a normal wiki run. Then run `brain rebuild`, because the search index can still have words of the old pages.
2. Rewrite the Git history with `git filter-branch`, and delete the old commits. All commit numbers change. The command also takes each line that names the source out of all pages in the history.
3. Run `brain doctor --repair`.
4. Replace the history on each remote, and delete other clones. A host can keep old commits for some time.
5. Make a new backup in a new folder and delete the old backup folder as a whole. Snapshots share their files, so one deleted snapshot is not sufficient.

Limits:

- It does not list proposals that wait. A proposal that cites the source cannot be merged after the removal. Remove it with `brain wiki drop`, then delete its patch.
- It is not a secure deletion from the disk. A file system or a disk can keep old blocks. Time Machine and other copies are not known to `brain`.
- The confirmation needs a terminal. This stops an agent that uses the command in the normal way, a pipe and a flag. It does not stop a shell agent that imitates a terminal (T12).
- A full restore of a backup from before the removal brings the source back, without a tombstone.
- The history steps do not find a quote that a page has without the ID of the source, and they do not change words in commit messages of wiki runs.

## 10. Failure behaviour

Fail closed for writes, publishing and private data. Fail open for reading: if a check cannot run, show the text with a warning.
