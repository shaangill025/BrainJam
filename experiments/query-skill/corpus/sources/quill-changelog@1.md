# Quillfeather changelog

## 3.4

- The configuration key `lane_cap` replaces `max_lanes`. The old key is ignored without a warning.
- The attic is new. Messages that nobody reads are no longer deleted at once.

## 3.3

- The command `quill drain` stops the intake and waits until all lanes are empty.
- The status page moved from port 7117 to port 7291.

## 3.2

- A server accepts at most 640 lanes. Earlier versions had no limit.
