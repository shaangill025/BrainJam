# ADR-0007 — Page creation and page maintenance use different rules

Status: Accepted, 2026-12-23. Amends v0.4 earned pages

## Context

A threshold of N documents delays corrections (K9).

## Decision

Maintenance: a source that materially affects an existing page always queues an update. Creation: create a page for an explicit request, one normative or primary source of lasting use, a concept needed by two pages, or three substantive sources in bulk import. Everything else is indexed only.

## Consequences

Fewer thin pages. The deferred queue must be visible.

## Reconsider when

Duplicate or orphan page rates pass the limits in 18.
