---
id: pg-quillaab
type: concept
title: Acknowledgement in Quillfeather
summary: What happens to a message that a worker does not acknowledge
domain: software
status: active
updated: 2026-12-20
subjects: [app:quillfeather]
---
# Acknowledgement in Quillfeather

A worker of Quillfeather must acknowledge each message. Without an acknowledgement, the message becomes visible again after 45 seconds, and another worker can get it.[^1] So a slow worker can cause double work.

[^1]: [[{quill-manual@1}|Quillfeather 3 manual]] — "A message without an acknowledgement becomes visible again after 45 seconds."
