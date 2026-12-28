"""netkit: a small HTTP client. An invented library with known behaviour, for tests of `brain`. Standard library only."""
import http.client
import json
import os
import time
from urllib.parse import urlencode, urlsplit

__version__ = "2.4"
TIMEOUT = 30
TRIES = 3
BACKOFF = 0.5


class Session:
    """A connection that several clients can share."""

    def __init__(self):
        self.connection = None


class Client:
    def __init__(self, base_url, token=None, timeout=TIMEOUT, session=None):
        self.base, self.token, self.timeout = urlsplit(base_url), token, timeout
        self.session = session or Session()
        self.proxy = os.environ.get("NETKIT_PROXY")

    def request(self, method, path, body=None):
        """(status, body). A lost connection or the status 503 is tried again."""
        for n in range(1, TRIES + 1):
            try:
                answer = self._send(method, path, body)
                if answer.status != 503 or n == TRIES:
                    return answer.status, answer.read()
                answer.read()
            except OSError:
                self.close()
                if n == TRIES:
                    raise
            time.sleep(BACKOFF * 2 ** (n - 1))

    def get(self, path):
        return self.request("GET", path)

    def post(self, path, body=b""):
        return self.request("POST", path, body)

    def pages(self, path):
        """All entries of a list, one request for each page."""
        cursor = None
        while True:
            page = json.loads(self.get(path + ("?" + urlencode({"cursor": cursor}) if cursor else ""))[1])
            yield from page["items"]
            cursor = page.get("next_cursor")
            if not cursor:
                return

    def stream(self, path):
        """The parts of an answer when they arrive."""
        answer = self._send("GET", path, None)
        while part := answer.read1(65536):
            yield part

    def close(self):
        if self.session.connection:
            self.session.connection.close()
            self.session.connection = None

    def _send(self, method, path, body):
        to = urlsplit(self.proxy) if self.proxy else self.base
        if not self.session.connection:
            self.session.connection = http.client.HTTPConnection(to.hostname, to.port, timeout=self.timeout)
        headers = {"Authorization": f"Token {self.token}"} if self.token else {}
        try:
            self.session.connection.request(method, f"{self.base.scheme}://{self.base.netloc}{path}" if self.proxy else path, body, headers)
            return self.session.connection.getresponse()
        except http.client.HTTPException as e:
            raise ConnectionError("no complete answer") from e
