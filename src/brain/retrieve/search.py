"""Find passages by their words, and read a page or source. Wiki and sources are ranked apart, so many sources cannot hide a wiki page."""
import re
import unicodedata
from pathlib import Path

from ..core.config import Config
from ..core.errors import BrainError
from ..core.revisions import read_revision
from . import index
from .chunks import sections

WORDS = set("""a about am an and any are as at be been being but by can could did do does doing for from had has have how i if in into is it its me my of on or our
should so some than that the their them then there these they this those to us was we were what when where which who whom why will with would you your""".split())
PER_DOCUMENT = 2
READ = 20000


def search(cfg: Config, query: str, *, layer: str | None = None, kind: str | None = None, subject: str | None = None, rev: str | None = None, all_revisions: bool = False,
           limit: int = 5, private: bool = False, progress=lambda text: None) -> dict:
    if not 1 <= limit <= 20:
        raise BrainError("USAGE", "--limit must be from 1 to 20")
    terms, without = _terms(query)
    if not terms:
        raise BrainError("QUERY_EMPTY", "The query has no word to search for", "Use other words, or put the exact words in quotation marks")
    c, findings = index.ready(cfg, progress)
    try:
        where, args = ["1"], []
        for column, value in (("o.kind", kind), ("o.owner_id", rev)):
            if value:
                where.append(f"{column}=?")
                args.append(value)
        if subject:
            where.append("instr(o.subject, ?) > 0")
            args.append(subject)
        if not (all_revisions or rev):
            where.append("o.is_latest=1")
        # one ranking for both lists: bm25 with weights for title, heading, summary and text
        c.execute("CREATE TEMP TABLE m AS SELECT rowid AS chunk_id, bm25(chunk_fts, 5, 3, 2, 1) AS score FROM chunk_fts WHERE chunk_fts MATCH ?", (_match(terms, without),))
        c.execute(f"""CREATE TEMP TABLE hit AS SELECT m.chunk_id, m.score, o.layer, o.group_id, o.sensitivity='private' AND NOT ? AS hidden
                      FROM m CROSS JOIN chunk k USING(chunk_id) CROSS JOIN owner o USING(owner_id) WHERE {' AND '.join(where)}""", [private, *args])
        result = {"contract": "SearchResult/1", "mode": "lexical", "query": query}
        for name in ("wiki", "evidence"):
            if layer in (None, name):
                result[name] = _hits(c, name, limit, limit if rev else PER_DOCUMENT)
        hidden = c.execute("SELECT count(DISTINCT group_id) FROM hit WHERE hidden").fetchone()[0] if layer != "wiki" else 0
        absent = [t for t in terms if not c.execute("SELECT 1 FROM chunk_fts f JOIN chunk k ON k.chunk_id=f.rowid JOIN owner o USING(owner_id) WHERE chunk_fts MATCH ? AND (? OR o.sensitivity<>'private') LIMIT 1", (_quoted(t), private)).fetchone()]
        return {**result, "words_not_found": absent, "private_hidden": hidden, "findings": findings}
    finally:
        c.close()


def _terms(query: str) -> tuple[list[str], list[str]]:
    """Words and "exact phrases". A minus sign excludes. Every sign is text, never FTS5 syntax."""
    wanted, without, common = [], [], []
    for minus, phrase, word in re.findall(r'(?:(?<=\s)|^)(-?)(?:"([^"]+)"|(\S+))', unicodedata.normalize("NFC", query).replace("“", '"').replace("”", '"').replace("\0", "")):
        term = phrase or word.replace('"', " ")
        if not re.search(r"\w", term):
            continue
        plain = term.lower().strip("?!.,;:()[]'`*").strip()
        target = without if minus else common if not phrase and plain in WORDS else wanted
        if term not in target:
            target.append(term)
    return (wanted or common)[:40], without[:40]


def _quoted(term: str) -> str:
    return '"' + term.replace('"', " ") + '"'


def _match(terms: list[str], without: list[str]) -> str:
    found = "(" + " OR ".join(map(_quoted, terms)) + ")"
    return found + (" NOT (" + " OR ".join(map(_quoted, without)) + ")" if without else "")


