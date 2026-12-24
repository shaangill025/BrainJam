---
id: pg-t6n2yra4
type: question
title: Does HTTPX 0.28 read SSL_CERT_FILE?
summary: "Documentation and code disagree"
domain: python-networking
status: disputed
updated: 2026-12-23
subjects: ["pkg:pypi/httpx"]
part_of: ["[[httpx-tls-trust]]"]
---
# Does HTTPX 0.28 read SSL_CERT_FILE?

**Side A, documentation 0.28.1:** the package does not read the variable by itself.[^1]

**Side B, test:**

- HTTPX 0.28.1 reads `SSL_CERT_FILE` when `verify` is true and `trust_env` is on. [class:: experiment] [applies:: pkg:pypi/httpx ==0.28.1] ^clm-sslexp3t

Procedure: set `SSL_CERT_FILE=/nonexistent.pem`, then create `httpx.Client()`. Environment: httpx 0.28.1, Python 3.13, macOS, 2026-12-23. Result: `FileNotFoundError`. Script: spike S9 in the project repository (`experiments/spikes/s9_ssl_cert_file.py`).

**What would settle it:** a statement from the maintainers, or a later release that changes the code or the page.

**Until then:** pass an explicit SSL context. Then the variable has no effect on trust.

[^1]: [[res_c084f1f1e397.r2|HTTPX docs 0.28.1: SSL]] — "the `httpx` package does not automatically pull in [the environment variables"
