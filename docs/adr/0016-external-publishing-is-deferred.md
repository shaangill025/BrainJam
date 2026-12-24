# ADR-0016 — External publishing is deferred

Status: Accepted, 2026-12-23. Retains v0.4 ADR-05, defers ADR-06

## Context

The Notion API facts in v0.4 are correct ([R3 C1–C4](../research/R3-technical-verification.md)). Publishing adds a leak path and no core value.

## Decision

No publishing before Phase 8. When built, it uses an allow-list of page IDs, never includes `personal/`, `learning/` or `raw/`, and refuses pages that cite `private` or `licensed` evidence without approval.

## Consequences

Requirement kept, risk delayed.

## Reconsider when

The user needs a shared page.
