"""What does the code of one version of netkit really do? It prints the answers as JSON, for a comparison with truth.json. It uses a server on this computer.

python -I probe.py 2.4|3.1"""
import json
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / sys.argv[1]))
import netkit  # noqa: E402

ITEMS = ["a", "b", "c", "d", "e"]
METHODS = ("GET", "HEAD", "PUT", "DELETE", "OPTIONS", "POST", "PATCH")
seen, connections, waits, limits, first_read = [], [], [], [], threading.Event()


class Server(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        connections.append(1)
        super().setup()

    def log_message(self, *args):
        pass

    def answer(self):
        seen.append((self.command, self.path, dict(self.headers)))
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        path, _, query = self.path.rpartition("/")[2].partition("?")
        if path == "lost":
            self.close_connection = True
            return
        if path == "slow":
            time.sleep(0.4)
        body = b"ok"
        if path == "list":
            at = int(query.removeprefix("cursor=") or 0)
            body = json.dumps({"items": ITEMS[at:at + 2], **({"next_cursor": str(at + 2)} if at + 2 < len(ITEMS) else {})}).encode()
        self.send_response(503 if path == "busy" else 200)
        self.send_header("Content-Length", "8" if path == "parts" else str(len(body)))
        self.end_headers()
        if path == "parts":  # the second part comes only after the client has the first one
            self.wfile.write(b"one.")
            self.wfile.write(b"two." if first_read.wait(5) else b"late")
        elif self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_HEAD = do_PUT = do_DELETE = do_OPTIONS = do_POST = do_PATCH = answer


def count(do):
    """How many requests one call makes."""
    before = len(seen)
    try:
        do()
    except OSError:
        pass
    return len(seen) - before


def shared(url):
    if not hasattr(netkit, "Session"):
        try:
            netkit.Client(url, session=None)
        except TypeError:
            return "removed"
    session, before = netkit.Session(), len(connections)
    same = [netkit.Client(url, session=session).get("/x")[0] for _ in range(2)] == [200, 200] and len(connections) - before == 1
    return "works" if same else "no effect"


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    server.daemon_threads = True
    server.handle_error = lambda *args: None  # a client that did not wait has closed its connection
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    connect, sleep = socket.create_connection, time.sleep
    socket.create_connection = lambda *a, **k: (limits.append(a[1]), connect(*a, **k))[1]
    os.environ.pop("NETKIT_PROXY", None)
    out = {"version": netkit.__version__}
    client = netkit.Client(url, token="t-1")
    client.get("/x")
    try:
        netkit.Client(url, timeout=0.1).post("/slow")
        stops = False
    except TimeoutError:
        stops = True
    out["timeout"] = limits[0] if stops else "never"
    netkit.time.sleep = waits.append  # netkit and this file share the module `time`
    busy = {m: count(lambda: client.request(m, "/busy")) for m in METHODS}
    out["backoff"] = waits[:busy["GET"] - 1]
    lost = {m: count(lambda: client.request(m, "/lost")) for m in METHODS}
    time.sleep = sleep
    out["retry"] = busy if busy == lost else {"busy": busy, "lost": lost}
    out["session"] = shared(url)
    client.get("/x")
    out["authentication"] = seen[-1][2].get("Authorization")
    at = len(seen)
    entries = list(client.pages("/list"))
    out["pagination"] = [p for _, p, _ in seen[at:]] if entries == ITEMS else entries
    parts = []
    for part in client.stream("/parts"):
        parts.append(part.decode())
        first_read.set()
    out["stream"] = parts
    os.environ["NETKIT_PROXY"] = url  # this server plays the proxy; the address behind it does not exist
    netkit.Client("http://behind.example.invalid").get("/x")
    out["proxy"] = "read" if seen[-1][1] == "http://behind.example.invalid/x" else "not read"
    print(json.dumps(out))


if __name__ == "__main__":
    main()
