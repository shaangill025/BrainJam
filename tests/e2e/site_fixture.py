"""A local web site (fixture FX-SITE). It is the only fake at the network edge."""
import gzip
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PARAGRAPH = "The client waits five seconds for network activity and then raises a timeout error. " * 4
HTML = ("text/html; charset=utf-8", 200)
ARTICLE = f"""<!doctype html><html><head><title>Timeouts | Docs</title><meta property="og:title" content="Timeouts"><meta name="author" content="A. Writer"></head>
<body><nav>Menu entry</nav><header>Site banner</header><main><h1>Timeouts<a class="headerlink" href="#t">¶</a></h1><p>{PARAGRAPH}</p>
<p>Use <code>&lt;script&gt;</code> with care &lt;b&gt;. See <a href="../other">other</a> <a href="javascript:evil()">bad</a><img src="/pixel.png" alt="chart"></p>
<div class="highlight-python"><pre><span>def</span> f(x):
\tif x:   


        return "a  b"</pre></div><blockquote><pre>&gt;&gt;&gt; <span>quoted()</span></pre></blockquote>
<ul><li>item<pre>in_list()   # &lt;script&gt;</pre></li></ul>
<table><tr><th>Name</th><th>Value</th></tr><tr><td>connect</td><td>5</td></tr></table>
<script>steal()</script></main><footer>Copyright line</footer></body></html>"""


class Site:
    def __init__(self, tls=None):
        """With `tls` (certificate, key) one server plays several real hosts, and a page is named "host/path"."""
        self.pages, self.requests, self.tls, site = {}, [], tls, self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                name = self.headers["Host"] + self.path if tls else self.path
                site.requests.append((time.time(), name, dict(self.headers)))
                page = site.pages.get(name) or site.pages.get(name.split("?")[0], (b"not here", "text/html", 404, {}))
                if callable(page):
                    return page(self)
                body, kind, status, headers = page
                self.send_response(status)
                for k, v in {"Content-Type": kind, "Content-Length": len(body), **headers}.items():
                    self.send_header(k, str(v))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        if tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*tls)
            self.server.socket = context.wrap_socket(self.server.socket, server_side=True, do_handshake_on_connect=False)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *args: None  # the client closes early on purpose
        self.host = f"127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def add(self, path, body, kind=HTML[0], status=200, **headers):
        data = body.encode() if isinstance(body, str) else body
        self.pages[path] = (data, kind, status, {k.replace("_", "-"): v for k, v in headers.items()})
        return f"https://{path}" if self.tls else f"http://{self.host}{path}"

    def redirect(self, path, to, status=302):
        return self.add(path, "", status=status, Location=to)

    def zipped(self, path, size):
        return self.add(path, gzip.compress(b"a" * size), Content_Encoding="gzip")

    def paths(self):
        return [p for _, p, _ in self.requests]

    def check_pauses(self, count, seconds):
        """`brain` waits between the starts of two requests, but this is the time of arrival. A late arrival makes the next pause look
        shorter. So half of the pauses can be too short, but none can be shorter than half of the interval."""
        times = [t for t, _, _ in self.requests]
        pauses = [b - a for a, b in zip(times, times[1:])]
        assert len(times) == count and min(pauses) >= seconds / 2 and sum(p < seconds - 0.05 for p in pauses) <= (len(pauses) + 1) / 2, pauses

    def close(self):
        self.server.shutdown()
        self.server.server_close()
