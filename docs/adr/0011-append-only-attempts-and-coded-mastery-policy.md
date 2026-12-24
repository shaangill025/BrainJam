# ADR-0011 — Append-only attempts and coded mastery policy

Status: Accepted, 2026-12-23. New. Formalizes the Socratic rubric.

## Context

A prompt cannot guarantee grading rules. One research summary finds LLM grade accuracy falls from 76% to 57% when the scale grows from 2 to 5 levels ([R1-28](../research/R1-learning-science.md)).

## Decision

The model judges binary criteria. Code derives the level from attempts with policy `p1` (see 13). Each level change stores its reasons and policy version. Attempts cannot be edited or deleted. Corrections are new rows.

## Consequences

Levels can be recomputed and audited. The policy is defensible but not validated.

## Reconsider when

Delayed checks disagree with level 4 in more than 30% of cases.
