"""Read a changelog: releases, their entries, and whether a version range contains a release."""
import re
from typing import NamedTuple

from ..core.markdown import CODE_SPAN, fences
from ..core.quotes import plain

VERSION = re.compile(r"(?<![\w.])v?(\d+(?:\.\d+)+)(?:[-.]?(?:a|b|rc|alpha|beta|dev|post)[-.]?\d*)?(?![\w.]*\d)", re.I)
DATE = re.compile(r"\b\d{4}[-./]\d{1,2}[-./]\d{1,2}\b|\b\d{1,2}[-./]\d{1,2}[-./]\d{4}\b")
NAME = re.compile(r"(?:^|[/_.\s-])(?:changelog|change-?log|changes|release[-_ ]?notes|releases|history|whats[-_ ]?new)(?:$|[/_.\s-])", re.I)


class Entry(NamedTuple):
    version: str | None
    text: str  # as in the source
    flat: str  # without marks, to compare


def is_changelog(kind: str | None, title: str | None, url: str | None) -> bool:
    return kind == "changelog" or bool(NAME.search((url or "").rstrip("/").rpartition("/")[2]) or NAME.search(title or ""))


def entries(text: str) -> list[Entry]:
    """List items and paragraphs, each with the version of the heading above it. A nested item belongs to its parent."""
    out, version, level, part = [], None, 0, []

    def flush():
        joined = "\n".join(part).strip()
        part.clear()
        if joined:
            out.append(Entry(version, joined, plain(re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", joined))))
    for line, code in fences(text):
        if not code and (m := re.match(r"(#{1,6}) (.+)", line)):
            flush()
            found = VERSION.search(DATE.sub(" ", m.group(2)))
            if found or len(m.group(1)) <= level:
                version, level = found.group(1) if found else None, len(m.group(1))
        elif not code and (re.match(r"(?:[-*+]|\d+[.)])\s", line) or not line.strip()):
            flush()
            part.append(line)
        else:
            part.append(line)
    flush()
    return out


def new_entries(old: str, new: str) -> list[Entry]:
    """What the new text adds. A correction in the entry of an old release is not news; the newest known release can still grow."""
    before = entries(old)
    known, versions = {e.flat for e in before}, {e.version for e in before if e.version}
    past = versions - {max(versions, key=_numbers, default=None)}
    return [e for e in entries(new) if e.flat not in known and e.version not in past]


def outside(applies: str | None, version: str | None) -> bool:
    """True only if the range surely does not contain the version, for example `>=0.18,<0.28` and 0.28.0."""
    if not applies or not version:
        return False
    for rule in applies.split(","):
        m = re.fullmatch(r"\s*(<=|>=|==|<|>)\s*v?(\d+(?:\.\d+)*)\s*", rule)
        if not m:
            continue
        a, b = _numbers(version), _numbers(m.group(2))
        size = max(len(a), len(b))
        a, b = a + (0,) * (size - len(a)), b + (0,) * (size - len(b))
        if not {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "==": a == b}[m.group(1)]:
            return True
    return False


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in version.split("."))


COMMON = set("true false none null import from def return class self http https www com org example json yaml toml html the and for with not str int bool list dict".split())


def identifiers(text: str, subject: str | None) -> tuple[set[str], set[str]]:
    """Names of code in a claim or a quote. The first set is sure: it was marked as code, or it has the form `name=` or `some_name` or `--flag`.
    The second set only looks like code, for example HTTPTransport. The package itself is in no set: each entry is about it."""
    sure, code = set(re.findall(r"(?<!\w)([A-Za-z_]\w{2,})\s?=(?!=)", text)) | set(re.findall(r"(?<![\w-])--[a-z][\w-]+", text)), []
    for m in CODE_SPAN.finditer(text):
        code += re.findall(r"[A-Za-z_]\w{2,}", m.group(1))
    words = re.findall(r"[A-Za-z_]\w{2,}", text)
    sure |= set(code) | {w for w in words if "_" in w.strip("_")}
    looks = {w for w in words if re.search(r"[a-z]", w) and re.search(r"[A-Z]", w[1:])}
    package = re.split(r"[/@]", subject)[-1].lower() if subject else ""
    keep = lambda names: {n for n in names if n.lower() not in COMMON and n.lower() != package}
    return keep(sure), keep(looks) - sure


KIND = r"(?:arg(?:ument)?|param(?:eter)?|option|keyword|flag|setting|method|function|class|field|attribute|property|command|module|decorator|exception)s?"


def named(entry: Entry, sure: set[str], looks: set[str]) -> list[str]:
    """The identifiers that an entry names. If the entry marks code, only its code counts. If not, an ordinary word such as `verify` counts
    only where the entry uses it as a name, for example "the verify argument"."""
    code = " ".join(m.group(1) for m in CODE_SPAN.finditer(entry.text))

    def there(name):
        word = rf"(?<![\w-]){re.escape(name)}(?![\w-])"
        if not code and name.isalpha() and name.islower():
            word = rf"{word}(?:\s?[=(]|\s+{KIND}\b)|\b{KIND}\s+{word}"
        return re.search(word, code or entry.flat)
    return sorted(n for n in (sure | looks if code else sure) if there(n))
