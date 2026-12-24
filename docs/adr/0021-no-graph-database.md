# ADR-0021 — No graph database

Status: Accepted, 2026-12-23. New

## Context

The four graphs in the brief are logical models. Spike S5 resolved the longest path (change to claim to competency to project) in ordinary SQL.

## Decision

Links between pages live in Markdown. Links that code must follow live in relational tables. The index derives a link table for navigation.

## Consequences

One store to back up. Deep graph algorithms are not available.

## Reconsider when

A needed query has more than four recursive hops and misses its latency target.
