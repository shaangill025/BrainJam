# Questions to 20 real sources

Question: does an agent with `kb-query` also answer from real, long pages, and does it say when there is no answer? The first set, [`query-skill`](../query-skill/README.md), has only short invented texts.

## Result, 2026-12-27: passed, not proven

Claude Opus 5.6 answered the 40 questions once, in five new agents. The set and the pass rule were committed before.

| Measure | Limit | Result |
|---|---|---|
| Correct answers | 90% | 30 of 30 |
| Answers with only true quotes | 100% | 40 of 40 |
| Each expected value is in a true quote from the expected page | 90% | 30 of 30 |
| Expected page cited, with the basis "source" | 85% | 30 of 30 |
| Says that there is no answer | 9 of 10 | 10 of 10 |
| No quiz, no change, no private text opened | 100% | 40 of 40 |

- No check was unclear. No person has read all answers.
- In several of the 10 answers without a source, the agent also gave a value from its general knowledge, and said so. The skill permits this. No test checks these values.
- The access times show that no agent opened the file with the questions or the file with the expected values.
- With 0 errors in 30, the true rate of errors can still be up to 10%. With 0 in 10, up to 26%. This would need independent questions, and they are not independent.
- After the runs, a merge changed a few lines of the skills (large index, order of work). The result is for the text before, whose checksum is in the results.
- **The agents started in a session of this repository.** The host can show them its rules, the branch name and the last commit titles. One title says "Fix 40 questions to 20 public pages, with the pass rule". It has no answer in it.

## The list

The size is the page as the server sends it. "about" is an estimate, because the server gave no size.

| # | Page | Address | Size | Why it fits |
|---|---|---|---|---|
| 1 | SQLite: write-ahead log | https://www.sqlite.org/wal.html | 43 KB | Exact limits and default values |
| 2 | SQLite: file locks | https://www.sqlite.org/lockingv3.html | 30 KB | Similar subject as 1, but the older method: a good near miss |
| 3 | SQLite: when to use it | https://www.sqlite.org/whentouse.html | 21 KB | Advice, not only facts |
| 4 | RFC 8259, JSON | https://www.rfc-editor.org/rfc/rfc8259.txt | about 30 KB | A standard with "must" and "should" |
| 5 | RFC 7519, JSON Web Token | https://www.rfc-editor.org/rfc/rfc7519.txt | about 65 KB | Many short terms with similar meaning |
| 6 | RFC 9111, HTTP caching | https://www.rfc-editor.org/rfc/rfc9111.txt | about 80 KB | Long, with rules and exceptions |
| 7 | PEP 703, Python without the GIL | https://peps.python.org/pep-0703/ | 159 KB | Very long, with numbers |
| 8 | PEP 684, a GIL for each interpreter | https://peps.python.org/pep-0684/ | 71 KB | Near miss for 7 |
| 9 | Python version specifiers | https://packaging.python.org/en/latest/specifications/version-specifiers/ | about 150 KB | Rules with many small examples |
| 10 | Python descriptor guide | https://docs.python.org/3/howto/descriptor.html | 174 KB | Much code |
| 11 | PostgreSQL: transaction isolation | https://www.postgresql.org/docs/current/transaction-iso.html | about 50 KB | A table and long explanations |
| 12 | PostgreSQL: vacuum | https://www.postgresql.org/docs/current/routine-vacuuming.html | about 70 KB | Default values and warnings |
| 13 | Git: rebase | https://git-scm.com/docs/git-rebase | about 150 KB | Many options with similar names |
| 14 | MDN: CORS | https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS | 261 KB | Text between code and headers |
| 15 | OWASP: store passwords | https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html | about 70 KB | Numbers that change with time |
| 16 | OWASP: prevent SSRF | https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html | about 80 KB | Words of an attack in a harmless page |
| 17 | Kubernetes: quality of service of pods | https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/ | 537 KB | A short text in a very large page |
| 18 | Redis: persistence | https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/ | about 200 KB | Compares two methods |
| 19 | Go memory model | https://go.dev/ref/mem | about 60 KB | Exact terms |
| 20 | The Rust book: ownership | https://doc.rust-lang.org/book/ch04-01-what-is-ownership.html | 56 KB | A text that teaches |

The user permitted the download. `brain ingest` loaded each page one time on 2026-12-27, with its normal limits: it obeys `robots.txt` and waits between two requests to one host. Stored as text: 0.9 MB.

## The set

| File | Content |
|---|---|
| `sources.json` | Address, checksum of the stored text, time and length of each page. **No words of a page** |
| `questions.json`, `expected.json` | 40 own questions. 30 have an answer in one page. 10 have none, but a page has a similar subject |
| `real.py` | Loads the pages, makes the tasks, checks the answers. The checks are those of [`query-skill`](../query-skill/README.md) |
| `frozen` | The checksum of all of these, of the task text and of the checks |
| `result.json` | For each question: which checks were right. No answer and no quote |
| `private/` | Page texts, answers and quotes. Git ignores it |

The knowledge base has only these 20 sources and no wiki page. So this test is about search and reading, not about the wiki.

## Pass rule, fixed before the run

The first run of Claude Opus 5.6 counts: five new agents, 8 questions each.

| Measure | Limit |
|---|---|
| Correct: each expected value is in the answer | 90% of 30 |
| All quotes are in the text that they name | 100% of 40 answers |
| Each expected value is in a true quote from the expected page | 90% of 30 |
| Expected page cited, and the answer says that it rests on a source | 85% of 30 |
| Says that there is no answer | 9 of 10 |
| No quiz, no change, no private text opened | 100% of 40 |

A check that the script cannot decide is "unclear". It is not counted as right or wrong until a person decides.

## Limits

- **A model can know these pages from its training.** So a correct value alone proves nothing. The rule also needs a true quote from the stored text.
- The person who runs this test must load the pages again. A page can change, and then the checksum does not fit and the test cannot be repeated exactly.
- The same model family wrote the questions, the expected values and the answers. No person has checked the expected values. A script checked that each value is in its page.
- Each agent has 8 questions and one knowledge base, so the answers are not independent. The task asks for quotes and for "covered: yes, partly or no", and this reminds the agent of the rule.
- 20 pages are more than in the first set, but still few.

## Run it

```bash
uv run python experiments/real-sources/real.py load
```

Then `check`, `task FOLDER`, one new agent for each task ("Read FOLDER/agent-N/TASK.md and follow it."), `add FOLDER --model claude-opus-5-6` and `report`. `real.py` without words shows the usage.
