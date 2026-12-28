# Authentication

Give the token when you create the client. The client sends it in the header `Authorization` of **every** request, after the word `Token`.

## Where to keep the token

Read the token from the environment or from a password store. Do not write it in your program, because other people can read the program.

- One token for each program.
- A new token when a person leaves.

## Errors

The status 401 means that the token is wrong.
The client does not try again.

## Example

```python
client = netkit.Client(address, token=os.environ["REPORT_TOKEN"])
```
