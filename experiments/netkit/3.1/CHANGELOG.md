# Changelog

## 3.1

* The default timeout is now 10 seconds. It was 30 seconds.
* A request is tried 2 times and not 3 times, and only if its method is idempotent.
* The `session` argument of `Client` and the class `Session` were removed. Each client keeps its own connection.
* Many small corrections in the documentation, and new examples.

## 2.4

* New: `Client.stream` for long answers.

## 2.3

* The error for a wrong token names the server.
