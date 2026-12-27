"""The only code that opens network connections. Each request, also after a redirect and for robots.txt, passes the same checks:
http or https, a public address, robots.txt, the rate limit, and limits for size and time. The connection goes to the address that was
checked, so a second DNS answer cannot change the target. Proxy settings, cookies and credentials are never used."""
import fcntl
import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
import zlib
from dataclasses import dataclass, field
from urllib.parse import quote, unquote, urljoin, urlsplit

from ..core.config import Config
from ..core.errors import BrainError
from ..core.paths import safe_path
from ..core.revisions import sha
from .address import rule

AGENT = "brain/0.1 (personal archive; one page at a time)"
TOKEN = "brain"
REDIRECTS = 5
ROBOTS_BYTES = 512_000
HTML = ("text/html", "application/xhtml+xml")


class Refused(Exception):
    """A result that is not a page. `status` is a value of IngestResult.status. `answered`: the site sent an HTTP answer, so the network works."""

    def __init__(self, status: str, reason: str, retryable: bool = False, answered: bool = False):
        super().__init__(reason)
        self.status, self.reason, self.retryable, self.answered = status, reason, retryable, answered
        self.leads_to = None  # a redirect that was not followed


class NotModified(Exception):
    """The site says that the page is the same as last time."""


@dataclass
class Page:
    data: bytes
    content_type: str
    charset: str | None
    url: str
    steps: list[str] = field(default_factory=list)  # every address before the final one
    etag: str | None = None
    last_modified: str | None = None
    filename: str | None = None


def _public(ip: str) -> bool:
    a = ipaddress.ip_address(ip.split("%")[0])
    if a.version == 6:
        inner = a.ipv4_mapped or a.sixtofour or (ipaddress.ip_address(int(a) & 0xFFFFFFFF) if a in ipaddress.ip_network("64:ff9b::/96") else None)
        if inner:
            return _public(str(inner))
        if a.teredo:
            return False
    return a.is_global and not a.is_multicast


