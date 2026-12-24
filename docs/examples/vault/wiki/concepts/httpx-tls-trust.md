---
id: pg-w4c2tzn6
type: concept
title: HTTPX TLS trust
summary: "How the client chooses trusted certificates, before and after 0.28"
domain: python-networking
status: active
updated: 2026-12-23
subjects: ["pkg:pypi/httpx"]
part_of: ["[[httpx-configuration]]"]
---
# HTTPX TLS trust

The client uses the Certifi bundle by default. This is the same before and after 0.28.[^1][^2]

**A custom authority, by version**

- Pass a file path as `verify`.[^3] [class:: sourced] [applies:: pkg:pypi/httpx >=0.18,<0.28] ^clm-vrfstr4p
- A string for `verify` is deprecated and gives a warning. Pass an `ssl.SSLContext`.[^4] [class:: sourced] [applies:: pkg:pypi/httpx >=0.28] [supersedes:: clm-vrfstr4p] ^clm-vrfctx5r

A project that stays on 0.27 can keep the first form. A context also works there. Thus change the code first and the version later.

**Open point.** The documentation and the code disagree about `SSL_CERT_FILE` in 0.28. See [[ssl-cert-file-in-httpx-028]]. Compare the options in [[custom-ca-options]].

[^1]: [[res_c084f1f1e397.r1|HTTPX docs 0.27.2: SSL]] — "By default, HTTPX uses the CA bundle provided by [Certifi](https://pypi.org/project/certifi/)."
[^2]: [[res_c084f1f1e397.r2|HTTPX docs 0.28.1: SSL]] — "By default the [certifi CA bundle](https://certifiio.readthedocs.io/en/latest/) is used for SSL verification."
[^3]: [[res_c084f1f1e397.r1|HTTPX docs 0.27.2: SSL]] — "If you'd like to use a custom CA bundle, you can use the `verify` parameter."
[^4]: [[res_90e02e416dbb.r1|HTTPX changelog 0.28.0]] — "The `verify` argument as a string argument is now deprecated and will raise warnings."
