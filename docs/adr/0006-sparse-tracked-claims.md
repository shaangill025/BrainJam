# ADR-0006 — Sparse tracked claims

Status: Accepted, 2026-12-23. New. Uses v0.4 ADR-04 span check.

## Context

Full claim extraction is costly and fragile. Research finds that claim splitting adds noise ([R3-31](../research/R3-technical-verification.md)). Section flags alone cannot say what a learner must recheck.

## Decision

Prose stays free. A statement gets a claim ID only if it is version-sensitive, or an assessment item depends on it, or it is in dispute. The claim text lives in Markdown with a block ID. SQLite stores the registry, evidence and review state.

## Consequences

Low cost and high value per claim. Coverage is partial, so reports must say which competencies are not monitored.

## Reconsider when

Phase 2 shows no gain over section-level flags. Then remove claims.