class Fetcher:
    def __init__(self, cfg: Config):
        self.cfg, self.limits, self._robots, self._silent = cfg, cfg.fetch, {}, set()

    def get(self, url: str, known: dict | None = None, *, permit=None, pages_only: bool = False) -> Page:
        """`known` has the etag and last_modified of the last answer. The site can then answer 304 without the page. `permit(url)` is asked before
        each request, also after a redirect. `pages_only`: of a file that is not a web page, only the headers are read."""
        steps, ask = [], {}
        for name, header in (("etag", "If-None-Match"), ("last_modified", "If-Modified-Since")):
            value = (known or {}).get(name)
            if value and not ask and re.fullmatch(r"[ -~]{1,300}", value):
                ask[header] = value
        for _ in range(REDIRECTS + 1):
            url = url.split("#")[0]
            if permit and not permit(url):
                e = Refused("failed", "The address leads out of the site and path that the user named")
                e.leads_to = url
                raise e
            if known_source := rule(url):  # before all checks, so they apply to the address that is requested
                url = known_source.fetch
            rules, delay = self._rules(url)
            u = urlsplit(url)
            if not allowed(rules, (u.path or "/") + (f"?{u.query}" if u.query else "")):
                raise Refused("blocked_by_robots", f"robots.txt of {u.hostname} does not permit this page")
            status, headers, data = self._request(url, self.limits["max_bytes"], delay, ask=ask, pages_only=pages_only)
            if status in (301, 302, 303, 307, 308) and headers.get("Location"):
                steps.append(url)
                url = urljoin(url, headers["Location"].strip())
                continue
            if status == 304 and ask:
                raise NotModified
            self._check_status(status)
            return Page(data, headers.get_content_type(), headers.get_content_charset(), url, steps, headers.get("ETag"), headers.get("Last-Modified"), headers.get_filename())
        raise Refused("failed", f"More than {REDIRECTS} redirects")

    def permits(self, url: str, ask: bool = True) -> bool:
        """What robots.txt says about this page. True if that is not known: `get` looks again before it requests the page. Without `ask`, no request."""
        url = found.fetch if (found := rule(url)) else url
        u = urlsplit(url)
        origin = f"{u.scheme}://{u.netloc}"
        if origin in self._silent or not ask and origin not in self._robots:
            return True
        try:
            return allowed(self._rules(url)[0], (u.path or "/") + (f"?{u.query}" if u.query else ""))
        except (Refused, BrainError):
            self._silent.add(origin)
            return True

    def answers(self, origin: str) -> bool:
        """True if the site sends any HTTP answer."""
        try:
            self._request(origin + "/robots.txt", ROBOTS_BYTES, 0, truncate=True)
            return True
        except (Refused, BrainError):
            return False

    @staticmethod
    def _check_status(status: int) -> None:
        if status in (401, 402, 403, 407, 451):
            raise Refused("auth_gated", f"HTTP {status}: the site does not give this page to the public. Save it yourself and ingest the file.")
        if status in (408, 429) or status >= 500:
            raise Refused("failed", f"HTTP {status}. Try again later.", retryable=True, answered=True)
        if status != 200:
            raise Refused("failed", f"HTTP {status}")

    def _rules(self, url: str) -> tuple[list, float]:
        u = urlsplit(url)
        origin = f"{u.scheme}://{u.netloc}"
        if origin not in self._robots:
            target = origin + "/robots.txt"
            for _ in range(REDIRECTS + 1):
                try:
                    status, headers, data = self._request(target, ROBOTS_BYTES, 0, truncate=True)
                except Refused as e:
                    if e.retryable:
                        raise Refused("failed", f"robots.txt of {u.hostname} cannot be read, so the page was not requested: {e.reason}", True)
                    raise
                if status in (301, 302, 303, 307, 308) and headers.get("Location"):
                    target = urljoin(target, headers["Location"].strip())
                    continue
                break
            if status >= 500 or status == 429:
                raise Refused("failed", f"robots.txt of {u.hostname} gives HTTP {status}, so the page was not requested", retryable=True, answered=True)
            self._robots[origin] = parse_robots(data.decode("utf-8", "replace")) if status == 200 else ([], 0)
        return self._robots[origin]

    def _addresses(self, host: str, port: int) -> list[str]:
        try:
            found = list(dict.fromkeys(x[4][0] for x in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
        except (OSError, UnicodeError):
            raise Refused("failed", f"No address found for {host}", retryable=True)
        if f"{host}:{port}" not in self.limits["allow_hosts"] and not all(map(_public, found)):
            raise BrainError("URL_PRIVATE_ADDRESS", f"{host} is a private or local address", "Nothing was requested. Only the user can permit such a host, in [fetch] allow_hosts of brain.toml")
        return found[:4]

    def _wait(self, host: str, delay: float) -> None:
        """One request per host and interval, also between separate commands."""
        lock = safe_path(self.cfg.data, f"locks/host-{sha(host)[:12]}")
        lock.parent.mkdir(exist_ok=True)
        with open(lock, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            last = float(f.read() or 0)
            pause = last + max(self.limits["interval_seconds"], delay) - time.time()
            time.sleep(min(max(pause, 0), 60))
            f.seek(0)
            f.truncate()
            f.write(str(time.time()))

    def _request(self, url: str, max_bytes: int, delay: float, truncate: bool = False, ask: dict | None = None, pages_only: bool = False):
        u = urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise BrainError("URL_INVALID", f"Not a web address: {url[:200]}")
        if u.username or u.password:
            raise BrainError("URL_HAS_CREDENTIALS", "The address contains a user name or password")
        try:
            host = u.hostname if u.hostname.isascii() else u.hostname.encode("idna").decode()
            port = u.port or {"http": 80, "https": 443}[u.scheme]
        except ValueError:
            raise BrainError("URL_INVALID", f"Not a web address: {url[:200]}")
        ips = self._addresses(host, port)
        self._wait(f"{host}:{port}", delay)
        path = quote(u.path or "/", safe="%/:=&~+!$,;'@()*[]") + ("?" + quote(u.query, safe="%/:=&~+!$,;'@()*[]?") if u.query else "")
        conn = _Connection(host, port, ips, u.scheme == "https", 10)
        stop = threading.Timer(self.limits["timeout_seconds"], conn.stop)  # a slow server cannot hold the command
        stop.start()
        try:
            conn.request("GET", path, headers={"User-Agent": AGENT, "Accept": "text/html, text/markdown;q=0.9, text/plain;q=0.8, */*;q=0.1", "Accept-Encoding": "gzip", "Connection": "close", **(ask or {})})
            r = conn.getresponse()
            media = r.headers.get_content_maintype() in ("image", "audio", "video", "font") or pages_only and r.headers.get_content_type() not in HTML  # not used, so not downloaded
            data = b"" if r.status != 200 or media else self._body(r, max_bytes, truncate)
            if conn.stopped:
                raise TimeoutError
            return r.status, r.headers, data
        except Refused:
            if conn.stopped:
                raise Refused("failed", f"{host} did not finish in time", retryable=True)
            raise
        except (OSError, http.client.HTTPException, zlib.error) as e:
            if conn.stopped or isinstance(e, TimeoutError):
                raise Refused("failed", f"{host} did not finish in time", retryable=True)
            if isinstance(e, ssl.SSLCertVerificationError):
                raise Refused("failed", f"The certificate of {host} is not valid: {e.verify_message}")
            raise Refused("failed", f"Connection to {host} failed: {type(e).__name__}", retryable=True)
        finally:
            stop.cancel()
            conn.close()

    @staticmethod
    def _body(r, max_bytes: int, truncate: bool) -> bytes:
        encoding = (r.headers.get("Content-Encoding") or "identity").lower()
        if encoding not in ("identity", "gzip", "x-gzip"):
            raise Refused("failed", f"Unknown compression: {encoding[:40]}")
        unzip = zlib.decompressobj(31) if "gzip" in encoding else None
        out = bytearray()
        while chunk := r.read1(65536):
            # max_length stops a small file that expands to a very large one
            out += unzip.decompress(chunk, max_bytes + 1 - len(out)) if unzip else chunk
            if len(out) > max_bytes:
                if truncate:
                    return bytes(out[:max_bytes])
                raise Refused("failed", f"The page is larger than {max_bytes} bytes")
        if unzip and not unzip.eof or not unzip and r.length:
            raise Refused("failed", "The answer is not complete", retryable=True)
        return bytes(out)


class _Connection(http.client.HTTPConnection):
    def __init__(self, host, port, ips, tls, timeout):
        super().__init__(host, port, timeout=timeout)
        self.ips, self.tls, self.stopped = ips, tls, False
        self.default_port = 443 if tls else 80  # keeps the port out of the Host header when it is standard

    def connect(self):
        for i, ip in enumerate(self.ips, 1):
            try:
                self.sock = socket.create_connection((ip, self.port), self.timeout)
                break
            except OSError:
                if i == len(self.ips) or self.stopped:
                    raise
        if self.tls:
            self.sock = ssl.create_default_context().wrap_socket(self.sock, server_hostname=self.host)

    def stop(self):
        self.stopped = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except (OSError, AttributeError):
            pass


def parse_robots(text: str) -> tuple[list[tuple[bool, str]], float]:
    """RFC 9309: the group for our name, else the group for *."""
    groups, agents, open_group = {}, [], False
    for line in text.lstrip("\ufeff").splitlines():
        key, _, value = line.split("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if not open_group:
                agents = []
            agents.append(value.lower())
            groups.setdefault(value.lower(), ([], [0.0]))
            open_group = True
        elif key in ("allow", "disallow", "crawl-delay"):
            open_group = False
            for a in agents:
                if key == "crawl-delay":
                    if re.fullmatch(r"\d+(\.\d+)?", value):
                        groups[a][1][0] = float(value)
                elif value:
                    groups[a][0].append((key == "allow", value))
    rules, delay = groups.get(TOKEN) or groups.get("*") or ([], [0.0])
    return rules, delay[0]


def allowed(rules: list[tuple[bool, str]], path: str) -> bool:
    """The longest matching rule decides. Allow wins if two are equal."""
    path, best = unquote(path), (-1, True)
    for allow, pattern in rules:
        p = unquote(pattern)
        if _matches(p, path):
            best = max(best, (len(p), allow))
    return best[1]


def _matches(pattern: str, path: str) -> bool:
    """`*` is any text and a final `$` is the end. No regular expression, because robots.txt is hostile input."""
    end = pattern.endswith("$")
    first, *rest = pattern.removesuffix("$").split("*")
    if not path.startswith(first):
        return False
    at = len(first)
    if not rest:
        return not end or at == len(path)
    for part in rest[:-1] if end else rest:
        found = path.find(part, at)
        if found < 0:
            return False
        at = found + len(part)
    return not end or len(path) - len(rest[-1]) >= at and path.endswith(rest[-1])
