# Baseline: a model compares the two releases

This is B-LLM of [20 §5](../../docs/20-architecture-4-validation-experiment.md). It answers one question: are the candidate rules better than a model that reads both versions and the list of claims?

## Method, fixed before the first run

- The model gets the old and the new documentation, both changelogs, and the claims with their quotes in a new random order. It gets no source code and no labels. The rules had the same input.
- It does not know the rules, the labels, or the share of affected claims.
- Models: one large (Claude Opus 5.6) and one small (Claude Haiku 5.5). First one run each. If the decision below is not clear, three runs each.
- After each run, the files that the model opened are checked. A run that opened another file does not count.

The instruction, equal for all runs:

> A person has notes about a Python library. Each note is a claim that was correct for the old release, with a quote from the old documentation. Decide for each claim if the person must correct it or add to it for the new release: the behaviour, default, name, argument, limit, requirement or way to do it changed; it was removed; or it is now deprecated. A claim is not affected if it is still correct, also if the documentation removed or rewrote the text. Answer "affected", "unaffected" or "uncertain" for each claim, with the evidence in one sentence.

`uncertain` counts as an alarm, because a person must look at the claim.

## Decision, fixed before the first run

The limits come from 20 §2. The Uvicorn set decides. The httpx set is information only, because models know this release from their training and it has only 6 affected claims.

| Result of the model on Uvicorn | Decision |
|---|---|
| Finds at least 17 of 24, with a precision of at least 0.37 (the rules have 0.42) | The candidate rules have no value as they are |
| Finds fewer than 17, or has a lower precision | The rules stay a candidate, and they need a better version and a new holdout |
