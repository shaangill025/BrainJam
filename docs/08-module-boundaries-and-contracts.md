# 08 — Module Boundaries and Contracts

## 1. Logical capabilities and code modules

The brief lists eight logical modules. Seven code modules implement them. Research and tutoring are agent skills on top of module interfaces, because their work is interpretation and dialogue.

| Logical capability | Code module | Skill |
|---|---|---|
| Acquisition and extraction | `acquire` | – |
| Persistent wiki | `wiki` | `ingest`, `lint` |
| Retrieval and evidence | `retrieve` | – |
| Research and synthesis | uses `retrieve`, `wiki` | `query` |
| Learning and tutoring | uses `learner` | `tutor`, `study-material` |
| Assessment and learner model | `learner` | `tutor` |
| Competency maintenance | `currency` | `relearn` |
| Project intelligence | `project` | `relearn` |
| Shared services | `core` | – |

```mermaid
flowchart TB
  currency --> learner
  currency -. optional .-> project
  currency --> acquire
  retrieve --> core
  wiki --> core
  acquire --> core
  learner --> core
  project --> core
  currency --> core
```

Dependency rules: `core` imports no module. `learner`, `wiki`, `acquire`, `retrieve` and `project` do not import each other. Only `currency` combines modules. Any other combination happens in the CLI or in a skill. The MCP server (`mcp`) runs the functions behind the commands, and imports only `core` and `currency`.

Two shared services are in `core` for this reason: the registry of documents and revisions, and quote verification. `wiki` needs both, also when `acquire` and `retrieve` are disabled. A module gives `core` its own `doctor` and replay function when it starts, so `core` does not import the module.

## 2. Module contracts

### core
| | |
|---|---|
| Responsibility | IDs, paths, configuration, connections, migrations, runs, jobs, budget, audit, backup, `doctor`, revision registry, quote verification |
| Interface | `open_state()`, `new_id(kind)`, `start_run(op, actor)`, `finish_run()`, `enqueue()`, `lease()`, `safe_path(root, path)`, `register_revision()`, `verify(quotes)`, `register_repair(module, function)` |
| State | `meta`, `run`, `job`; tables `document` and `revision` (`acquire` writes them through `register_revision()`; `doctor` can fill them from `raw/`) |
| Side effects | Files inside the data folder |
| Failure | Refuses to start if the schema version is newer than the code |

### acquire
| | |
|---|---|
| Responsibility | Fetch, archive, extract, identify, revise, crawl, refresh |
| Accepts | URL, file, folder, export file, crawl scope |
| Produces | `document`, `revision`, `raw/*.md`, blobs, `IngestResult` |
| Interface | `ingest(source) -> IngestResult`, `crawl(seed, scope, dry_run)`, `refresh(filter) -> [RevisionPair]`, `set_triage(doc, state)` |
| State | `document_alias`, `document_link`, `collection*`, and the document fields for triage and refresh |
| Required | HTTP client, HTML and PDF extractors |
| Optional | Docling, yt-dlp, Playwright |
| Side effects | Network requests, new files in `raw/` and `blobs/` |
| Replace | A new connector emits `SourceItem`. A new extractor implements `extract(bytes, mime) -> Body`. |
| Failure | Failure of one item does not stop a batch. The status explains why. |

### wiki
| | |
|---|---|
| Responsibility | Vault transaction, structural checks, claim registry, index and log rules, deterministic lint |
| Accepts | Edited Markdown files in the vault |
| Produces | Git commits, `claim`, `claim_evidence`, `finding` |
| Interface | `begin(op, workspace)`, `check()`, `commit(message)`, `abort()`, `merge(run)`, `revert(run)`, `lint()`, `set_claim_state()` |
| State | `wiki/`, `learning/`, `SCHEMA.md` (Markdown); `claim*`, `finding`, `publication` |
| Required | Git, `core` |
| Optional | `acquire`. Without it, a person puts files in `raw/`, and `core` registers them from their frontmatter. |
| Replace | The vault is plain files. Any editor or tool can replace this module. |
| Failure | A failed check leaves files in place and commits nothing |

### retrieve
| | |
|---|---|
| Responsibility | Index, search, read |
| Interface | `search(query, layer, filters, k)`, `read_page(id)`, `read_evidence(rev_id, locator)`, `rebuild()` |
| State | None authoritative. `index.sqlite` is derived. |
| Required | SQLite FTS5 |
| Optional | sqlite-vec with an embedding provider |
| Replace | Another engine implements the same calls |
| Failure | No vectors: lexical results with `mode: "lexical"`. No index: agent uses `index.md` and file search. |

