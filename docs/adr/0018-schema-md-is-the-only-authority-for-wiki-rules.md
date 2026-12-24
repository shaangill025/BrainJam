# ADR-0018 — SCHEMA.md is the only authority for wiki rules

Status: Accepted, 2026-12-23. New

## Context

Today, three schema files and five skill files repeat paths and rules.

## Decision

`SCHEMA.md` holds the rules. `AGENTS.md` holds a short start guide and points to it. `CLAUDE.md` contains one line, `@AGENTS.md`. Skills hold workflows and refer to the schema by section. `brain.toml` holds paths and limits. Code enforces the parts marked **enforced**.

## Consequences

One place to edit. Agents must follow one link.

## Reconsider when

A host stops reading `AGENTS.md`.
