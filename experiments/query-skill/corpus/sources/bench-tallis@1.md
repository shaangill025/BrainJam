# A second look at Quillfeather, by R. Tallis

I repeated the known load test for Quillfeather 3.4 with messages of 1 KiB, eight producers and eight workers on a server with 16 cores.

## Result

I could not confirm the published number. The server delivered 51,700 messages per second for one hour.

## Settings

I switched `sync_each` on, because a queue that loses messages after a power cut is of no use to me.