### learner
| | |
|---|---|
| Responsibility | Competencies, items, attempts, policy, schedules, misconceptions, plans, export |
| Interface | `context(topic)`, `add_competency()`, `add_item()`, `record_attempt()`, `record_intervention()`, `revise_grade()`, `status()`, `due(minutes)`, `resume(session)`, `export()` |
| State | All learner tables; `personal/` notes |
| Required | `core` only |
| Package | `fsrs` (MIT) for recall items |
| Replace | JSON Lines export is the exit path. A policy is a pure function with a version name. |
| Failure | An incomplete session keeps all recorded attempts |

### currency
| | |
|---|---|
| Responsibility | Section comparison, candidates, verdicts, impact, reassessment, coverage report |
| Interface | `scan(pair)`, `candidates(change)`, `decide(change, claim, verdict, basis, reason)`, `impact(change)`, `open_reassessments()`, `waive(reassessment, reason)` |
| State | `change_event`, `claim_impact`, `reassessment` |
| Required | `acquire`, `wiki` claim registry, `learner` |
| Optional | `project` |
| Side effects | Sets claim state and the version range of items through the owner's interface. Never writes levels. |
| Failure | No model: candidates stay as `candidate`. Nothing is marked affected. |

### project
| | |
|---|---|
| Responsibility | Read dependency versions |
| Interface | `add(path)`, `scan()`, `report()`, `remove()`, `applicability(change)` |
| State | `project`, `project_dependency`; `project:` and `package:` in `meta` |
| Side effects | None in the project folder |
| Failure | An unknown lock format returns `unknown`, never "not affected" |

## 3. Shared contracts (version 1)

JSON Schemas are in [`schemas/contracts.schema.json`](schemas/contracts.schema.json). Every message has `"contract": "<name>/1"`. A reader ignores unknown fields. Removal or a new meaning needs version 2. `untrusted_fields` names the fields that a source controls ([16 §8](16-agent-skills-and-mcp-contracts.md#8-labels-for-text-of-a-source)).

| Contract | Producer → consumer | Purpose |
|---|---|---|
| `SourceItem/1` | connector → acquire | One captured unit and its outbound links |
| `IngestResult/1` | acquire → agent | Revision, outline, status, related pages, other sources with equal text |
| `EvidenceRef/1` | all | `(rev_id, quote, locator)` |
| `SearchHit/1` | retrieve → agent | Hit with layer, locator, revision, untrusted text |
| `Attempt/1` | tutor → learner | Scored answer. `learner` adds the grader type and the "observed" label. |
| `CompetencyStatus/1` | learner → agent | Separate dimensions |
| `ImpactDecision/1` | agent or user → currency | Verdict with basis and reason |
| `SessionState/1` | learner ↔ any host | Portable resume state |

## 4. Operating modes

| Mode | Modules enabled | Minimum dependencies | Works | Does not work |
|---|---|---|---|---|
| A Acquisition only | core, acquire | Python, HTTP and extractors | Archive, revisions, refresh | Synthesis |
| B Markdown wiki only | none | Text editor | Read, edit, navigate | Checks |
| C Wiki with an agent | none, or core and wiki | Host agent, Git | Ingest, query, lint by skill. Gate if `brain` is installed. | Large-scale search |
| D Wiki, acquisition, retrieval | + acquire, retrieve | SQLite FTS5 | Full research | Learner history |
| E Standalone tutor | core, learner | Host agent, one file | Socratic session with records | Corpus links |
| F Learning from the wiki | C + learner | – | Sessions based on pages | Change tracking |
| G Competency maintenance | core, acquire, wiki, learner, currency | – | Impact and reassessment | Project urgency |
| H Full | all | – | Everything | – |

**Conformance test.** For each mode, a test installs the package, disables other modules in `brain.toml`, runs the mode's scenario, and checks that no table or file of a disabled module changed. For mode B, the test deletes the application data and checks that links resolve and that every citation shows its quote in plain text.

### Graceful degradation

| Missing part | Result |
|---|---|
| LLM | Read, lexical search, deterministic lint, refresh and candidates still work |
| Embedding provider | Lexical search |
| `index.sqlite` | Index navigation and file search. `brain rebuild` restores it. |
| `state.sqlite` | Wiki is readable. Learner history is lost without a backup. |
| Git | Read-only use. Commands that write to the vault stop. |
| Network | All local functions. Refresh reports "not checked". |
| learner module | Research works. Tutor skill can run without records and must say so. |
| currency module | Tutoring works. Currency shows `not_monitored`. |
