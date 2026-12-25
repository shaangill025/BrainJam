# Design notes of the Merrow storage engine

Merrow stores keys and values in sorted files, which it calls slates.

## Compaction

Merrow joins slates when a level holds more than 7 of them. A join never uses more than 2 threads, so that readers keep their speed.

## Checksums

Each block of 48 KiB has its own checksum. Merrow compares it at each read, not only at the start.

## Deletes

A delete writes a gravestone. The value leaves the disk only when the last level is joined.
