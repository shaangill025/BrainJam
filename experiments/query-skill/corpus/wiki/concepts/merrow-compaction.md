---
id: pg-merrowaa
type: concept
title: Compaction in Merrow
summary: When Merrow joins its sorted files, and when a deleted value leaves the disk
domain: software
status: active
updated: 2026-12-20
---
# Compaction in Merrow

Merrow stores keys and values in sorted files, called slates.

- It joins slates when a level holds more than 7 of them.[^1]
- A join uses at most 2 threads, so that readers keep their speed.[^2]
- A deleted value leaves the disk only when the last level is joined.[^3]

Old slates also stay on the disk while a snapshot needs them: see [[merrow-snapshots|Snapshots]].

[^1]: [[{merrow-design@1}|Design notes of the Merrow storage engine]] — "Merrow joins slates when a level holds more than 7 of them."
[^2]: [[{merrow-design@1}|Design notes of the Merrow storage engine]] — "A join never uses more than 2 threads"
[^3]: [[{merrow-design@1}|Design notes of the Merrow storage engine]] — "The value leaves the disk only when the last level is joined."
