# ADR-0012 — Separate learner dimensions, FSRS for recall items only

Status: Accepted, 2026-12-23. New

## Context

One score hides the reason for a problem. FSRS predicts recall of one item, not skill or currency ([R1-07](../research/R1-learning-science.md)).

## Decision

Report demonstrated level, highest level, recall schedule, evidence age, evidence count and currency as separate fields. Use `py-fsrs` defaults for recall items. Use a fixed ladder of 7, 30 and 90 days for competency checks.

## Consequences

Clear explanations. More fields to display.

## Reconsider when

At least 512 eligible reviews exist. Then compare fitted parameters with defaults and a moving average.
