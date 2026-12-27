"""Generated pages in dashboards/: safe text, links, and a write that never loses a change by hand.

A page ends with a mark that holds the hash of everything before it. So the program sees a change by hand without a record in the database."""
import os
import re
import unicodedata
from pathlib import Path

from .config import Config
from .errors import BrainError
from .git import git
from .ids import now
from .paths import safe_path, write_atomic
from .revisions import sha

FOLDER = "dashboards"
MARK = re.compile(rb"(.*)<!-- brain:([0-9a-f]{64}) -->\n", re.S)
# Characters that Markdown, Obsidian or a common plugin can act on. Each becomes its wide form, which looks similar and means nothing.
ACTIVE = re.compile(r"[\[\]|<>#^%$`*~\\{}@]|==+|::+|:(?=/)|(?<!\w)_|_(?!\w)|&(?=[#\w]+;)|(?<=www)\.", re.I)


def plain(text: str | None, limit: int = 100) -> str:
    """Text from a source or a page, as words only: no Markdown, HTML, link, tag, comment or query. Never put it at the start of a line."""
    text = " ".join("".join(" " if unicodedata.category(x) in ("Cc", "Zl", "Zp") else x for x in text or "" if unicodedata.category(x) not in ("Cf", "Cs")).split())
    text = text[:limit].rstrip() + "…" if len(text) > limit else text
    return ACTIVE.sub(lambda m: "".join(chr(ord(x) + 0xFEE0) for x in m.group()), text)


def link(path: str, text: str | None, heading: str = "") -> str:
    """An Obsidian link with the full path, because two files can have the same name. A name that a link cannot hold is shown as text."""
    name, shown = path.removesuffix(".md"), plain(text) or plain(path)
    return shown if re.search(r"[\[\]|#^\\\x00-\x1f]|%%", name) else f"[[{name}{'#' + heading if heading else ''}|{shown}]]"


def table(head: list[str], rows: list[list]) -> list[str]:
    """A `|` in a cell, as in a link with a name, gets a backslash. Without it, the cell ends there."""
    line = lambda cells: "| " + " | ".join(re.sub(r"(?<!\\)\|", r"\\|", str(x)) for x in cells) + " |"
    return [line(head), "|" + "|".join("---:" if rows and isinstance(x, int) else "---" for x in (rows[0] if rows else head)) + "|", *map(line, rows)]


def kept(cfg: Config, name: str) -> list[str]:
    """Earlier pages with changes by hand, until the user deletes them."""
    return sorted(f"{FOLDER}/{p.name}" for p in (cfg.vault / FOLDER).glob(f"{name}.edited-*.md"))


def write(cfg: Config, name: str, build) -> tuple[str, str | None]:
    """Replace the page with the lines that `build` gives. A page that is not exactly as the program wrote it is renamed first, and `build`
    runs after that, so the new page can name the copy. Returns both paths."""
    rel = f"{FOLDER}/{name}.md"
    path = cfg.vault.resolve() / rel
    if safe_path(cfg.vault, rel) != path:  # a link could lead to a page in wiki/, which must not be replaced
        raise BrainError("DASHBOARD_LINK", f"{rel} is a symbolic link, or its folder is one", "Remove the link. Nothing was changed.", 4)
    copy = None
    if path.exists() and not ours(path.read_bytes()):
        copy = _free(path, name)
        os.rename(path, copy)
    text = "\n".join(build()).encode() + b"\n\n"
    write_atomic(cfg.vault, rel, text + f"<!-- brain:{sha(text)} -->\n".encode())
    return rel, f"{FOLDER}/{copy.name}" if copy else None


def drop(cfg: Config, pattern: str) -> list[str]:
    """Delete generated pages. One with changes by hand stays, and its path is returned."""
    left = []
    for p in sorted((cfg.vault / FOLDER).glob(pattern)):
        rel = f"{FOLDER}/{p.name}"
        if safe_path(cfg.vault, rel) == cfg.vault.resolve() / rel and p.is_file() and ours(p.read_bytes()):
            p.unlink()
        else:
            left.append(rel)
    return left


def ours(data: bytes) -> bool:
    """Is this exactly what the program wrote? Everything else can have the user's text."""
    m = MARK.fullmatch(data)
    return bool(m) and sha(m.group(1)) == m.group(2).decode()


def _free(path: Path, name: str) -> Path:
    base, n = f"{name}.edited-{now().replace(':', '').replace('-', '')}", 1
    while (copy := path.with_name(f"{base}{'' if n == 1 else f'-{n}'}.md")).exists():
        n += 1
    return copy


def in_git(cfg: Config, rel: str) -> bool:
    """True if Git would save this page, because someone changed .gitignore or added the file."""
    return not git(cfg.vault, "check-ignore", "--", rel, check=False)
