# Backup of a Merrow database

## Snapshot

The command `merrow freeze` makes a snapshot while the database is in use. The snapshot holds links to the slates, so it needs almost no space at first.

## Copy to another place

Copy the folder of the snapshot, then run `merrow thaw --verify` on the copy. Without this step you do not know if the copy can be read.

## Rhythm

The authors make a snapshot every 5 hours and keep the last 31 of them.
