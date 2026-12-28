# Pagination

Servers divide long lists. Every part names the place where the following part begins, and `netkit` hands that name, the cursor, back to the server with its next request.

## Read all entries

Loop over `client.pages(path)` and you see the entries one by one. Nothing is fetched ahead of time. An answer without `next_cursor` is the last one.

## Changes during the reading

Because the cursor names a place and does not count pages, you do not see an entry a second time when somebody puts a new one in front of it.
