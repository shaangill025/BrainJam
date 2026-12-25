# Knowledge

*Fictional example.* The numbers and states are invented. The last line of a real page has a hash, which is left out here.

Made by `brain dashboards` at 2026-12-24 09:00 UTC. It does not update itself. Do not edit it: the next run replaces it, and keeps your version as a copy.

## Needs attention

- 1 claim waits for your decision: under review, or a source change can matter. See: `brain claim list --recheck`
- 2 claims are not compared with the new text of a source. See: `brain change compare`
- 1 source is due for a check. See: `brain schedule list --due`
- 1 source waits to be worked into the wiki. See: `brain dashboards --json`
- 1 address waits for the download. See: `brain work`

## Sources by state

| State | Sources | Meaning |
|---|---:|---|
| captured | 1 | Only the address is known. No text is stored. |
| failed | 1 | The download failed. No text is stored. |
| indexed only | 0 | Stored and in the search, not worked into the wiki |
| queued | 1 | Stored, waits to be worked into the wiki |
| synthesized | 2 | A page quotes its newest text, or a wiki run recorded it |
| set aside | 0 | Stored without useful text, not in the search |

**Waiting for the wiki**, the newest first. Read one with `brain read REVISION`, or see all with `brain dashboards --json`:

- [[raw/changelog/res_90e02e416dbb.r1|HTTPX changelog, 0.28.0 section]]

**Failed downloads**, the newest first. Try them again with `brain work --retry-failed`, or see all with `brain dashboards --json`:

- https：//example.org/old-guide: failed: HTTP 404

## Checks for new versions

| Stored sources | Number |
|---|---:|
| overdue | 1 |
| due | 0 |
| not due yet | 1 |
| not checked: a web page without a schedule | 1 |
| not checked: `brain` cannot fetch it again | 0 |

See them with `brain schedule list --due`. Check them with `brain refresh --due`:

- [[raw/web/res_d971caabd13a.r2|HTTPX docs: Timeouts]]: last checked 2026-12-14

## Wiki pages

| Type | draft | active | disputed | archived |
|---|---:|---:|---:|---:|
| topic | 0 | 1 | 0 | 0 |
| concept | 0 | 2 | 0 | 0 |
| comparison | 0 | 1 | 0 | 0 |
| question | 0 | 0 | 1 | 0 |

Page checks: errors: 0, warnings: 0, quotes that were found in their sources: 14. The checks cannot say if a statement is correct.

## Tracked claims

| State | Claims |
|---|---:|
| current | 5 |
| under review | 1 |
| superseded | 1 |
| retired | 0 |

**Your decision is needed.** See the reasons with `brain claim list --recheck`:

- [[wiki/comparisons/custom-ca-options#^clm-ctxjdg62|clm-ctxjdg62]]: under review

**Monitored:** 2 of 6 active claims rest on a source that is checked on schedule. For the others, nobody looks for changes.

Not monitored, because the last check of its source is too old (1). See: `brain schedule list`

- [[wiki/concepts/httpx-timeouts#^clm-tmdflt25|clm-tmdflt25]]

Not monitored, because it has no source that `brain` can fetch (3). See: `brain schedule list`

- [[wiki/comparisons/custom-ca-options#^clm-ctxjdg62|clm-ctxjdg62]]
- [[wiki/concepts/httpx-timeouts#^clm-slwdrp37|clm-slwdrp37]]
- [[wiki/questions/ssl-cert-file-in-httpx-028#^clm-sslexp3t|clm-sslexp3t]]

## Open findings

No open findings are recorded.

## Backup

The last backup is from 2026-12-21, 3 days ago, on another disk. This page did not check the copy. Check it with: `brain backup --verify`
