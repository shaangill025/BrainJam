---
id: pg-merrowab
type: concept
title: Snapshots in Merrow
summary: How to make and check a snapshot, and what an old one can do
domain: software
status: active
updated: 2026-12-20
---
# Snapshots in Merrow

`merrow freeze` makes a snapshot while the database is in use.[^1] After you copy it to another place, run `merrow thaw --verify` on the copy.[^2] Without this step you do not know if the copy can be read.

An old snapshot keeps old slates on the disk. At Dunmarrow Logistics a forgotten snapshot of 118 days filled the disk.[^3] The team now deletes snapshots after 21 days.[^4]

See also [[merrow-compaction|Compaction]].

[^1]: [[{merrow-backup@1}|Backup of a Merrow database]] — "The command `merrow freeze` makes a snapshot while the database is in use."
[^2]: [[{merrow-backup@1}|Backup of a Merrow database]] — "then run `merrow thaw --verify` on the copy"
[^3]: [[{merrow-incident@1}|Incident report: Merrow at Dunmarrow Logistics]] — "The snapshot was 118 days old."
[^4]: [[{merrow-incident@1}|Incident report: Merrow at Dunmarrow Logistics]] — "The team deletes snapshots after 21 days"
