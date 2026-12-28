"""The index of the wiki as text: one file, or a list of domains with one file for each. Nothing here reads or writes a file.

An entry is one line. A split moves lines and never writes them again, so no link and no word of the user is lost."""
import hashlib
import re
from collections import Counter

MAIN, FOLDER = "wiki/index.md", "wiki/index/"
BYTES, ENTRIES = 40_000, 200
ITEM = re.compile(r"\s*(?:[-*+]|\d+[.)])\s")
LINK = re.compile(r"\[\[([^\]|#]+)")


def is_index(name: str) -> bool:
    return name == MAIN or name.startswith(FOLDER)


def key(line: str) -> str:
    """What the line is about: its first link, or the line itself."""
    m = LINK.search(line)
    return (m[1] if m else line).strip().removesuffix(".md")


def large(text: str, entries: int) -> bool:
    return entries > ENTRIES or len(text.encode()) > BYTES


def file_for(domain: str, taken: set[str]) -> str:
    """The file of a domain. A page with the same name keeps its name, because links use it."""
    slug = re.sub(r"[^a-z0-9_-]+", "-", domain.lower()).strip("-") or "domain-" + hashlib.sha256(domain.encode()).hexdigest()[:6]
    return f"{FOLDER}{slug}{'-index' if slug in taken | {'index', 'log'} else ''}.md"


def split(files: dict[str, str], domain, taken: set[str]) -> dict[str, str]:
    """Move each entry of the main index to the file of its domain. `domain(key)` is None for a line that is not an entry of a page; it stays, as each line that is not a list item."""
    out, kept, last = {n: t.rstrip("\n").split("\n") for n, t in files.items() if n != MAIN}, [], None
    code = False
    for line in files[MAIN].rstrip("\n").split("\n"):
        code ^= line.lstrip().startswith("```")
        about = domain(key(line)) if ITEM.match(line) and LINK.search(line) and not code else None
        if about:
            last = file_for(about, taken)
            out.setdefault(last, [f"# {' '.join(about.split())}", ""]).append(line.strip())
        elif last and line[:1].isspace() and line.strip():  # more text of the entry above
            out[last].append(line)
        else:
            last = None
            kept.append(line)
    named = {key(x) for x in kept}
    while kept and not kept[-1].strip():
        kept.pop()
    new = [f"- [[{n.removesuffix('.md')}|{n.removeprefix(FOLDER).removesuffix('.md')}]]" for n in sorted(out) if n.removesuffix(".md") not in named]
    gap = [""] if new and kept and not kept[-1].startswith("- [[" + FOLDER) else []
    return {MAIN: _text(kept + gap + new), **{n: _text(x) for n, x in out.items()}}


def links(files: dict[str, str]) -> Counter:
    """All links, without those from the main index to the files of the domains."""
    return Counter(x.strip() for t in files.values() for x in LINK.findall(t) if not x.strip().startswith(FOLDER))


def solve(base: dict[str, str], ours: dict[str, str], theirs: dict[str, str], home) -> dict[str, str]:
    """Bring the step from `base` to `theirs` into `ours`, entry by entry. The files can be divided in another way on each side: a merge or an undo can meet a split.
    `home(key)` names the file of the domain of a page, if `ours` has one."""
    count = lambda files: Counter(x for t in files.values() for x in t.split("\n") if x.strip())
    place = lambda files: {x: n for n, t in files.items() for x in t.split("\n") if x.strip()}
    before, after = count(base), count(theirs)
    removed, added, was, now = before - after, after - before, place(base), place(theirs)
    fresh, gone = {key(x): x for t in theirs.values() for x in t.split("\n") if added[x]}, base.keys() - theirs.keys()
    out = {n: [] for n in [*ours, *(theirs.keys() - base.keys())]}
    out.setdefault(MAIN, [])
    for n in theirs.keys() - base.keys():
        if (first := theirs[n].split("\n")[0]).startswith("#") and not out[n]:
            out[n] = [first]
            fresh.pop(key(first), None)
    moved = []
    for name, text in ours.items():
        for line in text.rstrip("\n").split("\n"):
            if removed[line] > 0:
                removed[line] -= 1
                if key(line) not in fresh:
                    continue
                line = fresh.pop(key(line))  # the entry has new words
            to = now[line] if line in now and line in was and now[line] != was[line] else name
            if to != name or name in gone:
                if line.strip():
                    moved.append((MAIN if to in gone else to, line))
            else:
                out[name].append(line)
    present = {key(x) for lines in [*out.values(), [x for _, x in moved]] for x in lines}
    moved += [(home(k) or MAIN if now[x] == MAIN or now[x] not in out or now[x] in gone else now[x], x) for k, x in fresh.items() if k not in present]
    for name, line in moved:
        while out[name] and not out[name][-1].strip():
            out[name].pop()
        out[name] += ["", line] if out[name] and out[name][-1].startswith("#") else [line]
    return {n: _text(x) for n, x in out.items() if n not in gone or n == MAIN}


def _text(lines: list[str]) -> str:
    return "\n".join(lines).rstrip("\n") + "\n"
