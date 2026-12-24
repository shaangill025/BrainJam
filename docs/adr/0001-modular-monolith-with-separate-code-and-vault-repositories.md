# ADR-0001 — Modular monolith with separate code and vault repositories

Status: Accepted, 2026-12-23. Retains v0.4 ADR-01

## Context

One user and one machine need no process boundaries. Code history and knowledge history have different readers.

## Decision

One Python package `brain` with seven internal modules (`core`, `acquire`, `wiki`, `retrieve`, `learner`, `currency`, `project`). Modules call each other only through their public interface. The vault is its own Git repository.

## Consequences

Simple installation. Boundaries need a conformance test, because the language does not enforce them.

## Reconsider when

A second user or a second machine writes at the same time.
