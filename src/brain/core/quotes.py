"""Is a quote really in a stored revision, and where? Only spacing and Markdown marks may differ. Words and punctuation may not."""
import re
import unicodedata
from collections import Counter

from .errors import BrainError

LINK = re.compile(r"!?\[([^\[\]]*)\]\([^()\s]*(?:\s\"[^\"]*\")?\)")


def _flat(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def plain(text: str) -> str:
    """The words as a reader sees them: no link targets, bold marks, code marks or quote marks at the line start."""
    text = LINK.sub(r"\1", re.sub(r"(?m)^\s*(?:>\s?)+", "", text))
    return _flat(re.sub(r"\*\*|__|`", "", text).replace("&lt;", "<"))


class Source:
    """The text of one revision, prepared for many quotes."""

    def __init__(self, body: str):
        self.body, self.forms = body, {}

    def line(self, quote: str) -> int | None:
        """The number of the line where the quote starts. The first line has the number 0, so in a code block it is the line of the file."""
        for clean in (_flat, plain):
            words, length = clean(quote), 0
            at = self._form(clean).find(words) if words else -1
            for n, line in enumerate(self.body.split("\n") if at >= 0 else []):
                length += len(flat) + 1 if (flat := clean(line)) else 0
                if length > at:
                    return n
        return None

    def _form(self, clean):
        if clean not in self.forms:
            self.forms[clean] = clean(self.body)
        return self.forms[clean]

    def find(self, quote: str) -> str | None:
        """The locator of the quote (`page=5`, or the heading above it, or `start`), or None if the words are not there."""
        for clean in (_flat, plain):
            words = clean(quote)
            at = self._form(clean).find(words) if words else -1
            if at >= 0:
                return self._locator(clean, at)
        return None

    def _locator(self, clean, at: int) -> str:
        length, heading, code = 0, "start", False
        for line in self.body.split("\n"):
            flat = clean(line)
            if length > at:
                break
            if line.startswith("```"):
                code = not code
            if not code and (m := re.match(r"#{1,6} (.+)", line)):
                heading = plain(m.group(1))
            length += len(flat) + 1 if flat else 0
        page = re.fullmatch(r"Page (\d+)", heading)
        return f"page={page.group(1)}" if page else heading

    def closest(self, quote: str) -> str | None:
        """The passage that shares the most words with a wrong quote. It helps the writer to correct it."""
        want, words = Counter(plain(quote).lower().split()), self._form(plain).split()
        size, have, best, place = sum(want.values()), Counter(), 0, 0
        shared = 0
        for i, word in enumerate(words):
            w = word.lower()
            have[w] += 1
            shared += have[w] <= want[w]
            if i >= size:
                old = words[i - size].lower()
                shared -= have[old] <= want[old]
                have[old] -= 1
            if shared > best:
                best, place = shared, i
        if not size or best / size < 0.6:
            return None
        return " ".join(words[max(place - size + 1, 0):place + 1])[:300]


def check_length(quote: str) -> bool:
    """Short quotes prove nothing. A piece of code may be short."""
    code = len(quote) > 2 and quote.startswith("`") and quote.endswith("`")
    return code or len(_flat(quote)) >= 25 and len(quote.split()) >= 5


def verify(cfg, rev_id: str, quote: str, private: bool = False, closed: bool = False) -> dict:
    from .revisions import read_revision
    if not re.fullmatch(r"[a-z]+_[A-Za-z0-9]+\.r\d+", rev_id):
        raise BrainError("REVISION_UNKNOWN", f"{rev_id[:80]} is not a revision ID", "Example: res_d971caabd13a.r1")
    meta, body = read_revision(cfg.vault, cfg.data, rev_id)
    if meta["sensitivity"] == "private" and closed and not private:  # also "not found" would say something about the text
        raise BrainError("PRIVATE_TEXT", f"{rev_id} is private. The quote was not checked.", "Only the user can permit it", 4)
    source = Source(body)
    locator = source.find(quote)
    place = {"line": source.line(quote) + _empty_start(cfg, meta)} if locator and str(meta.get("extractor")).startswith("code@") else {}
    return {"contract": "EvidenceRef/1", "rev_id": rev_id, "quote": quote, "found": locator is not None, "long_enough": check_length(quote),
            **({"locator": locator, **place} if locator else {"closest": source.closest(quote) if private or meta["sensitivity"] != "private" else None})}


def _empty_start(cfg, meta: dict) -> int:
    """Empty lines at the start of a file are not in the stored text, but they count for the number of a line."""
    kept = cfg.data / f"blobs/{meta['blob_sha256'][:2]}/{meta['blob_sha256']}"
    data = kept.read_bytes().replace(b"\r\n", b"\n") if kept.is_file() else b""
    return len(data) - len(data.lstrip(b"\n"))
