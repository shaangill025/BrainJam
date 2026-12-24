# Labels for a person to check

Twelve Uvicorn labels: the four disputes first, then four affected and four unaffected ones at random. A disagreement is a result, so write it down and do not change the frozen labels.

| Claim | Statement (0.34.3) | Label for 0.58.0 | Reason |
|---|---|---|---|
| T12 | With `uvicorn[standard]`, `uvloop` is the event loop that Uvicorn uses whenever it can be installed. | affected | loops/auto.py, auto_loop_factory: zuvloop goes before uvloop when it is installed, so uvloop is no longer used whenever it can be installed. |
| T33 | The `UvicornWorker` class for Gunicorn runs on `uvloop` and `httptools`. | unaffected | workers.py, UvicornWorker.CONFIG_KWARGS is still auto and auto, which select uvloop and httptools in a standard install. |
| T38 | Uvicorn escapes the request path before it writes it to the console log. | affected | protocols/utils.py, get_path_with_query_string: the server no longer quotes the path; it logs the path as the client sent it and replaces only the double quote. |
| V09 | Uvicorn supports the HTTP/1.1 and WebSocket protocols. | unaffected | Both protocols are still supported; HTTP/2 is an additional option, config.py http2=False. |
| T11 | On Windows, installing `uvicorn[standard]` also installs `colorama` for colored logs. | affected | pyproject.toml extra 'standard' no longer contains colorama. |
| V05 | `--ws-max-queue` limits the queue of incoming WebSocket messages, is 32 by default, and works only with the `websockets` protocol. | affected | Only websockets_impl.py uses ws_max_queue, and it is now deprecated and no longer the default: websockets_sansio_impl.py ignores the setting. |
| T27 | The `websockets` implementation encodes request headers with the `surrogateescape` error handler. | affected | websockets_impl.py process_request and websockets_sansio_impl.py handle_connect now encode header values with latin-1 for websockets >= 17.0. |
| T05 | The `--ws-ping-interval` setting works only with the `websockets` protocol. | affected | wsproto_impl.py and websockets_sansio_impl.py now also use config.ws_ping_interval. |
| V17 | When reading a request body, the `more_body` field of each message tells whether more chunks follow, and a missing field is treated as `False`. | unaffected | RequestResponseCycle.receive in httptools_impl.py and h11_impl.py still gives http.request messages with more_body. |
| V33 | In a container, Uvicorn is started through `uv run` and bound to `0.0.0.0` on port 8000. | unaffected | docs/deployment/docker.md has the same command, and main.py still has --host and --port. |
| V24 | An application instance can be passed to `uvicorn.run()` only when neither multiple `workers` nor `reload` is used. | unaffected | main.py run still refuses an app that is not an import string when reload or workers > 1 is set. |
| V35 | In Docker Compose, auto-reload is turned on with the environment variable `UVICORN_RELOAD=true`. | unaffected | main.py still has the --reload flag and auto_envvar_prefix 'UVICORN'. |
