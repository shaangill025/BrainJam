# 15 — Temporal and Project Relationships

## 1. Selective bitemporal model

Two questions need two time axes: "when is this true?" and "when did the system know it?". Only three record types carry both.

| Record | Applies (world) | Recorded (system) |
|---|---|---|
| `revision` | `subject_version`, `effective_at` | `observed_at` |
| `claim` | `applies` version range; `valid_from` and `valid_to` for subjects without versions | Git commit of the claim; `state` changes in `claim_state_event.at` |
| `change_event` | `effective_version` | `created_at` |

Ordinary pages, links and notes have no time fields except `updated`. Git answers "what did this page say in May?".

Prefer version ranges to dates. "True for `>=0.18,<0.28`" stays correct when a project does not upgrade. Use dates only for laws, standards, prices and similar subjects.

```mermaid
flowchart LR
  subgraph World
    V1["applies >=0.18,<0.28"] --> V2["applies >=0.28"]
  end
  subgraph System
    O1[r1 observed in January] --> O2[r2 observed in December] --> O3[impact decided] --> O4[learner rechecked]
  end
  V1 -.quoted from.-> O1
  V2 -.quoted from.-> O2
```

## 2. Rules

1. New does not mean correct. A new revision creates candidates only.
2. A superseded claim keeps its range and its evidence.
3. An attempt stores `subject_version`. "Correct for 0.27" is never read as "correct for 0.28".
4. If the effective version is unknown, leave it empty and mark the verdict `uncertain`, or ask. Do not use the observation date as the effective date.
5. A question about the past uses `--as-of <date>`. It selects revisions with `observed_at` before the date and the Git state of the wiki.

## 3. Version matching

`subject` is a package URL, for example `pkg:pypi/httpx`. Version rules differ by ecosystem, so each adapter uses its own library.

| Ecosystem | Lock file | Range rule | Phase |
|---|---|---|---|
| Python | `uv.lock`, `poetry.lock`, `pdm.lock`, `pylock.toml`, `requirements.txt` with exact versions | PEP 440 (`packaging`) | 2 fixture (`uv.lock`), 8 |
| JavaScript | `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml` | npm semver | 2 fixture (`package-lock.json`), 8 |
| Rust, Go | `Cargo.lock`, `go.mod` | Later | – |

A manifest without a lock gives a range, not a version. The result is then `unknown` if the range covers both sides of the change.

## 4. Project applicability

```text
classify(project, change):
  version = locked version of change.subject
  none           -> not_relevant
  unknown        -> unknown (shown, not hidden)
  version >= effective_version -> affects_now
  version <  effective_version -> affects_upgrade
```

| Result | Urgency | Example |
|---|---|---|
| `affects_now` | `now` | `service` uses 0.28.1 |
| `affects_upgrade` | `before_migration` | `legacy` uses 0.27.2. The old claim still applies. |
| `not_relevant` or no project | `when_relevant` | Knowledge changed in the world, but no project uses it |

This gives the distinctions that the brief asks for: changed globally, changed for one version, still applicable here, needed for a migration, needed now. S5 ran this rule with one affected and one unaffected project.

If several projects differ, the highest urgency wins, and the interface lists each project.

**Working now** (`src/brain/project`, `src/brain/currency/applicability.py`), tested with invented projects, and with one real project (2026-12-26, see below):

| Command | Effect |
|---|---|
| `brain project add FOLDER [--name N]` | Registers one folder and reads its lock files |
| `brain project scan [PROJECT…]` | Reads the lock files again. `brain` never does this by itself. |
| `brain project list [PROJECT…] [--packages]` | The folders, the state of each lock file, the packages |
| `brain project remove PROJECT` | Deletes the folder name, path, packages and scan result from the database |
| `brain project map SOURCE PACKAGE`, `map SOURCE --remove` | The user says which package a source is about |

The answers are in `brain change show`, in `projects` of `brain learner recheck list`, and in the reasons of `brain learner due` and `plan`.

**What is read and stored**