def _hits(c, layer: str, limit: int, each: int) -> list[dict]:
    """The best passages of one layer, at most `each` from one document."""
    best, count = [], {}
    for r in c.execute("SELECT chunk_id, group_id FROM hit WHERE layer=? AND NOT hidden ORDER BY score, chunk_id", (layer,)):
        count[r["group_id"]] = count.get(r["group_id"], 0) + 1
        if count[r["group_id"]] <= each:
            best.append(r["chunk_id"])
            if len(best) == limit:
                break
    rows = [c.execute("SELECT o.*, k.locator, k.heading, k.body FROM chunk k JOIN owner o USING(owner_id) WHERE chunk_id=?", (i,)).fetchone() for i in best]
    return [{"contract": "SearchHit/1", "layer": layer, "rank": i, "owner_id": r["owner_id"], "title": r["title"], "locator": r["locator"], "heading": r["heading"], "kind": r["kind"], "path": r["path"],
             "observed_at": r["dated"] or "", "is_latest": bool(r["is_latest"]), "mode": "lexical", **{k: r[k] for k in ("status", "subject", "url") if r[k]},
             **({"sensitivity": r["sensitivity"]} if r["sensitivity"] != "public" else {}), "untrusted_text": r["body"].strip()} for i, r in enumerate(rows, 1)]


def read(cfg: Config, name: str, *, start: int = 0, limit: int = READ, private: bool = False) -> dict:
    """NAME is a revision, or the file name, path or ID of a wiki page. NAME#section gives one section."""
    name, _, wanted = name.strip().removeprefix("[[").removesuffix("]]").partition("#")
    if not 1 <= limit <= READ or start < 0:
        raise BrainError("USAGE", f"--max-chars must be from 1 to {READ}, and --from must not be negative")
    if re.fullmatch(r"[a-z]+_[A-Za-z0-9]+\.r\d+", name):
        meta, text = read_revision(cfg.vault, cfg.data, name)
        if meta["sensitivity"] == "private" and not private:
            raise BrainError("PRIVATE_TEXT", f"{name} is private. Its text was not shown.", "Only the user decides to add --private: an agent sends what it reads to its model provider", 4)
        about = {"layer": "evidence", "id": name, "title": meta.get("title"), "url": meta.get("canonical_url"), "observed_at": meta["observed_at"]}
    else:
        path = _page(cfg.vault, name)
        meta, text = index.page(path)
        about = {"layer": "wiki", "id": path.relative_to(cfg.vault).as_posix(), "title": meta.get("title") or path.stem, "status": meta.get("status"), "updated": meta.get("updated")}
    parts = sections(text)
    if wanted:
        key = _key(wanted)
        same = [s for s in parts if key in (_key(s.locator), _key(s.path))]
        if not same:
            raise BrainError("SECTION_NOT_FOUND", f"{name} has no section {wanted[:80]}", "Sections: " + "; ".join(list(dict.fromkeys(s.locator for s in parts))[:40]), untrusted_hint=True)
        text = "\n".join(_with_children(text, parts, s) for s in same)
    piece = text[start:start + limit]
    end = start + len(piece)
    return {"contract": "ReadResult/1", **about, "locator": wanted or None, "sections": list(dict.fromkeys(s.locator for s in parts))[:200], "chars": len(text), "next": end if end < len(text) else None, "untrusted_text": piece}


def _key(text: str) -> str:
    text = re.sub(r"^page[ =](\d+)$", r"page=\1", text.strip().lower())  # Obsidian links use the heading "Page 5"
    return " ".join(text.split())


def _with_children(text: str, parts: list, s) -> str:
    """A section with the sections below it, up to the next one at its level."""
    end = s.end
    for other in parts[parts.index(s) + 1:]:
        if not s.path or not other.path.startswith(s.path + " > "):
            break
        end = other.end
    return text[s.start:end]


def _page(vault: Path, name: str) -> Path:
    want = name.removesuffix(".md").strip("/").lower()
    pages = [p for p in sorted((vault / "wiki").rglob("*.md"), key=lambda p: (p.parent == vault / "wiki/index", p)) if index.inside(p, vault)]  # a page wins over the index of a domain
    for p in pages:
        if want and want in (p.stem.lower(), p.relative_to(vault).as_posix().removesuffix(".md").lower()):
            return p
    if want.startswith("pg-"):
        for p in pages:
            if index.page(p)[0].get("id") == want:
                return p
    raise BrainError("PAGE_NOT_FOUND", f"No wiki page or source revision {name[:80]}", "Find it with: brain search")
