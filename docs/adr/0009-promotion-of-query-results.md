# ADR-0009 — Promotion of query results

Status: Accepted, 2026-12-23. New

## Context

Karpathy treats feedback as essential. v0.4 omits it (K10). Uncontrolled promotion creates circular evidence.

## Decision

A result is promoted on request or when the agent proposes it with a reason. It must cite evidence revisions or carry a non-factual class. Wiki pages and model output can never be the evidence of a `sourced` claim.

## Consequences

Knowledge compounds without self-support. Some useful answers will be lost.

## Reconsider when

Users approve more than 90% of proposals for a month. Then relax the review.
