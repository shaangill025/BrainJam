# ADR-0015 — MCP profiles separate capabilities

Status: Accepted, 2026-12-23. Extends v0.4 invariant 9

## Context

Adaptive attacks defeat delimiter defences more than 95% of the time ([R3-32](../research/R3-technical-verification.md)). This system holds private data and reads hostile text.

## Decision

Three server profiles: `read`, `author`, `learn`. No profile offers shell, network or free file access. `author` writes only to an isolated worktree, and a person merges the result. Learner data exists only in `learn`. Delimiters stay as a minor layer.

## Consequences

An injected instruction has few tools to use. Attended sessions in a full coding agent remain a residual risk.

## Reconsider when

None.
