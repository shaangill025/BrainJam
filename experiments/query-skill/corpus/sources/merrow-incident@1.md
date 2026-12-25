# Incident report: Merrow at Dunmarrow Logistics

## What happened

On a Tuesday in March the parcel service of Dunmarrow Logistics could not write for 3 hours and 20 minutes.

## Cause

A forgotten snapshot kept old slates on the disk, and the disk became full. The snapshot was 118 days old.

## Correction

The team deletes snapshots after 21 days, and an alarm names each snapshot that is older.
