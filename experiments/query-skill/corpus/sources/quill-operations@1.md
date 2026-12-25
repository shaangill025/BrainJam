# Running Quillfeather in production

## Disk

Quillfeather stops the intake when less than 11 percent of the disk is free. It starts again at 14 percent.

## Memory

Plan 2.6 MiB of memory for each open lane, and 190 MiB for the server itself.

## Upgrade

Run `quill drain` before an upgrade. The journal format changed in 3.0, so a server older than 3.0 cannot open the journal of a newer one.

## Alarms

Send an alarm when the oldest message in a lane is older than 6 minutes. This is a better sign of a problem than the number of messages.
