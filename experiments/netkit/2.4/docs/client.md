# The client

`netkit.Client` sends requests to one server. Give it the address of the server when you create it.

```python
client = netkit.Client("http://files.example.org:8080")
status, body = client.get("/report")
```

## Timeouts

The client waits 30 seconds for the network by default. Then it raises `TimeoutError`. The limit is for each step without activity, not for the complete request.

Use `timeout` to change the limit for all requests of a client.

## Retries

The client tries each request up to 3 times, with every method. It tries again if the connection is lost or if the server answers with the status 503. The time between two tries starts at half a second, and it doubles after each try.

A request with `POST` can arrive twice. Make sure that your server can recognize a repeated message.

## Sessions

Pass the `session` argument to share one open connection between several clients. This saves the time for a new connection.

```python
shared = netkit.Session()
one = netkit.Client(address, session=shared)
two = netkit.Client(address, session=shared)
```

## Streaming

With `stream`, you recieve each part of a long answer when it arrives. The complete answer is never in memory. Use it for large files.
