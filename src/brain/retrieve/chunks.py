"""Cut a text into passages. Each passage is an exact piece of the text, so its words can be quoted."""
import re
from typing import NamedTuple

from ..core.markdown import fences
from ..core.quotes import plain

MAX, OVERLAP = 1400, 180  # characters; about 350 and 45 tokens of English


class Section(NamedTuple):
    locator: str  # the same names as `brain quote`: page=5, a heading, or start
    path: str
    start: int
    end: int


def sections(text: str) -> list[Section]:
    found, above, at, start, name, path = [], [], 0, 0, "start", ""
    for line, code in fences(text):
        if not code and (m := re.match(r"(#{1,6}) (.+)", line)):
            if text[start:at].strip():
                found.append(Section(name, path, start, at))
            level, title = len(m.group(1)), plain(m.group(2))
            above = [(n, t) for n, t in above if n < level] + [(level, title)]
            page = re.fullmatch(r"Page (\d+)", title)
            start, name, path = at, f"page={page.group(1)}" if page else title, " > ".join(t for _, t in above)
        at += len(line) + 1
    if text[start:].strip():
        found.append(Section(name, path, start, len(text)))
    return found


def chunks(text: str) -> list[tuple[Section, int, int]]:
    """Long sections are cut at the best place near the limit. Pieces of one section overlap a little."""
    out = []
    for s in sections(text):
        at = s.start
        while s.end - at > MAX:
            window = text[at:at + MAX]
            cut = next((i + len(mark) for mark in ("\n\n", "\n", ". ", " ") if (i := window.rfind(mark, MAX // 2)) > 0), MAX)
            out.append((s, at, at + cut))
            back = text.find(" ", at + cut - OVERLAP, at + cut)
            at = back + 1 if back > 0 else at + cut
        out.append((s, at, s.end))
    return out
