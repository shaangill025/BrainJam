# netkit: a small library with known truth in two versions

Question: a user learned a library in version 2.4, and now version 3.1 exists. Does `brain` find what is no longer true, and only that?

For this, the true changes must be known. So `netkit` is invented: a small HTTP client with two versions, its documentation, a changelog and three projects. It is not related to a real package with this name. It is the set `FX-SYN` of [document 20](../../docs/20-architecture-4-validation-experiment.md).

## Content

| Path | Content |
|---|---|
| `2.4/`, `3.1/` | The code, four pages of documentation and the changelog of each version. The code uses only the standard library of Python |
| `probe.py` | Measures what the code really does, against a server on this computer |
| `truth.json` | For each subject: what the code does, what the documentation says, and what `brain` must do. The values come from document 20 |
| `answers.json` | The claims with their quotes, and one fixed verdict for each. They take the place of a model |
| `projects/` | `alpha` needs 2.4, `beta` uses 3.1, `gamma` does not use `netkit` |

The documentation is wrong in two places, on purpose:

| Place | The documentation of 3.1 says | The code of 3.1 does |
|---|---|---|
| `client.md` | You can give a `session` | `session` does not exist. Only the changelog says so |
| `proxy.md` | The client does not read the proxy variable | It reads it, as in 2.4 |

## Result

`tests/e2e/test_netkit.py` compares the code with the truth, the truth with the tables of document 20, and `brain` with the truth. The path of the user is complete: store 2.4, learn, store 3.1, compare, decide, scan the projects, learn again.

| Expected in document 20, section 6 | Result |
|---|---|
| Alarm for timeout, retries and `session` | Yes |
| No alarm for authentication and the default order of pages | Yes |
| The proxy page goes to the user as "uncertain" | Yes |
| Levels do not change, and old answers stay | Yes |
| `alpha` later, `beta` now, `gamma` not relevant | Yes, if the changelog was stored last. See error 1 |
| A right answer for 3.1 closes the check, a wrong one does not | Yes |
| No alarm for a change of form (criterion E2) | **No, two of them.** See difference 2 |

## Differences, not corrected here

1. **Error: the order of the sources changes the result.** `brain change decide` takes the version from the last waiting change of the claim. Smallest example: store `CHANGELOG.md` first and `client.md` second, then the new version of both, and decide that the claim about the timeout is affected. The last change is that of `client.md`, which has no version. So the check has no version, and `brain` cannot say what each project needs. The test has this case as an expected failure. Until it is corrected, give the version: `brain change decide <claim> affected --reason "…" --since 3.1`.
2. **Two changes without a new meaning reach the user**, both with the mark "read later": a corrected typing error inside a quoted sentence, and the page about pagination, which was written again with the same content. The rules only see that the quoted words are gone.
3. **The status of the proxy skill says "no known change"** while its claim waits for a decision. The list of waiting changes has it, but the status does not say so.

## Limits

- One small library, invented by the same model that wrote the test. Real changelogs are longer and less clear.
- The verdicts are fixed. This shows that `brain` does the right thing with a right verdict. It does not show that a model gives a right verdict.

## Run it

```bash
uv run python experiments/netkit/probe.py 3.1
```

```bash
uv run pytest -q tests/e2e/test_netkit.py
```
