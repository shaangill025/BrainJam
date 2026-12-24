# ADR-0005 — Document identity and merge

Status: Accepted, 2026-12-23. Amends v0.4 merge rule

## Context

Merging on equal body text joins unrelated short posts (K1). Deleting the losing row breaks citations (K2).

## Decision

Merge only when the canonical URL or a redirect target is the same. Equal text creates a hint for review. The losing row stays and points to the surviving document with `merged_into`. Its URLs become `document_alias` rows. Revisions do not move, because they are immutable. Readers follow `merged_into`.

## Consequences

Some duplicates remain. That is safer than a wrong merge.

## Reconsider when

The duplicate rate harms search results.
