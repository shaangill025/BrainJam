# ADR-0004 — Immutable source revisions

Status: Accepted, 2026-12-23. Supersedes v0.4 invariant 4. New.

## Context

v0.4 has no revision model (K3) and lets re-extraction edit raw files (K4). The crawler overwrites old pages (F7).

## Decision

Each body that differs from the latest one, or each new extractor output, is a new `revision` with its own file `raw/<kind>/<doc_id>.r<N>.md`. Rows and files never change. Triggers and the commit gate enforce this.

## Consequences

Citations stay valid. Storage grows with change. Old revisions leave the default search scope.

## Reconsider when

Raw text for one volatile source passes 100 revisions.
