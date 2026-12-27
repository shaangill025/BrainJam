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
| Python | `uv.lock`, `poetry.lock`, pinned `requirements.txt` | PEP 440 (`packaging`) | 2 fixture (`uv.lock`), 8 |
| JavaScript | `package-lock.json`, `pnpm-lock.yaml` | npm semver | 2 fixture (`package-lock.json`), 8 |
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

- Only `uv.lock` (version 1) and `package-lock.json` (versions 1 to 3), at the top of a registered folder. Nothing is run or written there. One command reads more: `brain learner code` reads committed files for a session that names the project ([13 §12](13-learning-and-assessment.md#12-learn-a-codebase)).
- A link is not followed, also not inside the folder. A file above 20 MB is not read.
- Stored: the folder path and its name, package names and versions, the lock file name, and the state and date of the scan. The path is necessary for the next scan. It is in the database and in its backups, but not in a learner export.
- A version from a Git address, a local folder or a link is stored as `?`, because it says nothing about a release. The address is not stored.
- A new scan replaces the old one. If a file cannot be read any more, its old versions are deleted.

**Rules for an honest answer**

| Case | Answer |
|---|---|
| The lock file of this ecosystem is missing, damaged, too large, a link or in an unknown format | `unknown` |
| The file was read completely, and the package is not in it | `not_relevant` |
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
| `Bug fixes` below one of these | The version of the heading above. It is stored when `brain` compares the revisions. |
| `Python 3.14 support` in a changelog of `httpx`; `Version 0.28.0 beta 1` | None: no guess |
| `Bug fixes` below a pre-release | None. A check needs one name for a release. |

The name must be the name of the package. If only `brain project map` says which package a source is about, use it before the refresh: the parts below such a heading do not get a version later.

**First real pages, 2026-12-26.** The project is this repository (20 packages). The changelogs of `pytest` and `pypdfium2` were stored without their newest entry, and then as they are now. Before the correction, `pypdfium2` was correct, and each answer for `pytest` was `unknown`, because `pytest` writes its name before the version and has parts such as "Bug fixes" in each release. The invented changelogs did not have this form. After it, both are correct for a project with the new version and for one with the old version. These are two changelogs, so other forms can still give `unknown`.

An open check with a version gets its urgency from the projects each time that `brain` reads the checks. Without a version it stays `now`.

## 5. Project page

`wiki/projects/<name>.md` holds purpose, architecture decisions, assumptions and links to concepts. An architecture decision can link tracked claims. If one of them is affected, the decision appears under "decisions to reconsider". The application does not change it.

The page never contains secrets, internal URLs or source code from the project. Lock data stays in SQLite.

## 6. Limits

- A lock file shows that a package is present. It does not show that the project uses the changed function.
- The answers are as old as the last scan. Each answer has the date.
- Only the top of the folder is read. For a repository with several projects, register each folder.
- `package-lock.json` can be an old file beside another package manager. `brain` does not see this.
- A `uv.lock` that was cut exactly between two packages looks complete.
- A package from a private registry with the name of a public one counts as the public one.
- A correction in an older release line (a backport) is not known: only the order of the versions counts.
- Behaviour can also depend on configuration, platform and transitive packages.
- Code search for the changed identifier is a possible later step (ADR-0014).
