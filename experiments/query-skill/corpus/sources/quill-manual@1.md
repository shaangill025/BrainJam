# Quillfeather 3 manual

Quillfeather is a message queue that runs as one program on one computer.

## Acknowledgement

A worker must acknowledge each message. A message without an acknowledgement becomes visible again after 45 seconds. The time is counted from the delivery of the message.

## Retention

Quillfeather keeps messages that nobody has read for 9 days. After this time it deletes them without a notice.

## Message size

The largest message has 384 KiB. The server refuses a larger one with the code QF-413.

## Order

Messages with the same lane key are delivered in the order of their arrival. There is no order between lanes.
