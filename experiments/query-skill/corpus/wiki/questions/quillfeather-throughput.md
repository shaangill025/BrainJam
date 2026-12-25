---
id: pg-quillaac
type: question
title: How many messages per second does Quillfeather deliver?
summary: Two load tests of version 3.4 disagree
domain: software
status: disputed
updated: 2026-12-20
---
# How many messages per second does Quillfeather deliver?

Two people measured [[quillfeather|Quillfeather]] 3.4 with the same load.

- M. Osterby measured 84,300 messages per second.[^1]
- R. Tallis measured 51,700 messages per second and could not confirm the first number.[^2]

The settings were different: Tallis switched `sync_each` on, and Osterby left it off. It is open if this explains all of the difference.

[^1]: [[{bench-osterby@1}|Quillfeather under load]] — "The server delivered 84,300 messages per second for one hour."
[^2]: [[{bench-tallis@1}|A second look at Quillfeather]] — "The server delivered 51,700 messages per second for one hour."
