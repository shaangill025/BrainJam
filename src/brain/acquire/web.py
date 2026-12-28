"""Connector for one web page."""
import re
from urllib.parse import urlsplit

from ..core import db, forgotten
from ..core.config import Config
from .address import code_language, rule
from .convert import convert_html, convert_pdf
from .fetch import HTML, Fetcher, Refused
from .local import CODE, PDF, TEXT, split_properties
from .store import ASKED, find_document, refuse, store
from .text import canonical_url
from .useful import problem, video

LOGIN = re.compile(r"/(log-?in|sign-?in|sso|auth)(/|$|\.)", re.I)


def ingest_url(cfg: Config, url: str, **options) -> tuple[dict, int]:
    asked = canonical_url(url)
    try:
        return fetch_and_store(cfg, url, Fetcher(cfg), **options), 0
    except Refused as e:
        return refuse(cfg, asked, e.status, e.reason), 3


def fetch_and_store(cfg: Config, url: str, fetcher: Fetcher, *, title=None, author=None, kind=None, subject=None, subject_version=None, sensitivity="public", triage=ASKED, known: dict | None = None,
                    permit=None, learn=None) -> dict:
    """Raises Refused if there is no page to store. `known` is the stored document that is fetched again. For a crawl: `permit` is asked before each
    request, and `learn` gets the page and its links before the page is stored."""
    asked = canonical_url(url)
    if not known:
        _refuse_forgotten(cfg, [canonical_url(url, rules=False), asked])
    if reason := video(asked):  # before the request
        raise Refused("failed", reason)
    # A stored document is asked for by its name, so a paper gives its newest version. Before the rules, brain stored the web page around a
    # paper or a file. What the site said about the age of that page is not true for the file.
    page = fetcher.get(asked if known and rule(asked) else url.strip(), None if known and rule(asked) and _is_html(cfg, known["doc_id"]) else known, permit=permit)
    if reason := video(page.url):  # a short address can lead there
        raise Refused("failed", reason)
    found, extractor, natural = _learn(page, cfg, url, learn)
    final = canonical_url(page.url)
    source = rule(page.url)
    if source and source.paper and not subject_version:
        subject_version = source.version or (v[1] if (v := re.search(r"(v\d+)\.pdf$", page.filename or "")) else None)
    if known and final != asked and (other := _owner(cfg, final)) not in (None, known["doc_id"]):
        raise Refused("failed", f"The address now leads to another stored page, {other}")
    meta = {"kind": kind or natural, "origin": "url", "canonical_url": final, "title": title or found.get("title") or final, "author": author or found.get("author"),
            "published_at": found.get("published_at"), "subject": subject, "subject_version": subject_version, "extractor": extractor}
    steps = tuple(canonical_url(s) for s in page.steps)
    fixed = source and source.version  # the answer is about this version, and a refresh asks for the newest one
    where = known["url"] if known and final == asked else final
    return {"url": where, **store(cfg, page.data, found["body"], meta, sensitivity=sensitivity, steps=(asked, *steps), etag=None if fixed else page.etag,
                                  last_modified=None if fixed else page.last_modified, triage=triage, contents=found.get("outline"), asked=url, doc_id=known["doc_id"] if known else None)}


def look(cfg: Config, url: str, fetcher: Fetcher, permit, learn) -> None:
    """Read the links of a page for a dry run. Nothing is stored. Raises Refused for the same reasons as `fetch_and_store`, as far as they show in a
    web page. Another file is not downloaded."""
    page = fetcher.get(url, permit=permit, pages_only=True)
    if page.content_type in HTML:
        _learn(page, cfg, url, learn)
    else:
        learn(page, [])


def _learn(page, cfg: Config, url: str, learn) -> tuple[dict, str, str]:
    if LOGIN.search(urlsplit(page.url).path) and not LOGIN.search(urlsplit(url).path):
        raise Refused("auth_gated", "The site sent a login page. Save the page yourself and ingest the file.")
    if not learn:
        return _read(page, cfg)
    links = []
    try:
        return _read(page, cfg, links)
    finally:  # a page without useful text can still be a list of links
        learn(page, links)


def _refuse_forgotten(cfg: Config, names: list[str]) -> None:
    """Before the request: a site must not see that somebody asks again."""
    c = db.open_state(cfg.state)
    try:
        forgotten.refuse(c, find_document(c, names))
    finally:
        c.close()


def _owner(cfg: Config, url: str) -> str | None:
    c = db.open_state(cfg.state)
    try:
        return find_document(c, [url])
    finally:
        c.close()


def _is_html(cfg: Config, doc_id: str) -> bool:
    c = db.open_state(cfg.state)
    try:
        return c.execute("SELECT extractor FROM revision WHERE doc_id=? ORDER BY seq DESC LIMIT 1", (doc_id,)).fetchone()[0].startswith("html@")
    finally:
        c.close()


def _read(page, cfg: Config, links: list | None = None) -> tuple[dict, str, str]:
    """Return (text and details, extractor, kind)."""
    start = page.data[:1000].lstrip().lower()
    if start.startswith(b"%pdf") or page.content_type == "application/pdf":
        return convert_pdf(page.data, cfg.fetch["max_pdf_pages"]), PDF, "pdf"
    source = rule(page.url)
    if source and source.paper:
        raise Refused("unsupported", "arXiv gave no PDF for this paper")
    if source and page.content_type.startswith("text/") and (language := code_language(page.url)):
        return _code(page, language), CODE, "repo"
    natural = "repo" if source else "web"
    if page.content_type in HTML or start.startswith((b"<!doctype html", b"<html")):
        found = convert_html(page.data, page.url, page.charset, links)
        if reason := problem(found["title"], found["body"]):
            raise Refused("failed", reason)
        return found, found["extractor"], natural
    if page.content_type in ("text/markdown", "text/plain", "text/x-markdown"):
        try:
            own, body = split_properties(page.data.decode(page.charset or "utf-8").replace("\r\n", "\n"))
        except (UnicodeDecodeError, LookupError):
            raise Refused("unsupported", "The text has an unknown encoding")
        if not body.strip():
            raise Refused("failed", "The page has no text")
        heading = re.search(r"^# (.+)$", body, re.M)
        return {"title": own.get("title") or heading and heading.group(1).strip(), "author": own.get("author"), "body": body}, TEXT, natural
    raise Refused("unsupported", f"{page.content_type} is not supported")


def _code(page, language: str) -> dict:
    """Code goes into one code block, so that no rule for text changes it and a comment does not become a heading."""
    try:
        text = page.data.decode(page.charset or "utf-8").replace("\r\n", "\n").strip("\n")
    except (UnicodeDecodeError, LookupError):
        raise Refused("unsupported", "The text has an unknown encoding")
    if not text.strip():
        raise Refused("failed", "The page has no text")
    fence = "`" * max(3, 1 + max(map(len, re.findall("`+", text)), default=0))
    return {"title": canonical_url(page.url).removeprefix("https://github.com/"), "body": f"{fence}{language}\n{text}\n{fence}"}
