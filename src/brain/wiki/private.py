"""Words of a private source in a page. Each model that reads the wiki sees them, and Git keeps them, so the user must agree to each new one.

A run that nobody watches has nobody to agree: it may not name a private source at all, and gets the same answer for right and wrong words."""
import re

from ..core import forgotten
from ..core.errors import BrainError
from ..core.git import git_bytes
from ..core.revisions import parse_raw

RUN = 8  # equal words in a row; fewer are often a coincidence


def documents(c) -> set[str]:
    return {r[0].lower() for r in c.execute("SELECT doc_id FROM document WHERE sensitivity='private'")}


def named(text: str, docs: set[str]) -> set[str]:
    """The lines that name one of these documents, each with the lines that continue it. A quote can be on such a line."""
    out, block = [], None
    for line in text.replace("\r\n", "\n").split("\n"):
        if docs & set(re.findall(r"[a-z]+_[a-z0-9]+", line.lower())):
            block = [line]
            out.append(block)
        elif block and re.match(r"(?: {2,}|\t)\S", line):
            block.append(line)
        else:
            block = None
    return {" ".join(" ".join(x).split()) for x in out}


def refuse(c, name: str, new: str, *old: str) -> None:
    """For a proposal: no new or changed line about a private source. What the page had before may stay."""
    docs = documents(c)
    if named(new, docs) - {x for t in old for x in named(t, docs)}:
        raise BrainError("PRIVATE_SOURCE", f"{name} would have a new or changed line about a private source. Nothing was checked or saved.", "Only an attended run can cite a private source, because the user must agree. Leave these lines as they were", 4)


def new_words(cfg, c, head: str, names: list[str]) -> list[dict]:
    """In the current Git index: the new lines with words of a private source."""
    docs = documents(c)
    if not docs or not names:
        return []
    old = [git_bytes(cfg.vault, "cat-file", "blob", f"{head}:{n}", check=False).decode(errors="replace") for n in names]
    known, had = {x for t in old for x, _ in _runs(t.split("\n"))}, {x for t in old for x in named(t, docs)}
    added, wanted = {}, set()
    for n in names:
        diff = git_bytes(cfg.vault, "--literal-pathspecs", "diff", "--cached", "-U0", "--no-renames", "--no-color", "--no-ext-diff", "--no-textconv", head, "--", n).decode(errors="replace")
        added[n] = [x[1:] for x in diff.partition("\n@@")[2].split("\n") if x.startswith("+")]
        wanted |= {x for x, _ in _runs(added[n])} - known
    found = set()
    for (rev,) in c.execute(f"SELECT rev_id FROM revision r JOIN document d USING(doc_id) WHERE d.sensitivity='private' AND NOT {forgotten.gone('r')}").fetchall() if wanted else []:
        if (hidden := cfg.data / "restricted" / f"{rev}.md").exists():
            found |= wanted & {x for x, _ in _runs(parse_raw(hidden)[1].split("\n"))}
    out = []
    for n, lines in added.items():
        hit = {i for x, at in _runs(lines) if x in found for i in at} | {i for i, line in enumerate(lines) if named(line, docs) - had and named("\n".join(lines[i:]), docs) - had}
        out += [{"about": "private_text", "file": n, "text": lines[i].strip()[:500]} for i in sorted(hit)]
    return out


def _runs(lines: list[str]):
    """Each run of words, with the numbers of its lines."""
    words = [(w, i) for i, line in enumerate(lines) for w in re.findall(r"\w+", line.lower())]
    for i in range(len(words) - RUN + 1):
        part = words[i:i + RUN]
        yield " ".join(w for w, _ in part), {n for _, n in part}
