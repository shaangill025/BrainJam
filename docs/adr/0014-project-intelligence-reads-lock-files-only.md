# ADR-0014 — Project intelligence reads lock files only

Status: Accepted, 2026-12-23. New

## Context

Full repository analysis is costly and private. Version applicability needs exact versions, not code understanding.

## Decision

`brain project scan` reads lock files and manifests from paths that the user registers. It is read-only and never runs project code. It stores package, version and file name.

## Consequences

Answers "does this change affect this project now?". It cannot say whether the project uses the changed function.

## Reconsider when

Users dismiss more than half of project alerts because the API is unused. Then add an import search.
