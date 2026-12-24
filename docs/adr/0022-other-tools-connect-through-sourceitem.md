# ADR-0022 — Other tools connect through SourceItem

Status: Accepted, 2026-12-24. New. User decision.

## Context

The user needs X bookmarks and wants to use open-source tools such as xarchive. Such tools change often, use many languages, and some need the browser session of the user.

## Decision

`brain import` reads the output of a tool. A reader for xarchive exports (schema 1 and 2) is built in. Each other tool gives `SourceItem/1` lines, as a file or from a command that the user adds to `brain.toml`. `brain` does not install tools, include their code, or handle their sign-in.

## Consequences

A new tool needs a small converter and no change in `brain`. If a tool stops working, files that were exported before still work. A configured command runs with the rights of the user, so agents must not add one. Rules of a site, such as the terms of X, apply to the tool and are the choice of the user.

## Reconsider when

Three or more tools need the same converter, or a tool needs two-way communication.
