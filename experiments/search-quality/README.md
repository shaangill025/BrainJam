# Quality of the search

Question: does the search of `brain` find the right page or source, and is a vector search necessary? This is BL-37 of [22](../../docs/22-prioritized-engineering-backlog.md), and it decides BL-38.

## Result

**The keyword search is sufficient on this set. No vector search is built.** Measured on 2026-12-26, with no model and no download.

| Measure | Target | `brain`, 21 sources | `brain`, 99 sources | Word count, 99 sources |
|---|---|---|---|---|
| Page in the first 5 | 90% | 16 of 16 | 16 of 16 | 16 of 16 |
| Source in the first 10 | 85% | 30 of 30 | 30 of 30 | 27 of 30 |
| Source in the first 5 | – | 30 of 30 | 30 of 30 | 25 of 30 |
| Source is the first | – | 27 of 27 | 27 of 27 | 17 of 27 |

A question that needs two sources counts only if both are found. The three questions of this kind are not in the last row.

**Decision about vectors.** The rule of [18 §4](../../docs/18-evaluation-and-benchmarking.md) keeps vectors only for a gain of at least 5 points in the first 5. Nothing is missing here, so no other method can gain. A test with a model would not change this, so the model was not downloaded.

## Method

- The set is FX-QA from [`query-skill`](../query-skill/README.md): 30 questions with an answer, 9 wiki pages, 21 invented sources. The 10 questions without an answer are left out, because there is nothing to find.
- Each question is the query, word for word. An agent with the skill `kb-query` writes better queries.
- For the second run, the 78 documents of this repository are more sources.
- "Word count" is the simple baseline: the documents with the most different words of the question come first. A person with a text search tool can do this.

```bash
uv run python experiments/search-quality/measure.py EMPTY_FOLDER --noise
```

The results are in `runs/`.

## Limits

- The questions and sources are invented by a model. The names of the products are rare words, and these are easy for a keyword search.
- The other documents are about another subject. A library with many texts about one subject is harder.
- With 0 misses in 30, the true rate of misses can still be up to 10%.
- A question in completely different words than its source is the case where vectors help. This set has few of them.

**What opens this question again:** a real question that the library can answer, but the search does not find in the first 10 results. Write down such a question. Five of them are enough for a new test.
