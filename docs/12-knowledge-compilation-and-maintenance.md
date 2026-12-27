# 12 — Knowledge Compilation and Maintenance

## 1. Compile means "integrate"

An ingest run reads one source and improves the pages that it affects. It does not generate pages again.

```text
ingest skill (one source, attended):
  1 read the revision; read index.md; find pages with the same subject or linked terms
  2 tell the user the main points: new, confirmed, contradicted, qualified
  3 plan edits: list pages with a reason for each; prefer existing pages
  4 begin; edit only the needed paragraphs; keep examples and notes; add citations
  5 write contradictions to questions/, with both sides
  6 update index.md; append to log.md
  7 check; correct; commit
  8 report pages changed, pages created and items left open
```

Limits per run: 15 pages and 3 new pages. The agent asks before it passes a limit. The 15 comes from Karpathy's observation of 10–15 pages per source.

### Working now: the wiki run (`src/brain/wiki/run.py`)

| Command | Effect |
|---|---|
| `brain wiki begin --op OP` | Saves the user's unsaved text in `wiki/`, `notes/` and `learning/` as a `human` commit. Opens the only run. Stops if that text looks like it has a key or token. |
| `brain wiki status` | Shows the open run and the changed files. A run stays open until `commit` or `abort`, so a new session can continue it. A separate `resume` is not necessary. |
| `brain wiki commit -m MSG FILE…` | Checks exactly the named files in a separate Git index, then moves the branch in one step. Only `wiki/` and `learning/` are permitted. |
| `brain wiki abort FILE…` | Saves the changes as a patch in the data folder, then puts back the last commit |
| `brain wiki revert RUN` | Undoes one run with a new commit. If later work depends on it, nothing changes. The log keeps both entries. |
| `brain wiki mark-agent COMMIT` | Says that an agent made this commit under the user's name |
| `brain wiki split-index` | Divides a large index by domain ([10 §8](10-wiki-schema-and-vault-structure.md#8-indexmd-and-logmd-at-scale)) |
| `brain wiki proposals`, `merge RUN`, `drop RUN` | For the work of unattended runs ([§3](#3-batch-synthesis)) |

**What stops a commit**

- An error of `brain wiki check`, or no new entry in the log.
- A changed file that the agent did not name. It is probably an edit of the user.
- Another commit that changed the same file during the run.
- **A line of the user that would be lost or changed.** Git blame finds the author. A line is an agent's line only if its commit has a `Brain-Run` trailer or was marked. A line that only moved is not lost, and it stays protected after the move. Spacing and the `updated` date are ignored.
- More than 15 pages or 3 new pages.
- **New words of a `private` source**: a line that names one, or 8 or more words in a row that are also in one. Each model that reads the wiki sees them, and Git keeps them. Words that the page had before cause no question.

The last three need the user's approval. The code for `--approve` belongs to exactly these changes: one more edit makes it invalid. `brain` cannot see who types it, so the agent must ask. The commit gets the trailer `Brain-Approved: yes`.

**Limits.** If the agent and the user edit the same file during a run, the program cannot separate their lines. After `revert`, a restored line of the user counts as an agent's line. The comparison with private sources finds equal words. It does not find a summary in other words.

### Working now: the claim registry (`src/brain/wiki/claims.py`)

The text of a claim lives in its page. SQLite holds its state, its history and its evidence. `brain` always computes the registry from the pages of the last commit. So a commit, an undo, a hand edit and a replay after a stop all use the same step, and that step can run again without effect.

| Command | Effect |
|---|---|
| `brain claim list` | Lists the claims with page, state and evidence. Filters: `--state`, `--source DOC or REV`. |
| `brain claim list --recheck` | Only claims under review, and claims whose quote is not in the newest revision of its source |
| `brain claim show CLAIM` | One claim with its history |
| `brain claim set CLAIM STATE` | `under_review`, `current`, or `retired` for a claim that is no longer in the wiki |

| Event | State |
|---|---|
| A new claim has `[supersedes:: clm-…]` | The old claim becomes `superseded` |
| A run removes the claim | `retired` |
| A person removes the claim by hand | No change. `doctor` reports `CLAIM_MISSING` until somebody puts it back or confirms with `brain claim set`. |
| The claim or its former role returns, for example after `revert` | The last active state, `current` or `under_review` |

`wiki commit` and `wiki revert` report the claims that they added, reworded, superseded, retired or restored.

**Limits.** The program cannot see if a new wording changed the meaning; the report shows the reworded claims, so that the agent can look at them. `--recheck` compares exact words: a quote can stay while the text around it changes, and a quote can disappear while the statement stays true. It finds a change only after the source was ingested again. `brain` cannot see who types `claim set`, so the history shows `command`.

## 2. Create or update

| Situation | Action |
|---|---|
| Source changes or contradicts an existing page | Always update the page or open a question |
| Source only repeats known facts | Add a citation if it is stronger evidence. Otherwise make no edit. |
| New concept that meets ADR-0007 | Create a page |
| New concept that does not meet it | Mention it in a related page |
| One normative source corrects a page | Update at once. No threshold applies. |

## 3. Batch synthesis

**Working now** (`src/brain/wiki/proposal.py`, 2026-12-27). A run that nobody watches ends as a proposal. The user decides about it. `brain` starts no model: the user starts a host agent with the MCP profile `author` ([16 §5](16-agent-skills-and-mcp-contracts.md#5-mcp-server)). There is no other way to such a run, and no command for it.

```mermaid
flowchart LR
  B[wiki_begin] --> W[Worktree and branch proposal/RUN] --> S[wiki_submit: all checks] --> P[Proposal waits]
  P --> M[brain wiki merge: diff, all checks again] -->|the user agrees| C[Commit in the vault, claims in the registry]
  P --> D[brain wiki drop: kept as a patch]
```

| Rule | How |
|---|---|
| The open vault does not change | The run works in `proposals/<run>` of the data folder. An attended run at the same time is not blocked. |
| Only the work of the run counts | `brain` commits only files that the run wrote through the tools, with exactly that text. Other files, links, hooks and Git settings in the worktree have no effect. |
| No copy of a source | The worktree contains only `wiki/`. A copy of `raw/` would survive `brain forget`. |
| One start of the server is one run | A second `wiki_begin` is refused, so an agent cannot get new limits |
| A run that did not end | `brain doctor` and `brain wiki proposals` show it. Nothing continues it. `drop` keeps its text as a patch. |

**Limits.** They are in `[unattended]` of `brain.toml`. The server reads them once at its start. No tool and no change of the file during the run can raise them.

| Setting | Default | What counts |
|---|---|---|
| `max_sources` | 5 | Each source that the run opens or newly cites. Results of a search do not count. |
| `max_minutes` | 30 | From the start of the server |
| `max_cost_usd` | 5 | One run |
| `max_cost_usd_month` | 25 | All unattended runs that started in this month, also removed ones |
| `usd_per_million_in`, `usd_per_million_out` | 4, 20 | The prices of your model. Set them. |

After a limit for time or cost, only `wiki_submit` works, so finished work is not lost. 15 pages and 3 new pages are a fixed limit here.

**The cost is an estimate.** `brain` sees only what passes through its tools. It counts 3 bytes as one token, and for each call it counts the complete text so far again, as a host without a cache pays it. It does not see hidden thinking, the prompt of the host, or work that uses no tool. Use the limit of the model provider also.

**The merge.** `brain wiki merge RUN` works only for a person at a terminal. For a pipe, an agent or `--json` it shows the changes and changes nothing.

1. It refuses while an attended run is open. It saves unsaved text of the user first.
2. It tests that the branch is as the run left it, and that it changes only pages and index files in `wiki/`.
3. It joins the changes with the present wiki, and does all checks on the result. A conflict or an error stops it.
4. It shows the complete diff. The user types `merge`. If lines of the user would be lost, or there are new words of a private source, the user must type a code that belongs to exactly this result.
5. It makes one commit. Only now the claims go into the registry. `brain wiki revert RUN` undoes it.

If the wiki changes between step 4 and step 5, nothing is merged. A stop in the middle is completed by `brain doctor --repair` or by the next run.

**What an unattended run cannot do**

| Case | Answer |
|---|---|
| Name a private source in a new or changed line | `PRIVATE_SOURCE`, before the quote is checked. So the answer does not show if the words are right. |
| Write words of a private source without its name | The agent is not told. The user sees a question at the merge. |
| Write, change or remove a line with `[decision:: …]` | `USER_DECISION` |
| Delete a page, write in `learning/`, or write the log | No tool. `brain` writes the entry in the log itself. |

`brain work --synthesize`, which would start a host program by itself, is not built.

## 4. Query promotion

```mermaid
flowchart TB
  R[Useful result] --> E{Does every factual statement have a revision as evidence?}
  E -->|no| M{Can evidence be found now?}
  M -->|yes, add it| R
  M -->|no| H[Hypothesis or question page, or do not keep]
  E -->|yes| P{Page exists?}
  P -->|yes| U[Update page]
  P -->|no| N{Useful beyond this question?}
  N -->|yes| C[Comparison or concept page]
  N -->|no| X[Stay in the conversation]
  U --> G[Normal transaction]
  C --> G
```

**Against circular evidence**

1. The commit gate accepts only revisions as evidence for `sourced`.
2. Model answers, wiki pages and `personal/` files cannot become documents. The `file` connector rejects paths in the vault. A clipped page whose text matches a wiki page becomes a finding.
3. A synthesis cites the base revisions, not only another synthesis.
4. Statements from model knowledge get the class `judgment` or `hypothesis`, or stay out.

These rules stop direct loops. They do not stop an external website that repeats model output. Source authority and human judgment remain necessary.

## 5. Lint

| Rule | Basis | Severity |
|---|---|---|
| L01 Broken link. L02 Page not in index. L03 Duplicate ID. | deterministic | error |
| L04 Quote not in the revision. L05 `raw/` file changed. | deterministic | error |
| L06 `sourced` claim without evidence | deterministic | error |
| L07 Generated text cited as evidence | deterministic | error |
| L08 Orphan page. L09 Page over 300 lines. | deterministic | warn |
| L10 Claim cites a revision that is not the latest | deterministic | info |
| L11 High-value source not synthesized for 30 days | deterministic | info |
| L12 Learner data in `wiki/` (forbidden keys) | deterministic | error |
| L13 Monitored document not checked in time | deterministic | warn |
| L14 Statement without a footnote and without a class | deterministic | warn if it is new or changed, otherwise info |
| S01 Contradiction between pages | llm | warn |
| S02 Conclusion not supported by its citation | llm | warn |
| S03 Duplicate concept. S04 Inconsistent terminology. | llm | info |
| S05 Missing prerequisite or link | llm | info |
| S06 Learning material uses a superseded claim | deterministic if linked, otherwise llm | warn |

**Working now:** `brain wiki check` tests L01 to L10, L12 and L14, page fields, claim classes, footnotes, the form of the log, and secrets. Each problem has its own code, for example `QUOTE_NOT_FOUND`, and a file and line. `--staged` tests only what the next commit contains; the Git hook of the vault uses it. L11 and L13 are not built.

**Statements without a source** (L14, code `NO_SOURCE`). The rule compares the pages with the last commit, so an agent sees the warning before it commits. Each page gets one warning for its new or changed statements and one note for the old ones. A statement that lost its footnote is new. It never stops a commit. A footnote or a class anywhere in a paragraph, list item or table is sufficient. A footnote in the sentence that introduces a list, or in the parent item, also counts for the items below it. Headings, questions, links alone and text of less than 25 characters are not reported.

The rule sees only the form. It also reports introductions and conclusions that need no source. It does not see a second sentence without a source beside a sentence that has one, and it does not know if a quote supports the statement (S02).

**How a quote is compared** (`src/brain/core/quotes.py`). The text of the revision must equal its recorded hash. Then the words must be there in the same order, with the same letters and punctuation. Only spacing, link targets, bold marks, code marks and the `>` at a line start may differ. If the words are not there, the check shows the closest passage, but never from a private source. `brain quote` does this only with `--private`. `brain quote REVISION "TEXT"` tests one quote and gives its page or section. The check shows that a quote is real. It does not show that the quote supports the statement (S02).

For a derivation, judgment, hypothesis, observation or experiment, the code tests only the class name. A person or an agent must read the reasons.

Semantic lint reads one domain at a time, and only pages that changed since the last pass. An LLM audit is incomplete. One study of a Markdown repository found about 50% of the known stale statements ([R3-28](research/R3-technical-verification.md)). A clean report therefore says "no issue found", not "correct".

**The check by meaning, working now** ([`skills/kb-lint`](../skills/kb-lint/SKILL.md), `src/brain/currency/review.py`, 2026-12-26). It covers S01 to S06. `brain` itself calls no model.

| Step | Command | Who |
|---|---|---|
| 1. Give the pages of one domain that changed, or the study files, at most 10 | `brain review pages [DOMAIN]` | Program |
| 2. Read them and look for problems | – | Agent |
| 3. Store the findings and the pages that were read | `brain review add FILE --model NAME` | Agent |
| 4. Show the list | `brain review list` | Program |
| 5. Decide | `brain review decide FINDING accepted\|dismissed --reason TEXT` | User |

- `add` stores all findings or none. Each place needs exact words from one paragraph of a page in `wiki/` or `learning/`. A contradiction needs two different paragraphs.
- The program refuses a contradiction between claims about the same package whose version ranges have no version in common. Both can be correct.
- A finding has no copy of the words. It has a hash of each paragraph, and the words are read from the page again. If one of the paragraphs changes, the finding is closed.
- **A dismissed finding does not come back** while its paragraphs are the same, also if the model gives another reason or a shorter quote. With new words, it is a new question.
- A page is not given again until it changes. If it changed while the model was reading, it is given again.
- One trial with an agent and an invented wiki of six pages on 2026-12-26: it found the three planted problems (a contradiction, a quote that does not support its statement, an old study file), and it did not report two claims about different versions. One trial says nothing about the number of problems that an agent misses.
- **Limit:** `brain` closes a finding because its text changed, not because the text is correct now.
- The list also has a finding of `brain` itself: two sources with the same text. Pages that could not be read need no decision, so they are only a number (`not_read`), and `--all` lists them. The first real vault had 847 of them, from old bookmarks, and they hid the rest. The dashboard shows how many findings wait.

The application corrects only L01 for renamed pages and L02. All other corrections go through a run.

## 6. Conflicting evidence

Apply these questions in order. Do not select the newest source by default.

1. **Different version or context?** Keep both claims with separate `applies` ranges.
2. **Different authority?** Prefer normative over primary over secondary, and say so.
3. **Can it be tested?** Run a small test and cite it as `experiment`. In the httpx example, a short script settled a conflict between the documentation and the code (S9).
4. **Otherwise** set the page to `disputed` and write a `questions/` page.

## 7. Rollback

`brain wiki revert <run>` makes a Git revert commit and returns the claims in that run to their previous state, which `claim_state_event` holds. Learner evidence that refers to a reverted claim stays. `doctor` lists items that depend on it.
