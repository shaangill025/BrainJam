# 23 — Open Questions and Risks

## 1. Open questions

"Default" is what the project does if nobody decides.

| ID | Question | Owner | Decide by | Default |
|---|---|---|---|---|
| OQ-1 | May `uv` be installed on this Mac? | User | **Closed 2026-12-23** | Yes. Version 0.14.0 is installed with Homebrew. |
| OQ-2 | Where should the new vault and data folder be? The design does not use the existing Research vault. | User | **Closed 2026-12-23** | Vault: `knowledge/vault` beside this repository, as a separate Git repository. Data: `~/Library/Application Support/brain`. |
| OQ-3 | How will the user get the X bookmark export? | User | **Closed 2026-12-24** | The user chose open-source tools such as xarchive ([ADR-0022](adr/0022-other-tools-connect-through-sourceitem.md)). `brain` reads the export. X terms forbid scraping without consent; the user knows this. The official endpoint `GET /2/users/{id}/bookmarks` ($0.001 for each post, [pricing](https://docs.x.com/x-api/getting-started/pricing)) stays possible as another tool. |
| OQ-4 | Is the existing Research vault imported? | User | After Phase 1 | No import |
| OQ-5 | Does trafilatura keep code blocks and tables well enough? | Spike | **Closed 2026-12-23** | No (S10). The default is `markdownify` with code protection. |
| OQ-6 | Which embedding model: `bge-small-en-v1.5` or `granite-embedding-small-english-r2`? The download needs approval. | B4 test | Phase 4 | **Closed 2026-12-26:** no vectors, see [`experiments/search-quality`](../experiments/search-quality/README.md) |
| OQ-7 | How long do 50,000 embeddings take on this Mac? | Measurement | Phase 4 | **Closed 2026-12-26:** no vectors, see [`experiments/search-quality`](../experiments/search-quality/README.md) |
| OQ-8 | Which provider may read `private` documents? | User | Phase 4 | None |
| OQ-9 | Are personal session notes tracked in Git? | User | Phase 5 | No |
| OQ-10 | Does the Obsidian Git plugin run hooks in the same way on this machine? | Test | Phase 1 | Do not depend on it. The `commit` command is the gate. |
| OQ-11 | Do the host permission templates block what they should on current versions? | Partly answered: yes, for 33 calls in each profile with Claude Code 2.1.296 on macOS ([result](examples/host-permissions/README.md)). Open: Linux, Codex, later versions. | Phase 1 | Say in the documentation that attended sessions are not isolated |
| OQ-12 | What happens to an FSRS schedule when the rule changes? | Decision | Phase 5 | New rule, new item. The old item stops for active versions. |
| OQ-13 | Are check intervals of 7, 30 and 90 days suitable? | Data | Phase 9 | Keep them |
| OQ-14 | Which release pair becomes FX-HOLDOUT? | User or random choice | Phase 2, after rules are frozen | **Closed 2026-12-24:** Uvicorn 0.34.3 to 0.58.0, random choice from three |
| OQ-16 | Does the host's command-line program report token use, so that a cost limit works? | Test | Phase 4 | Limits for sources and minutes only |
| OQ-15 | Which backup tool copies data off the machine? | User | Phase 1 | `brain backup FOLDER` works for any connected disk. The user has not chosen the disk. `doctor` warns. |

## 2. Risks

Probability (P) and effect (E): L, M, H.

| ID | Risk | P | E | Early signal | Response |
|---|---|---|---|---|---|
| RK-01 | The project becomes infrastructure and is not used | H | H | No real source by day 4 | BL-08 comes before the fetcher and the gate. The scope rule in the roadmap. |
| RK-02 | Change interpretation is not precise enough | M | H | E1 fails | Fall back to section-level notes |
| RK-03 | A plain long-context model does the impact job as well | M | H | B-LLM equals the system | Drop tracked claims. Keep the attempts. |
| RK-04 | Alert fatigue | M | H | More than 20% "not relevant" | Fewer monitored subjects, weekly digest |
| RK-05 | LLM grading passes fluent wrong answers | H | H | FX-GRADE | Binary criteria, objective evidence for level 4, dispute |
| RK-06 | Targeted relearning gives no benefit | M | M | Phase 9 | Use normal review. Keep the wiki. |
| RK-07 | Prompt injection through an attended coding agent | M | H | Strange tool calls | Host permissions ([examples](examples/host-permissions/README.md)), diff review, no unattended shell. First test: [`experiments/injection`](../experiments/injection/README.md) |
| RK-08 | Loss of learner records | L | H | No snapshot for 7 days | Daily snapshot, weekly export, restore drill |
| RK-09 | Recording makes tutoring slow and unnatural | M | M | Sessions stop early | Record at natural points. One command per scored answer. |
| RK-10 | Tracking claims becomes a burden | M | M | More than 5 per page | Track only tested or volatile statements |
| RK-11 | Synthesis cost grows | M | M | Monthly cost over the limit | Selective synthesis, limits |
| RK-12 | A platform product adds the same features | H | M for a product, L for personal use | Vendor releases | Keep local, open formats. Do not build for sale now. |
| RK-13 | sqlite-vec changes its format before 1.0 | M | L | Release notes | The index is disposable. Lock the version. |
| RK-14 | X, YouTube or a site changes | H | L | Failures by host | Connectors are separate. Files always work. |
| RK-15 | A tracked page is reorganized, and most quotes break | M | M | More than 40% of sections change | One page-level review |
| RK-16 | The system gives false confidence in a skill | M | H | Failed 30-day checks | Show counts. Report level 4 pass rate. |
| RK-17 | The wiki repeats a wrong source | M | M | Contradiction findings | Authority labels, tests, revert |
| RK-18 | Git becomes slow with a very large `raw/` | L | M | Slow status command | Exclude bulk sources from Git |

## 3. Hypotheses that are not facts

| Statement | Status |
|---|---|
| Claim-level tracing gives fewer false alarms at equal recall | Not confirmed. On the Uvicorn holdout, the rules found 17 of 24 affected claims with 23 false alarms in 48. A flag on the section found 14 with 16. A large model that read both releases found 20 with 3. On Pydantic, the model with the task of the program found 25 of 25 with 7 in 74, and lost quotes alone found 16 with 26. |
| Targeted relearning is more efficient | Hypothesis. No direct study was found. |
| Assistance labels improve prediction of later performance | Hypothesis (H4) |
| No current product traces a source revision to a demonstrated personal competency | Our search found none. This is absence of evidence. |
| A shared root cause explains errors in different subjects | Must be tested for each case |

## 4. Limits of this design work

- The skillsllm.com page gave a description, not a specification. The GitHub repository was the source for Tutor Skills.
- No embedding model was downloaded. Embedding speed and relevance were not measured.
- Only one real release pair was tested.
- Host agent permissions, Obsidian and the MCP server were not tested in operation.
- Prices and product features were read on 2026-12-23 and will change.
- An independent review by a second model found 20 problems. The corrections and the parts that it did not cover are in [section 5](#5-independent-review).

## 5. Independent review

A second model reviewed the design on 2026-12-23 with no access to the reasoning behind it. It is the same kind of model as the author, so it can share the same blind spots. It ran several counterexamples against the schema and the policy.

| No. | Problem found | Correction | Checked by |
|---|---|---|---|
| 1 | Answers just after teaching could reach level 4 if the teaching was not recorded | The policy treats missing teaching records as "just taught". New `record_intervention`. | S7 |
| 2 | A tutor could claim a human grade or "observed" | Fields removed from the contract. The application sets them. | Design only |
| 3 | Some attempt columns could be changed, and `REPLACE` could rewrite a row | Triggers on all columns, `recursive_triggers` | S5 |
| 4 | A wrong probe answer lowered the level, against INV-08. One multiple-choice answer restored it. | New probe and recovery rules | S7 |
| 5, 6 | Merge moved immutable rows. A page could not return to an earlier body. | `merged_into`; comparison with the latest revision only | S5 (second part) |
| 7 | An unattended run blocked attended work, and no merge step existed | `workspace`, status `proposed`, `wiki merge` | S5 (lock) |
| 8 | Files written by the application were committed as human text | `ingest` commits its own files | Design only |
| 9 | A restore from an old backup could not replay newer commits | Recovery fields in `raw/`; `doctor` registers revisions first | Design only |
| 10 | Claim succession and revert had no stored history | `supersedes` field, `claim_state_event` | Built and tested (E2E-25, 33, 34) |
| 11 | A person's verdict replaced the model's proposal | Append-only verdicts, waiver reason, target version | S5 |
| 12, 13 | Some tests needed later phases. Scenarios had no pass condition. | Steps marked by phase; pass conditions in 25; new E2E-49 | Document check |
| 14 | `private` text could not be protected in an attended session | Bodies outside the vault; honest limits in T3 | Design only |
| 15, 16 | "No known change" was shown for sources that were never checked. Items became obsolete for all versions. | New status rule; `item.applies`; one reassessment per release | S5 |
| 17, 18 | Hidden dependencies between modules. Missing commands. | Registry and quote check in `core`; commands added | Design only |
| 19 | Spike results were described too strongly | More rules scored in S3; new S9 | S3, S9 |
| 20 | The Phase 1 estimate was too low. The main baseline had no stop rule. | 10–16 days; B-LLM stop rule | Document check |

"Design only" means that the correction is written but not run. Phase 1 to 4 tests must confirm it. The review did not cover the interactive explorer or the external sources.
