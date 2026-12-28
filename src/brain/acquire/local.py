"""Connector for one local file: Markdown, text, saved HTML, PDF or the captions of a video."""
import json
import re
from pathlib import Path

from ..core.config import Config
from ..core.errors import BrainError
from .address import rule
from .captions import convert_captions
from .convert import convert_html, convert_pdf
from .fetch import Refused
from .store import store
from .text import canonical_url

TEXT, PDF, CODE, CAPTIONS = "text@1", "pdf@1", "code@1", "captions@1"


def split_properties(text: str) -> tuple[dict, str]:
    """Web Clipper files start with properties. Use title, author, source and dates; the blob keeps the rest."""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}, text
    found = {}
    for key, value, items in re.findall(r"^(title|author|source|url|published|created):[ \t]*(.*)((?:\n[ \t]*-[ \t].*)*)", m.group(1), re.M):
        values = [value] if value.strip() else re.findall(r"^[ \t]*-[ \t](.*)", items, re.M)  # Web Clipper writes the authors as a list of links
        if value := ", ".join(filter(None, map(_value, values))):
            found[key] = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]\]", r"\1", value) if key == "author" else value
    return found, text[m.end():]


def _value(text: str) -> str:
    try:
        read = json.loads(text) if text.strip().startswith('"') else None  # with escaped quotation marks inside
    except ValueError:
        read = None
    return " ".join((read or text.strip().strip("\"'")).split())


def ingest_file(cfg: Config, source: Path, *, url=None, title=None, author=None, kind=None, subject=None, subject_version=None, sensitivity="public") -> dict:
    source = source.expanduser()
    if not source.is_file():
        raise BrainError("FILE_NOT_FOUND", f"No file at {source}", "Give a local file, or a web address that starts with https://")
    if source.suffix.lower() not in READERS:
        raise BrainError("FORMAT_UNSUPPORTED", f"{source.suffix or 'This file type'} is not supported yet", f"Supported: {', '.join(READERS)}. For an export with many items, use: brain import")
    if source.stat().st_size > cfg.fetch["max_bytes"]:
        raise BrainError("FILE_TOO_LARGE", f"More than {cfg.fetch['max_bytes']} bytes")
    data = source.read_bytes()
    try:
        found, extractor, natural = READERS[source.suffix.lower()](data, cfg, url)
    except Refused as e:
        raise BrainError("FILE_NOT_READABLE", f"{source.name}: {e.reason}", exit_code=2)
    address = url or found.get("url")
    known = rule(address) if address else None
    meta = {"kind": kind or natural or ("web" if address else "note"), "origin": "file", "canonical_url": canonical_url(address) if address else None,
            "title": title or found.get("title") or source.stem, "author": author or found.get("author"), "published_at": found.get("published_at"),
            "subject": subject, "subject_version": subject_version or known and known.version, "extractor": extractor}
    return store(cfg, data, found["body"], meta, sensitivity=sensitivity, contents=found.get("outline"), asked=address)


def _text(data: bytes, cfg, url):
    try:
        own, body = split_properties(data.decode("utf-8").replace("\r\n", "\n"))
    except UnicodeDecodeError:
        raise BrainError("FILE_NOT_TEXT", "The file is not UTF-8 text")
    address = next((own[k] for k in ("source", "url") if own.get(k, "").startswith("http")), None)
    heading = re.search(r"^# (.+)$", body, re.M)
    return {"title": own.get("title") or heading and heading.group(1).strip(), "author": own.get("author"), "published_at": own.get("published"), "url": address, "body": body}, TEXT, None


def _html(data: bytes, cfg, url):
    saved = re.search(rb"<!-- saved from url=\(\d+\)(https?://[^\s>]+)", data[:2000])  # Chrome writes this
    address = url or saved and saved.group(1).decode(errors="replace") or ""
    found = convert_html(data, address)
    return {**found, "url": address or None}, found["extractor"], "web"


def _captions(data: bytes, cfg, url):
    return {**convert_captions(data), "url": None}, CAPTIONS, "video"


def _pdf(data: bytes, cfg, url):
    return convert_pdf(data, cfg.fetch["max_pdf_pages"]), PDF, "pdf"


READERS = {".md": _text, ".markdown": _text, ".txt": _text, ".html": _html, ".htm": _html, ".pdf": _pdf, ".vtt": _captions, ".srt": _captions}
