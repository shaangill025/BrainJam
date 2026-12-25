---
id: pg-pellamaa
type: concept
title: The leader in the Pellam protocol
summary: How a Pellam group notices that its leader is gone
domain: software
status: active
updated: 2026-12-20
---
# The leader in the Pellam protocol

In Pellam, a leader sends a sign of life every 130 milliseconds.[^1] A follower starts an election after 5 missing signs.[^2] So a group notices the loss of its leader after about 0.65 seconds.

[^1]: [[{pellam-spec@1}|The Pellam protocol, draft]] — "A leader sends a sign of life every 130 milliseconds."
[^2]: [[{pellam-spec@1}|The Pellam protocol, draft]] — "A follower starts an election after 5 missing signs."
