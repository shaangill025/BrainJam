"""PDF to text with one heading for each page: `## Page 5`. A quote can then name its page, and Obsidian can link to it.
The text keeps the line ends of the PDF. Tables and formulas lose their layout."""
import re
from collections import Counter

import pypdfium2
import pypdfium2.raw as raw

JUNK_TITLE = re.compile(r"^(untitled|title|document\d*|microsoft (word|powerpoint) ?-.*|.*\.(docx?|pptx?|tex|dvi|indd|pdf|qxd))$", re.I)
UNREADABLE = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\ufffd\ufffe\uffff\ue000-\uf8ff]")
SPLIT = re.compile(r"(\w*)[\x02\u00ad\ufffe](\r?\n)?(\w*)")


def extract(data: bytes, max_pages: int) -> dict:
    try:
        pdf = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as e:
        locked = "assword" in str(e) or "ecurity" in str(e)
        return {"refused": ["unsupported" if locked else "failed", "The PDF needs a password. Save a copy without one and ingest the file." if locked else "The PDF is damaged"]}
    if len(pdf) > max_pages:
        return {"refused": ["failed", f"The PDF has {len(pdf)} pages; the limit is {max_pages}. The user can change max_pdf_pages in [fetch] of brain.toml."]}
    pages, title = [], None
    for number in range(len(pdf)):
        try:
            text = pdf[number].get_textpage()
            pages.append(text.get_text_bounded())
        except pypdfium2.PdfiumError:
            pages.append("")
            continue
        if number == 0:
            title = _biggest(text)
    whole = "\n".join(pages)
    with_text = sum(len(p.split()) >= 3 for p in pages)
    if not whole.strip() or with_text * 5 < len(pages):
        return {"refused": ["unsupported", "The PDF has no text, so it is probably a scan. Text recognition is not supported."]}
    if len(UNREADABLE.findall(SPLIT.sub("", whole))) * 10 > len(whole):
        return {"refused": ["unsupported", "The fonts of the PDF do not say which letters they show, so its text cannot be read"]}
    whole_words = Counter(re.findall(r"\w+(?:-\w+)*", whole.lower()))
    body = "\n\n".join(f"## Page {n}\n\n{_clean(p, whole_words) or '(no text on this page)'}" for n, p in enumerate(pages, 1))
    info = pdf.get_metadata_dict()
    named = " ".join(info.get("Title", "").split())
    title = named if len(named) > 3 and not JUNK_TITLE.match(named) else title
    return {"title": title, "author": " ".join(info.get("Author", "").split()) or None, "body": body, "outline": _contents(pdf)}


def _clean(text: str, known: Counter) -> str:
    def join(m):
        """A word is split at a line end. Join it only if the document has the same word elsewhere. Else keep what is printed."""
        a, end, b = m.groups()
        return f"{a}-{b}" if known[f"{a}-{b}".lower()] else a + b if a and b and known[(a + b).lower()] else f"{a}-{end or ''}{b}"

    text = UNREADABLE.sub("", SPLIT.sub(join, text)).replace("\r", "")
    text = re.sub(r"<(?=[A-Za-z/!])", "&lt;", text)
    return re.sub(r"(?m)^(\s*)(#{1,6}\s|`{3}|~{3})", r"\1\\\2", text).strip()  # only our own lines are headings


def _biggest(text) -> str | None:
    """The horizontal text with the largest letters on the first page is usually the title. The metadata is often empty."""
    lines, letters = [[]], []
    for i in range(min(text.count_chars(), 5000)):
        char = chr(raw.FPDFText_GetUnicode(text.raw, i) or 32)
        if char in "\r\n":
            lines.append([])
        elif abs(raw.FPDFText_GetCharAngle(text.raw, i)) < 0.1:
            left, bottom, right, top = text.get_charbox(i, loose=True)
            lines[-1].append((char, round(top - bottom, 1)))
            letters += [round(top - bottom, 1)] if char.isalpha() else []
    sizes = Counter(letters)
    size = max((s for s, n in sizes.items() if n >= 8), default=None)
    if size is None:
        return None
    parts = []
    for line in lines:
        hit = [s for c, s in line if c.isalpha() and abs(s - size) < 0.5]
        if len(hit) * 2 > sum(c.isalpha() for c, _ in line) > 0:
            parts.append("".join(c for c, _ in line).strip())
        elif parts and line:
            break
    found = " ".join(" ".join(parts).split())
    return found if 4 <= len(found) <= 250 else None


def _contents(pdf) -> list[str]:
    found = []
    try:
        for entry in pdf.get_toc(max_depth=4):
            target = entry.get_dest()
            page = target.get_index() if target else None
            found.append(f"{'  ' * entry.level}{' '.join(entry.get_title().split())}" + (f" (page {page + 1})" if page is not None else ""))
            if len(found) == 100:
                break
    except pypdfium2.PdfiumError:
        pass
    return found