- Only the files of the next table, at the top of a registered folder. Nothing is run or written there. One command reads more: `brain learner code` reads committed files for a session that names the project ([13 §12](13-learning-and-assessment.md#12-learn-a-codebase)).
- A link is not followed, also not inside the folder. A file above 20 MB, or with more than 100,000 entries, is not used.
- Stored: the folder path and its name, package names and versions, the lock file names, the state and date of the scan, and the numbers of lines in `requirements.txt` that were not read. The text of these lines is not stored, because an address can have a password. The path is necessary for the next scan. It is in the database and in its backups, but not in a learner export.
- A version from a Git address, a local folder or a link is stored as `?`, because it says nothing about a release. The address is not stored.
- A new scan replaces the old one. If a file cannot be read any more, its old versions are deleted.

**Formats**

| File | Versions of the format that are read | Does it say which packages the project names itself? |
|---|---|---|
| `uv.lock` | `version = 1` | Yes |
| `poetry.lock` | `lock-version` 1.1, 2.0 and 2.1 | No |
| `pdm.lock` | `lock_version` 4.3 to 4.5, also 4.x.y | No |
| `pylock.toml` | `lock-version` 1.0. Other names, such as `pylock.dev.toml`, are not read. | No |
| `requirements.txt` | Lines with one exact version (`name==1.2.3`), also with a condition, extras and hashes | No |
| `package-lock.json` | `lockfileVersion` 1, 2 and 3 | 2 and 3 |
| `yarn.lock` | Yarn 1 (`# yarn lockfile v1`), and Yarn 2 and later (`__metadata` version 4 to 8) | Yarn 2 and later |
| `pnpm-lock.yaml` | `lockfileVersion` 6.0 and 9.0 | Yes |

- Another version of a format is `unknown_format`. No version is guessed, and the answers are `unknown`.
- `yarn.lock` and `pnpm-lock.yaml` have the form of YAML. `brain` has a small reader for the part of YAML that these programs write. Anything else, such as an anchor, a second document or another indent, is `unknown_format`.
- In a lock file, one entry that is not understood makes the whole file `unknown_format`.
- `requirements.txt` is not a lock file. It is used only if the folder has no lock file of Python. Each line without an exact version is reported with its number and the reason: a range, another file (`-r`), an address, or not understood. A range is stored as `?`.
- `requirements.txt` proves that a package is absent only if each entry has an exact version and a hash. Otherwise its state is `partial`, and the answer for an absent package is `unknown`.
- Several lock files of one kind in one folder count together, because `brain` does not know which one is in use. If one of them cannot be read, "with a later upgrade" becomes `unknown`: it can name a newer version.
- A project that was scanned by an older `brain` keeps its answers. The other files are found with the next `brain project scan`.

**Rules for an honest answer**

| Case | Answer |
|---|---|
| The lock file of this ecosystem is missing, damaged, too large, a link or in an unknown format | `unknown` |
| Each file that is there was read completely, and the package is not in one of them | `not_relevant` |
| `requirements.txt` was read in part, and the package is not in it | `unknown` |
| The subject is not `pkg:pypi/…` or `pkg:npm/…`, and the user did not map it | `unknown` |
| The source does not name a version, or the version is not a clear one | `unknown` |
| Several versions of the package | One with the change is sufficient for `affects_now`. If one is unknown and none has the change, the answer is `unknown`. |
| The project has `0.28.0rc1`, and the change is in `0.28.0` | `unknown`: the pre-release can have the change already |
| The version comes from two snapshots of a page (`--subject-version`), and the project is between them | `unknown`: the change can be before or after the version of the project |
| An entry was removed from a changelog | `unknown`: this is not a change in that version |

Python names are compared by the rule of Python (`A_b`, `a-b` and `a.b` are one name). All other names must be equal. The version comes from the same places as for a recheck ([14 §3](14-continuous-competency-intelligence.md)): `--since`, `--subject-version`, or the heading of a changelog.

**Which heading gives a version**

| Heading | Version |
|---|---|
| `0.28.0`, `v0.28.0`, `[0.28.0] - 2026-02-05` | 0.28.0 |
| `httpx 0.28.0 (2026-02-05)` in a changelog of `httpx`, `Version 0.28.0`, `Release 0.28.0` | 0.28.0 |
| `<small>[0.28.0](address) (2026-02-05)</small>`, `<a name="0.28.0"></a>0.28.0` | 0.28.0. HTML tags that only change how a heading looks are not a part of it. |
| `Bug fixes` below one of these | The version of the heading above. It is stored when `brain` compares the revisions. |
| `Python 3.14 support` in a changelog of `httpx`; `Version 0.28.0 beta 1` | None: no guess |
| `Bug fixes` below a pre-release | None. A check needs one name for a release. |

The name must be the name of the package. If only `brain project map` says which package a source is about, use it before the refresh: the parts below such a heading do not get a version later.

**First real pages, 2026-12-26.** The project is this repository (20 packages). The changelogs of `pytest` and `pypdfium2` were stored without their newest entry, and then as they are now. Before the correction, `pypdfium2` was correct, and each answer for `pytest` was `unknown`, because `pytest` writes its name before the version and has parts such as "Bug fixes" in each release. The invented changelogs did not have this form. After it, both are correct for a project with the new version and for one with the old version. These are two changelogs, so other forms can still give `unknown`.

**Several real projects, 2026-12-27.** Two folders of another repository of the user, each with a `yarn.lock`, and three real npm changelogs (`uuid`, `react`, `vite`) in a temporary store. The older entries came first, and then the newer ones.

| Check | Result |
|---|---|
| Answers for the two folders at each release with a version | 158 of 158 are equal to the result of a separate calculation |
| One folder has the change and the other one does not | The urgency is `now`. Without the first folder, it is `before_migration`. |
| No folder has the change | `before_migration` |
| Small releases of `vite` | `unknown` before the correction: 81 of its 98 headings have a `<small>` tag before the version |

A project with only a Python lock file gives `unknown` for each change of an npm package, as the first rule says. This is noise for the user, and the rule is not changed. A `yarn.lock` of Yarn 1 does not say which packages the project names itself, so `brain schedule coverage` leaves such a project out.

An open check with a version gets its urgency from the projects each time that `brain` reads the checks. Without a version it stays `now`.

## 5. Project page

There are two pages. The user, or an agent with the user, writes the first one. `brain` writes the second one.

| Page | Content | In Git |
|---|---|---|
| `wiki/projects/<name>.md` | Purpose, architecture decisions, assumptions and links to concepts | Yes |
| `dashboards/project-<name>-<id>.md` | What `brain` knows about the project. `brain dashboards projects` writes it again ([10 §10](10-wiki-schema-and-vault-structure.md#10-dashboards)). | No |

Lock data stays in SQLite and in the generated page. So a new scan does not make a change in Git.

**A decision** is one line in a page of `wiki/projects/`:

```markdown
- We send all requests through one server, because it writes the audit log. [[httpx-proxies#^clm-tmdflt25]] [decision:: 2026-12-27]
```

| Part | Rule |
|---|---|
| `[decision:: DATE]` | Makes the line a decision. `2026-12-27` or `2026-12-27 14:30`, by the clock of the computer. A date starts at midnight. |
| `[[page#^clm-…]]` | A claim that the decision depends on. It must be in the same line. Several are possible. |
| The project | The file name or the `title` of the page is the name of the registered project. Upper and lower case are equal. |

**When a decision appears under "Decisions to examine again"**

1. A source changed, and the user confirmed with `brain change decide CLAIM affected` that it affects a claim of the decision, or a newer form of this claim.
2. The verdict came after the date of the decision. If the date is missing, not clear or in the future, each verdict counts, and the page says so.

The page shows the claim, the date and the reason of the verdict, the release, and if the project has the change now or with a later upgrade. An alarm of a rule or of a model is only a note. `brain` never says that a decision is wrong, and it never changes the page of the user. To close it, the user keeps or changes the decision, and writes the new date in the line.

**Working now** (`src/brain/currency/projects.py`), tested with invented projects only. The generated page has these parts:

| Part | Content |
|---|---|
| Decisions to examine again, other decisions | See above. A decision without a claim is shown with a note: `brain` cannot see a change. |
| Open changes | The project has the change now, or it is not known: only changes for which a claim waits. The rest is a number, because nothing records that the user saw it. Before an upgrade: all changes of later versions. |
| Packages | The packages that the project names itself, and all that are watched, with the versions in use. The others are a number. If the lock file does not say which is which, all are here. |
| Claims and skills | Claims about these packages or named by a decision, and if their range has the version in use. Skills that require such a claim, or that have a question about the code of the project. The page has no level and no answer. |
| Not known | Files and lines that were not read, packages that nobody watches, claims that are not monitored, sources that nobody compared |

The page has no path of the folder, no source code and no text of a private source. A claim with a private source shows only its ID. A line that looks like it has a key is not shown. The words of a decision are the words of the user: `brain` cannot see if they are private.

`brain project remove` also deletes the generated page. A copy with changes by hand stays, and the command names it.

## 6. Limits

- A lock file shows that a package is present. It does not show that the project uses the changed function.
- The answers are as old as the last scan. Each answer has the date.
- Only the top of the folder is read. For a repository with several projects, register each folder.
- A lock file can be an old one beside another package manager. `brain` does not see this, and uses the versions of both.
- A file that was cut exactly between two packages looks complete. Only `package-lock.json`, `poetry.lock` and `pnpm-lock.yaml` 9.0 show this.
- A package from an address keeps the name that the project gives it in `yarn.lock` 1. This can be another name than its own.
- `poetry.lock`, `pdm.lock`, `yarn.lock` of Yarn 2 and later, and `pnpm-lock.yaml` 6.0 were not compared with a file that the real program wrote.
- A decision is found only by its line. A decision in other words, or in another folder, is not seen.
- The date of a decision is a statement of the user. `brain` does not compare it with Git.
- A package from a private registry with the name of a public one counts as the public one.
- A correction in an older release line (a backport) is not known: only the order of the versions counts.
- Behaviour can also depend on configuration, platform and transitive packages.
- Code search for the changed identifier is a possible later step (ADR-0014).
