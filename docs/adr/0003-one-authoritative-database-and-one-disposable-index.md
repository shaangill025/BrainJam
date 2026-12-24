# ADR-0003 — One authoritative database and one disposable index

Status: Accepted, 2026-12-23. Amends v0.4 ADR-02

## Context

v0.4 mixes learner-grade state with rebuildable FTS and vector tables. Backups become large and a corrupt index threatens irreplaceable data.

## Decision

`state.sqlite` holds authoritative records. `index.sqlite` holds pages, chunks, FTS5 and vectors. Deleting `index.sqlite` is always safe.

## Consequences

Small backups and a simple recovery rule. Queries that need both files use `ATTACH`.

## Reconsider when

None expected.
