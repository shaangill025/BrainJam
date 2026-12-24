# ADR-0013 — Change detection: rules find candidates, people or models interpret

Status: Accepted, 2026-12-23. New

## Context

In spike S3, document-level flags had precision 0.45 and recall 1.0. Vanished quotes alone missed 2 of 5 real changes, because only the changelog announced them. New documentation also contradicted the released code.

## Decision

Rules create candidates from section differences, vanished quotes and changelog terms. An LLM or a person classifies each candidate. In Phase 2 a person confirms every `affected` verdict. Changelogs are monitored sources. The model's proposal and the person's verdict are stored as separate rows.

## Consequences

High recall with bounded cost. Precision depends on interpretation.

## Reconsider when

Human verdicts differ from fewer than 5% of model proposals across 100 cases. Then allow automatic low-urgency verdicts.
