# Quillfeather under load, by M. Osterby

I measured Quillfeather 3.4 with messages of 1 KiB, eight producers and eight workers on a server with 16 cores.

## Result

The server delivered 84,300 messages per second for one hour. The slowest one percent of the messages needed more than 38 milliseconds.

## Settings

The journal was on a local disk. I left `sync_each` on its default, which is off.
