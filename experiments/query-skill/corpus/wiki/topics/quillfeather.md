---
id: pg-quillaaa
type: topic
title: Quillfeather
summary: A message queue on one computer: how long it keeps messages, and its limits
domain: software
status: active
updated: 2026-12-20
subjects: [app:quillfeather]
---
# Quillfeather

Quillfeather is a message queue that runs as one program on one computer.

- It keeps unread messages for 9 days. Then it moves them to the attic, where they stay for 26 more days.[^1][^2]
- A message can have at most 384 KiB. A larger one is refused with the code QF-413.[^3][^4]
- It stops the intake when less than 11 percent of the disk is free, and starts again at 14 percent.[^5][^6]

See also [[quillfeather-acknowledgement|Acknowledgement]] and [[quillfeather-throughput|How fast is it?]].

[^1]: [[{quill-manual@2}|Quillfeather 3 manual]] — "Quillfeather keeps messages that nobody has read for 9 days."
[^2]: [[{quill-manual@2}|Quillfeather 3 manual]] — "After this time it moves them to the attic. The attic keeps them for 26 more days."
[^3]: [[{quill-manual@2}|Quillfeather 3 manual]] — "The largest message has 384 KiB."
[^4]: [[{quill-manual@2}|Quillfeather 3 manual]] — "The server refuses a larger one with the code QF-413."
[^5]: [[{quill-operations@1}|Running Quillfeather in production]] — "Quillfeather stops the intake when less than 11 percent of the disk is free."
[^6]: [[{quill-operations@1}|Running Quillfeather in production]] — "It starts again at 14 percent."
