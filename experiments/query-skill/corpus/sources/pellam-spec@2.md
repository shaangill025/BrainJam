# The Pellam protocol, draft

Pellam lets a group of computers agree on one order of events.

## Leader

A leader sends a sign of life every 130 milliseconds. A follower starts an election after 8 missing signs.

## Group size

A group has 3, 5, 7 or 9 members. Larger groups are not permitted.

## Clock

The protocol does not use the clock of the computer to decide the order.
