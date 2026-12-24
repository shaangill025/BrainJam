# ADR-0010 — Lexical search first, optional vectors

Status: Accepted, 2026-12-23. Amends v0.4 ADR-03

## Context

Exact vector search took 33 ms (p50) for 50k chunks and 132 ms for 200k on an M1. Over-fetching lost 84–94% of filtered results (S2). Relevance is untested. Newer models with the same size exist ([R3-11](../research/R3-technical-verification.md)).

## Decision

FTS5 is required. Vectors are a provider that can be absent. Filters use `chunk_id IN (…)`. Model, size and prefix are recorded per index. RRF with k=60 is the starting point.

## Consequences

Works without an embedding service. The default model is an open decision for Phase 4.

## Reconsider when

The corpus passes 150k chunks. Then test binary quantization with rescoring.
