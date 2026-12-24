# ADR-0008 — Git is the transaction log for the wiki

Status: Accepted, 2026-12-23. Amends v0.4 ADR-04

## Context

Hooks are not cloned and `--no-verify` bypasses them (S6). Files, Git and SQLite cannot share one transaction.

## Decision

`brain wiki begin` snapshots human edits and opens a run. The agent edits files. `brain wiki check` validates. `brain wiki commit` commits with trailers, then updates SQLite. `brain doctor` compares the vault HEAD with recorded commits and repairs SQLite from Git. The hook calls the same check as a convenience.

## Consequences

No proposal format to invent. Recovery is `git restore`. A person can still bypass the gate, and `doctor` reports it.

## Reconsider when

Two agents must write at the same time often.
