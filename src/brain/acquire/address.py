"""Sites where one source has several addresses. A rule gives the one name of the source and the address to request. It reads only the
address: it requests nothing, and the fetcher checks the address that it gives like any other. No rule: the address is its own name."""
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, unquote_to_bytes, urlsplit

VIDEO = re.compile(r"(?:^|\.)(?:youtube\.com|youtu\.be|youtube-nocookie\.com)$")
ARXIV = {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}
PAPER = re.compile(r"/(?:abs|pdf|html)/(?:arxiv:)?(?:(\d{4}\.\d{4,5})|([a-z-]+)(?:\.[a-z-]+)?/(\d{7}))(v[1-9]\d{0,3})?(?:\.pdf)?/?", re.I)
GITHUB_FILE = re.compile(r"/([\w-]+)/([\w.-]+)/(?:blob|raw)/(.+/.+)", re.A | re.S)
GITHUB_RAW = re.compile(r"/([\w-]+)/([\w.-]+)/(.+/.+)", re.A | re.S)
PROSE = {"", "md", "markdown", "mdown", "mkd", "txt", "rst", "adoc", "asciidoc", "org", "tex"}
BUILD = {"makefile", "dockerfile", "jenkinsfile", "justfile", "rakefile", "gemfile"}


@dataclass(frozen=True)
class Source:
    name: str  # the canonical address, equal for all addresses of this source
    fetch: str  # the only address that is requested
    key: str  # lower-case text that each address of this source contains
    version: str | None = None  # the version that the address names
    paper: bool = False


def rule(url: str) -> Source | None:
    try:
        u = urlsplit(url.strip())
        if u.scheme.lower() not in ("http", "https") or u.username or u.password or u.port not in (None, {"http": 80, "https": 443}[u.scheme.lower()]):
            return None
    except ValueError:
        return None
    if (film := video(url)) and "/watch?v=" in film:
        return Source(film, film, film[-11:].lower())  # never requested, see useful.py
    path = quote(unquote_to_bytes(u.path), safe="/:=&~+!$,;'@()*")  # %28 and ( are one letter
    if u.hostname in ARXIV and (m := PAPER.fullmatch(path)):
        number = m[1] or f"{m[2].lower()}/{m[3]}"  # math.GT/0309136 is math/0309136
        version = m[4].lower() if m[4] else None
        return Source(f"https://arxiv.org/abs/{number}", f"https://arxiv.org/pdf/{number}{version or ''}", m[1] or m[3], version, True)
    file = GITHUB_FILE if u.hostname in ("github.com", "www.github.com") else GITHUB_RAW if u.hostname == "raw.githubusercontent.com" else None
    if not file or not (m := file.fullmatch(path)) or {"", ".", ".."} & set(path[1:].split("/")):
        return None
    # A branch name can contain "/", so the border between ref and path is not known. The name does not need it.
    repo, rest = f"{m[1]}/{m[2]}".lower(), re.sub(r"^refs/(?:heads|tags)/(?=.+/)", "", m[3], flags=re.S)
    return Source(f"https://github.com/{repo}/blob/{rest}", f"https://raw.githubusercontent.com/{repo}/{rest}", f"{repo}/")


def video(url: str) -> str | None:
    """The one address of a YouTube video or list. Other pages of YouTube, such as a channel, are not a video."""
    try:
        u = urlsplit(url)
        if not VIDEO.search((u.hostname or "").lower()):
            return None
        q = parse_qs(u.query)
    except ValueError:
        return None
    first, _, rest = u.path.strip("/").partition("/")
    name = q.get("v", [""])[0] if first == "watch" else rest if first in ("embed", "shorts", "live") else first
    if (first == "playlist" or name == "videoseries") and re.fullmatch(r"[\w-]{10,60}", group := q.get("list", [""])[0], re.A):
        return f"https://www.youtube.com/playlist?list={group}"
    return f"https://www.youtube.com/watch?v={name}" if re.fullmatch(r"[\w-]{11}", name, re.A) and name != "videoseries" else None


def paper_version(address: str | None, version: str | None) -> int | None:
    """The number of an arXiv version. Only arXiv promises that its versions have an order and do not change."""
    found = re.fullmatch(r"v?(\d{1,4})", version or "")
    return int(found[1]) if found and address and (r := rule(address)) and r.paper else None


def code_language(url: str) -> str | None:
    """For a file on GitHub that is code and not text: the word that starts its code block."""
    found = rule(url)
    if not found or found.paper or video(url):
        return None
    file = found.name.rsplit("/", 1)[1].lower()
    if file in BUILD:
        return file
    ending = file.rpartition(".")[2] if "." in file.lstrip(".") else ""
    return None if ending in PROSE else re.sub(r"[^\w+-]", "", ending) or "text"
