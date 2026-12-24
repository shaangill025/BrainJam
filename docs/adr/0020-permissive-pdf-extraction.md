# ADR-0020 — Permissive PDF extraction

Status: Accepted, 2026-12-23. Amends v0.4 extractor table

## Context

PyMuPDF and pymupdf4llm are AGPL or commercial ([R3-06](../research/R3-technical-verification.md)). That blocks a closed-source option later.

## Decision

Default to `pypdfium2`, with page markers. Offer Docling as an optional extractor for tables and layouts. Do not depend on PyMuPDF.

## Consequences

Weaker layout by default. The licence choice stays open.

## Reconsider when

Extraction quality on the PDF fixtures is below the limit in 18.
