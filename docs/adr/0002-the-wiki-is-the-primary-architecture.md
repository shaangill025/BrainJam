# ADR-0002 — The wiki is the primary architecture

Status: Accepted, 2026-12-23. Supersedes v0.4 invariant 8

## Context

v0.4 makes the index primary and the wiki a result. This reverses the Karpathy pattern (see 03).

## Decision

Agents read `index.md` and wiki pages first. Search locates pages and evidence. Synthesis exists only in Markdown.

## Consequences

The product works with no database. Answer quality depends on wiki quality, so coverage gaps must be visible.

## Reconsider when

Wiki-first loses to hybrid retrieval on the evaluation set for covered questions.
