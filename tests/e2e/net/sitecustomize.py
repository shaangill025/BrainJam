"""Only for tests: Python loads this file when its folder is in PYTHONPATH, and it does nothing without TEST_HOSTS. The names in TEST_HOSTS
lead to a local server, and no connection leaves this computer. The rest of the fetcher is real: the address checks, TLS with a test
certificate, robots.txt and the limits."""
import os
import socket

if os.environ.get("TEST_HOSTS"):
    names, port = os.environ["TEST_HOSTS"].split(","), int(os.environ["TEST_PORT"])
    find, connect = socket.getaddrinfo, socket.create_connection

    def local_only(address, *args, **more):
        if address[0] != "127.0.0.1":
            raise OSError(f"a test tried to reach {address[0]}")
        return connect((address[0], port) if address[1] == 443 else address, *args, **more)
    socket.getaddrinfo = lambda host, *args, **more: find("127.0.0.1" if host in names else host, *args, **more)
    socket.create_connection = local_only
    if os.environ.get("TEST_OLD_RULES"):  # the program as it was before the arXiv and GitHub rules
        from brain.acquire import address
        address.rule = lambda url: None
