---
id: pg-7k2m6qxa
type: concept
title: HTTPX timeouts
summary: "Default timeout and the four timeout types"
domain: python-networking
status: active
updated: 2026-12-23
subjects: ["pkg:pypi/httpx"]
aliases: [httpx defaults]
part_of: ["[[httpx-configuration]]"]
---
# HTTPX timeouts

HTTPX sets a timeout on every request.[^1]

- The default is to raise `TimeoutException` after 5 seconds of network inactivity.[^2] [class:: sourced] [applies:: pkg:pypi/httpx >=0.18] ^clm-tmdflt25

**Mechanism.** There are four timers: connect, read, write and pool. The read timer limits the wait for *one chunk*, not for the whole response.[^3]

- A slow server that sends a small chunk every 4 seconds can keep a request open without limit under the default settings. [class:: derivation] ^clm-slwdrp37

Steps: the read timer applies to each chunk (premise: the read rule above). Four seconds is less than the limit of five. Thus no timer ends the request. A total limit needs separate code.

**Failure mode.** A pool timeout means that your own process has no free connection. It does not show that the server is slow.

[^1]: [[res_d971caabd13a.r2|HTTPX docs: Timeouts]] — "HTTPX is careful to enforce timeouts everywhere by default."
[^2]: [[res_d971caabd13a.r2|HTTPX docs: Timeouts]] — "The default behavior is to raise a `TimeoutException` after 5 seconds of network inactivity."
[^3]: [[res_d971caabd13a.r2|HTTPX docs: Timeouts]] — "The **read** timeout specifies the maximum duration to wait for a chunk of data to be received"
