"""Rules for text and addresses that every connector uses."""
import re
import unicodedata
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from ..core.errors import BrainError
from ..core.markdown import CODE_SPAN, fences
from .address import rule

TRACKING = re.compile(r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid)$")
ACTIVE = re.compile(r"<(/?)(script|style|iframe|object|embed)\b", re.I)


X_HOSTS = {f"{sub}{name}.com" for sub in ("", "www.", "mobile.", "m.") for name in ("x", "twitter")}
X_POST = re.compile(r"/(?:\w+|i/web)/status/(\d{1,25})(?:/|$)")


def canonical_url(url: str, rules: bool = True) -> str:
    """The name of the source at this address. Without `rules`: the name that a document from before the arXiv and GitHub rules has."""
    try:
        u = urlsplit(url.strip())
        port, host = u.port, u.hostname
    except ValueError:
        raise BrainError("URL_INVALID", f"Not a web address: {url[:200]}")
    scheme = u.scheme.lower()
    if scheme not in ("http", "https") or not host:
        raise BrainError("URL_INVALID", f"Not a web address: {url[:200]}")
    if u.username or u.password:
        raise BrainError("URL_HAS_CREDENTIALS", "The address contains a user name or password", "Remove it and try again")
    if host in X_HOSTS and (post := X_POST.match(u.path)):
        return f"https://x.com/i/status/{post.group(1)}"  # the number is the identity; a user name can change
    if rules and (known := rule(url)):
        return known.name
    host = f"[{host}]" if ":" in host else host
    if port and port != {"http": 80, "https": 443}[scheme]:
        host += f":{port}"
    query = sorted((k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not TRACKING.match(k.lower()))
    return urlunsplit((scheme, host, quote(u.path or "/", safe="%/:=&~+!$,;'@()*"), urlencode(query), ""))


def normalize(text: str) -> str:
    """NFC, LF, no trailing space outside code. Active content is removed outside code."""
    text = unicodedata.normalize("NFC", text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n"))
    parts, prose = [], []

    def flush():
        if prose:
            parts.append(_clean("\n".join(line.rstrip() for line in prose)))
            prose.clear()

    for line, code in fences(text):
        if code:
            flush()
            parts.append(line)
        else:
            prose.append(line)
    flush()
    return "\n".join(parts).strip("\n") + "\n"


def _clean(text: str) -> str:
    spans = []

    def keep(m):
        spans.append(m.group(1))
        return f"\0{len(spans) - 1}\0"

    text = CODE_SPAN.sub(keep, text.replace("\0", ""))
    text = _remove_active(text)
    text = re.sub(r"!\[([^\]]*)\]\((https?:[^)\s]+)[^)]*\)", r"[image: \1](\2)", text)  # a remote image can leak that the page was opened
    text = re.sub(r"(?i)\]\(\s*(javascript|data|vbscript):[^)]*\)", "](#removed)", text)
    return re.sub(r"\0(\d+)\0", lambda m: spans[int(m.group(1))], text)


def _remove_active(text: str) -> str:
    """Remove <script>…</script> and similar. An open tag with no end loses its effect, not the text after it."""
    out, at, low, never = [], 0, text.lower(), set()
    while m := ACTIVE.search(text, at):
        out.append(text[at:m.start()])
        tag = m.group(2).lower()
        end = -1 if m.group(1) or tag in never else low.find(f"</{tag}", m.end())
        if end < 0:
            if not m.group(1):
                never.add(tag)
            out.append("&lt;")
            at = m.start() + 1
        else:
            close = text.find(">", end)
            at = len(text) if close < 0 else close + 1
    return "".join(out) + text[at:]


def outline(body: str) -> list[str]:
    return [line for line, code in fences(body) if not code and re.match(r"#{1,6} ", line)][:100]
