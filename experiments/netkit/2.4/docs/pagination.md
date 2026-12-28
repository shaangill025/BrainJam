# Pagination

A long list comes in pages. The server gives a cursor with each page, and the client sends this cursor to get the next page.

## Read all entries

`client.pages(path)` gives one entry after the other. It loads the next page only when you need it. The list ends when an answer has no `next_cursor`.

## Changes during the reading

A cursor marks a place, not a page number. So an entry that somebody adds at the start does not appear twice.
