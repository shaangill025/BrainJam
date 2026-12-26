# Test of the claim rules on real releases

Question: does `brain claim list --recheck` name the claims that a new release makes wrong, and how many others does it name?

Result, 2026-12-24: **the rules fail the limit of the design on the independent library.** They found 17 of 24 affected claims (71%). The design needs 85% to continue without a change ([20 §2](../../docs/20-architecture-4-validation-experiment.md)).

| Set | Affected claims found | False alarms | Correct alarms |
|---|---|---|---|
| httpx 0.27.2 to 0.28.1, 60 claims | 6 of 6 | 14 of 54 | 6 of 20 |
| **Uvicorn 0.34.3 to 0.58.0, 72 claims (holdout)** | **17 of 24** (95% interval 0.51 to 0.85) | **23 of 48** (0.34 to 0.62) | **17 of 40** (0.29 to 0.58) |

| Rule alone, Uvicorn | Found | False alarms |
|---|---|---|
| `quote_gone` | 12 of 24 | 8 of 48 |
| `section_signal` | 2 of 24 | 8 of 48 |
| `changelog_term` | 15 of 24 | 13 of 48 |
| `quote_gone` or `changelog_term` | 16 of 24 | 17 of 48 |
| Baseline: any change in the page | 24 of 24 | 45 of 48 |
| Baseline: the section changed | 14 of 24 | 16 of 48 |

A second test with the present program and another library is in [PYDANTIC.md](PYDANTIC.md): it found 25 of 25.

## What it shows

These points were seen after the run. They are ideas for new rules, not tested results.

1. **All 7 missed claims have their quote in the changelog.** For claims with a quote in a documentation page, the rules found 19 of 19 in both libraries, with 33 false alarms in 90. For claims with a quote in a changelog, they found 4 of 11. The old entry stays, and a new entry such as "Drop support for Python 3.9" has no code name.
2. **Names that are common in a library make noise.** One entry with `client.request()` marks each claim with a `client` example.
3. **`section_signal` is weak.** In both libraries together, it added 1 affected claim and 7 false alarms that no other rule had.
4. **The first 15 claims were not typical.** They gave a precision of 0.56. The 45 httpx claims that were written without a look at the new release give 1 correct alarm in 11.

## Method

1. The rules were frozen at commit `b0acd5b`. They were not changed after that.
2. The library was drawn from Starlette, Pydantic and Uvicorn with the number of that commit modulo 3. The pair is the newest stable release and the newest one that is at least 18 months older.
3. One agent wrote the claims H and V from the old release only. It did not know the rules. For Uvicorn, another agent wrote the claims T about facts that changed, because a blind sample has few of them.
4. Two agents with different models labelled the shuffled claims from the source code, with [LABELS.md](LABELS.md). They did not see the rules, the result or each other. They agreed on 60 of 60 and on 68 of 72 (kappa 0.88). The four others were decided from the source before the run and are marked in the label file.
5. Claims and labels were committed before the first run. `score.py` stops if they differ from the frozen ones.

Eight claims about contributing and sponsorship, and five that had the quote of another claim, were removed before the labels existed.

## Limits

- 24 affected claims, not the 30 that the design asks for. The intervals are wide.
- The claims T are chosen because something changed near them. Real notes have fewer affected claims, so real precision is lower: for the blind Uvicorn claims it was 4 of 18.
- Writers and labellers are models from one company. The person who wrote the rules, also a model, decided the four disputes. No person has checked a label yet: see [SAMPLE.md](SAMPLE.md).
- No claim has an `applies` range, and no model interprets the alarms.
- The changelog file of Uvicorn 0.58.0 ends at 0.54.0. Later changes are only on GitHub, so a change after 0.54.0 can be missing for every method.
- A model that compares the two releases was tested later on the same claims, and it was better: [MODEL.md](MODEL.md).
- `score.py` calls the rules directly. It does not make wiki pages.

## Run again

Two of the three rules were removed after this test. To repeat it, use the commit that has both the rules and this program: `git worktree add ../rules aefc2f2`. The present code gives other numbers.

The releases are not in this repository. Unpack the two tags of `encode/httpx` or `Kludex/uvicorn`, then:

```bash
uv run python experiments/claim-rules/score.py uvicorn OLD_ROOT NEW_ROOT
```

A change of the rules needs a new library for its final score. These two sets are now known.
