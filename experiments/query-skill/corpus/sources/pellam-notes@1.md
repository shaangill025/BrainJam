# Notes for people who implement Pellam

## Journal

Write each event to the disk before you answer. An implementation in Lisbon forgot this and lost 212 events in a test.

## Joining

A new member first gets a snapshot. It may vote only after it has the last 1,500 events.

## Common mistake

Do not reuse the number of a member that left the group. Wait for 3 elections first.
