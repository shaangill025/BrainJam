"""Which stored sources wait for the wiki. The rules read only stored data and `[triage]` in brain.toml: no model, no network, and nothing is written
into the wiki. A rule changes only a source that nobody chose, and only up to the limit.

A choice is one row in `job` with the stage `triage`, so `brain forget` removes it with the source. `last_error` holds {"by": "user"} or
{"by": "rule", "why": ..., "rev": ...}. A queued source without such a row was asked for, or its text changed after it was used."""
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from ..core import db, forgotten
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import now
from ..core.revisions import read_revision
from .store import find_document
from .text import canonical_url

FEWEST = 40  # words of a post without a link
QUEUE = ("site", "words", "wiki", "links")  # the first ones get the free places first
ADDRESS = re.compile(r"https?://[^\s<>()\[\]\"'`|\\]+", re.I)


def run(cfg: Config, *, dry_run: bool = False, everything: bool = False, private: bool = False) -> dict:
    rules, c = cfg.triage, db.open_state(cfg.state)
    try:
        with db.transaction(c):  # the numbers and the changes are from one moment
            docs, chosen = _stored(c), records(c)
            wiki, links = _in_wiki(cfg, c), _links(c)
            kept, why, before = Counter(), {}, set()
            for key, d in docs.items():
                mark = chosen.get(key, {})
                mine = d["triage"] == "queued" and mark.get("by") == "rule" and mark["rev"] == d["rev_id"]
                if d["triage"] == "synthesized" or mark.get("by") == "user" or d["triage"] == "queued" and not mine:
                    kept["synthesized" if d["triage"] == "synthesized" else "chosen" if mark.get("by") == "user" else "asked"] += 1
                    continue
                before |= {key} if mine else set()
                why[key] = _why(cfg, c, d, rules, wiki, links)
            # What waits stays: a new import does not push it out. Then the order of the rules, then more links, then the newest.
            order = sorted((k for k, x in why.items() if x in QUEUE), key=lambda k: (k not in before, QUEUE.index(why[k]), -links[k]))
            selected = order[:rules["limit"]]
            why |= {k: "limit" for k in order[rules["limit"]:]}
            for key in () if dry_run else why:
                if key in selected:
                    _choose(c, key, "queued", {"by": "rule", "why": why[key], "rev": docs[key]["rev_id"]})
                elif key in before:
                    _choose(c, key, "indexed", None)
    finally:
        c.close()

    def show(key):
        d = docs[key]
        hidden = d["sensitivity"] == "private" and not private
        return {"doc_id": None if hidden and not key.startswith(("res_", "file_")) else key, "title": None if hidden else d["title"], "url": None if hidden else d["canonical_url"], "private": d["sensitivity"] == "private",
                "state": "queued" if key in selected else "indexed", "why": why[key], "links": links[key], "changed": (key in before) != (key in selected)}
    left = [k for k in docs if k in before and k not in selected]
    return {"contract": "TriageResult/1", "ok": True, "dry_run": dry_run, "rules": rules, "selected": [show(k) for k in selected], "taken_out": [show(k) for k in left], "indexed_by_reason": dict(Counter(why[k] for k in why if k not in selected)),
            "not_touched": {k: kept[k] for k in ("asked", "chosen", "synthesized")}, **({"others": [show(k) for k in why if k not in selected and k not in left]} if everything else {})}


def choose(cfg: Config, state: str, names: list[str]) -> dict:
    """The user decides. All of these sources, or none. No rule changes it later."""
    from ..currency.changes import find
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            docs, keys = _stored(c, aside=True), list(dict.fromkeys(find(c, n) for n in names))
            for key in keys:
                if docs[key]["triage"] == "synthesized" and state == "indexed":
                    raise BrainError("ALREADY_USED", f"{key} is worked into the wiki already", "Nothing was changed")
                _choose(c, key, state, {"by": "user"})
    finally:
        c.close()
    return {"contract": "TriageChoice/1", "ok": True, "state": state, "sources": keys}


