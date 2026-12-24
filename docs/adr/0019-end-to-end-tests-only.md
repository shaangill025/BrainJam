# ADR-0019 — End-to-end tests only

Status: Accepted, 2026-12-23. New. User instruction.

## Context

The user requires E2E tests and no unit tests.

## Decision

All tests run the `brain` command or an MCP server against a temporary vault and real SQLite and Git. Fakes exist only at the network edge (a local HTTP server) and at the model edge (recorded responses). Module independence is tested by running each operating mode with other modules disabled.

## Consequences

Tests survive refactoring. Failures are harder to locate, so commands emit structured run records.

## Reconsider when

The user changes the instruction.
