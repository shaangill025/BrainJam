"""Connector for one web page."""
import re
from urllib.parse import urlsplit

from ..core import db
from ..core.config import Config
from .convert import convert_html, convert_pdf
from .fetch import Fetcher, Refused
from .local import HTML, PDF, TEXT, split_properties
from .store import find_document, refuse, store
from .text import canonical_url
from .useful import problem, video

LOGIN = re.compile(r"/(log-?in|sign-?in|sso|auth)(/|$|\.)", re.I)


def ingest_url(cfg: Config, url: str, **options) -> tuple[dict, int]:
    asked = canonical_url(url)
    try:
        return fetch_and_store(cfg, url, Fetcher(cfg), **options), 0
    except Refused as e:
        return refuse(cfg, asked, e.status, e.reason), 3


def fetch_and_store(cfg: Config, url: str, fetcher: Fetcher, *, title=None, author=None, kind=None, subject=None, subject_version=None, sensitivity="public", triage="queued", known: dict | None = None) -> dict:
    """Raises Refused if there is no page to store. `known` is the stored document that is fetched again."""
    asked = canonical_url(url)
    if reason := video(asked):  # before the request
        raise Refused("failed", reason)
    page = fetcher.get(url.strip(), known)
    if reason := video(page.url):  # a short address can lead there
        raise Refused("failed", reason)
    if LOGIN.search(urlsplit(page.url).path) and not LOGIN.search(urlsplit(url).path):
        raise Refused("auth_gated", "The site sent a login page. Save the page yourself and ingest the file.")
    found, extractor, natural = _read(page, cfg)
    final = canonical_url(page.url)
    if known and final != asked and (other := _owner(cfg, final)) not in (None, known["doc_id"]):
        raise Refused("failed", f"The address now leads to another stored page, {other}")
    meta = {"kind": kind or natural, "origin": "url", "canonical_url": final, "title": title or found.get("title") or final, "author": author or found.get("author"),
            "published_at": found.get("published_at"), "subject": subject, "subject_version": subject_version, "extractor": extractor}
    steps = tuple(canonical_url(s) for s in page.steps)
    return {"url": final, **store(cfg, page.data, found["body"], meta, sensitivity=sensitivity, steps=(asked, *steps), etag=page.etag, last_modified=page.last_modified, triage=triage, contents=found.get("outline"))}


def _owner(cfg: Config, url: str) -> str | None:
    c = db.open_state(cfg.state)
    try:
        return find_document(c, [url])
    finally:
        c.close()


def _read(page, cfg: Config) -> tuple[dict, str, str]:
    """Return (text and details, extractor, kind)."""
    start = page.data[:1000].lstrip().lower()
    if start.startswith(b"%pdf") or page.content_type == "application/pdf":
        return convert_pdf(page.data, cfg.fetch["max_pdf_pages"]), PDF, "pdf"
    if page.content_type in ("text/html", "application/xhtml+xml") or start.startswith((b"<!doctype html", b"<html")):
        found = convert_html(page.data, page.url, page.charset)
        if reason := problem(found["title"], found["body"]):
            raise Refused("failed", reason)
        return found, HTML, "web"
    if page.content_type in ("text/markdown", "text/plain", "text/x-markdown"):
        try:
            own, body = split_properties(page.data.decode(page.charset or "utf-8").replace("\r\n", "\n"))
        except (UnicodeDecodeError, LookupError):
            raise Refused("unsupported", "The text has an unknown encoding")
        if not body.strip():
            raise Refused("failed", "The page has no text")
        heading = re.search(r"^# (.+)$", body, re.M)
        return {"title": own.get("title") or heading and heading.group(1).strip(), "author": own.get("author"), "body": body}, TEXT, "web"
    raise Refused("unsupported", f"{page.content_type} is not supported")