def records(c) -> dict[str, dict]:
    return {r[0]: json.loads(r[1]) for r in c.execute("SELECT target_id, last_error FROM job WHERE stage='triage' AND input_key='choice'")}


def _choose(c, key: str, state: str, mark: dict | None) -> None:
    c.execute("UPDATE document SET triage=? WHERE doc_id=? AND triage<>?", (state, key, state))
    if mark:
        c.execute("""INSERT INTO job(stage,target_id,input_key,status,last_error,updated_at) VALUES('triage',?,'choice','done',?,?)
                     ON CONFLICT(stage,target_id,input_key) DO UPDATE SET last_error=excluded.last_error, updated_at=excluded.updated_at WHERE last_error<>excluded.last_error""", (key, json.dumps(mark), now()))
    else:
        c.execute("DELETE FROM job WHERE stage='triage' AND target_id=?", (key,))


def _stored(c, aside: bool = False) -> dict[str, dict]:
    """The newest first. Without the sources that have no useful text."""
    return {r["doc_id"]: dict(r) for r in c.execute(f"""SELECT d.*, (SELECT rev_id FROM revision r WHERE r.doc_id=d.doc_id AND NOT {forgotten.gone('r')} ORDER BY seq DESC LIMIT 1) AS rev_id
                                                        FROM document d WHERE merged_into IS NULL AND (? OR triage<>'skipped') ORDER BY captured_at DESC, doc_id""", (aside,)) if r["rev_id"]}


# ---- the rules, in their order

def _why(cfg: Config, c, d: dict, rules: dict, wiki: set, links: Counter) -> str:
    url, title = d["canonical_url"] or "", d["title"] or ""
    if any(_below(url, x) for x in rules["index_sites"]):
        return "index_site"
    if any(_below(url, x) for x in rules["queue_sites"]):
        return "site"
    if any(re.search(rf"(?<!\w){re.escape(x)}(?!\w)", title, re.I) for x in rules["queue_words"]):
        return "words"
    if d["kind"] == "post" and _short(cfg, c, d):
        return "short_post"
    return "wiki" if d["doc_id"] in wiki else "links" if rules["linked_from"] and links[d["doc_id"]] >= rules["linked_from"] else "no_rule"


def _below(url: str, place: str) -> bool:
    """`example.org/docs` has /docs, all below /docs/, and the same on a host such as www.example.org. It does not have /docs2."""
    u, (host, _, path) = urlsplit(url), re.sub(r"^https?://", "", place, flags=re.I).partition("/")
    path = f"/{path.strip('/')}/" if path.strip("/") else "/"
    return f".{u.hostname or ''}".endswith("." + host.lower().removeprefix("www.")) and (u.path.rstrip("/") + "/").startswith(path)


def _short(cfg: Config, c, d: dict) -> bool:
    if c.execute("SELECT 1 FROM document_link WHERE from_doc=? AND relation='links_to'", (d["doc_id"],)).fetchone():
        return False
    try:
        return len(read_revision(cfg.vault, cfg.data, d["rev_id"])[1].split()) < FEWEST
    except (BrainError, OSError, UnicodeDecodeError):
        return False  # `doctor` reports it


def _links(c) -> Counter:
    """How many other sources link to each source."""
    return Counter(dict(c.execute("""SELECT COALESCE(t.merged_into, t.doc_id), count(DISTINCT l.from_doc) FROM document_link l JOIN document t ON t.doc_id=l.to_doc
                                     WHERE l.relation IN ('links_to','quotes') GROUP BY 1""").fetchall()))


def _in_wiki(cfg: Config, c) -> set[str]:
    """Sources whose address is in a page. Somebody thought that they matter, but no page has a quote from them."""
    found = set()
    for p in (cfg.vault / "wiki").rglob("*.md"):
        if not p.is_symlink():
            found |= {a.rstrip(".,;:!?*_") for a in ADDRESS.findall(Path(p).read_text(errors="replace"))}
    docs = set()
    for address in found:
        try:
            docs.add(find_document(c, [canonical_url(address)]))
        except BrainError:
            continue
    return docs - {None}
