---
id: pg-k3v7hq2m
type: topic
title: HTTPX client configuration
summary: "How timeout, TLS and transport settings fit together, and what 0.28 changed"
domain: python-networking
status: active
updated: 2026-12-23
subjects: ["pkg:pypi/httpx"]
---
# HTTPX client configuration

A client object holds the settings for all its requests. Two groups matter most in production: how long to wait ([[httpx-timeouts]]) and whom to trust ([[httpx-tls-trust]]).

**What 0.28 changed.** Trust configuration changed. Timeouts did not. Two older arguments, `proxies` and `app`, are gone:

- The `proxies` argument does not exist in 0.28 and later.[^1] [class:: sourced] [applies:: pkg:pypi/httpx >=0.28] ^clm-prxgn2ak

In our comparison, only the changelog states the removal of `proxies`. The documentation pages do not mention it.

See also [[custom-ca-options]].

[^1]: [[res_90e02e416dbb.r1|HTTPX changelog 0.28.0]] — "The deprecated `proxies` argument has now been removed."
