---
id: pg-m5x3bqd7
type: comparison
title: Ways to trust a custom CA in HTTPX
summary: "`verify` string, SSL context or system store"
domain: python-networking
status: active
updated: 2026-12-23
subjects: ["pkg:pypi/httpx"]
part_of: ["[[httpx-tls-trust]]"]
---
# Ways to trust a custom CA in HTTPX

| Option | 0.27 | 0.28 | Good for |
|---|---|---|---|
| `verify="ca.pem"` | Works[^1] | Deprecated[^2] | Old code only |
| `verify=ssl.create_default_context(cafile=…)` | Works[^5] | Works[^3] | One private CA |
| `truststore` SSL context | Not checked | Documented[^4] | Machines with managed certificates |

- Use an SSL context in new code, also on 0.27. It works in both versions, so the upgrade needs no change. [class:: judgment] ^clm-ctxjdg62

Reason: one form for both versions. Author: agent, not yet confirmed by the user.

[^1]: [[res_c084f1f1e397.r1|HTTPX docs 0.27.2: SSL]] — "If you'd like to use a custom CA bundle, you can use the `verify` parameter."
[^2]: [[res_90e02e416dbb.r1|HTTPX changelog 0.28.0]] — "The `verify` argument as a string argument is now deprecated and will raise warnings."
[^3]: [[res_c084f1f1e397.r2|HTTPX docs 0.28.1: SSL]] — "# Use an explicitly configured certificate store."
[^4]: [[res_c084f1f1e397.r2|HTTPX docs 0.28.1: SSL]] — "to support system certificate stores..."
[^5]: [[res_c084f1f1e397.r1|HTTPX docs 0.27.2: SSL]] — "Alternatively, you can pass a standard library `ssl.SSLContext`."
