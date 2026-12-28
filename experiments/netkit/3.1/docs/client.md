# The client

`netkit.Client` sends requests to one server.  Give it the address of the server when you create it.

```python
client = netkit.Client("http://files.example.org:8080")
status, body = client.get("/report")
```

## Timeouts

The client waits 10 seconds for the network by default. Then it raises `TimeoutError`. The limit is for each step without activity, not for the complete request.

Use `timeout` to change the limit for all requests of a client.

## Retries

The client tries a request up to 2 times, and only with an idempotent method: `GET`, `HEAD`, `PUT`, `DELETE` or `OPTIONS`. It tries again if the connection is lost or if the server answers with the status 503. The time between two tries is half a second.

A request with `POST` or `PATCH` is sent once. If it fails, your program must decide if a repetition is safe.

## Sessions

Pass the `session` argument to share one open connection between several clients. This saves the time for a new connection.

```python
shared = netkit.Session()
one = netkit.Client(address, session=shared)
two = netkit.Client(address, session=shared)
```

## Streaming

With `stream`, you receive each part of a long answer when it arrives. The complete answer is never in memory. Use it for large files.

```python
with open("report.bin", "wb") as f:
    for part in client.stream("/report"):
        f.write(part)
```
