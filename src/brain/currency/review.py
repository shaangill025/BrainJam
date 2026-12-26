"""The review list: what a check by meaning, or `brain` itself, found and only the user can decide.

A model reads pages and reports what it found. `brain` stores no copy of the words: a place is the hash of one paragraph, and the words are read
from the page again. So a changed paragraph closes the finding, and a finding that the user dismissed does not come back while its words are the same."""
import json
import re
from pathlib import Path

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import new_id, now
from ..core.paths import safe_path
from ..core.revisions import sha
from .recheck import _bounds

# severity, and how many places it needs
RULES = {"contradiction": ("warn", 2), "unsupported": ("warn", 1), "outdated_material": ("warn", 1), "duplicate": ("info", 2), "terminology": ("info", 2), "missing_link": ("info", 1)}
STORED = ("possible_duplicate", "fetch")  # findings of `brain` itself
MARK = "reviewed:"  # meta: the text of a page that a model read completely
BATCH = 10  # pages in one pass
STUDY = "learning"  # the name of the group for the files in learning/, which have no domain
SHORT = 15  # characters that a quote needs


def pages(cfg: Config, domain: str | None = None, everything: bool = False) -> dict:
    """The pages of one domain, or the study files, that changed since a model read them. One domain at a time, because a model misses more in a long text."""
    texts = _wiki(cfg)
    c = db.open_state(cfg.state)
    try:
        read = dict(c.execute("SELECT substr(key,?), value FROM meta WHERE key GLOB ?", (len(MARK) + 1, MARK + "*")).fetchall())
    finally:
        c.close()
    by = {}
    for path, text in sorted(texts.items()):
        if everything or read.get(path) != _mark(text):
            by.setdefault(_domain(path, text), []).append({"path": path, "title": _field(text, "title"), "mark": _mark(text), "read_before": path in read})
    known = {_domain(p, t) for p, t in texts.items()}
    if domain and domain not in known:
        raise BrainError("DOMAIN_UNKNOWN", f"No page has the domain {domain[:60]}", f"The domains are: {', '.join(sorted(known)) or 'none'}")
    chosen = domain or max(by, key=lambda k: (len(by[k]), k), default=None)
    todo = by.get(chosen, [])
    return {"contract": "ReviewPages/1", "ok": True, "domain": chosen, "pages": todo[:BATCH], "left": len(todo[BATCH:]), "other_domains": {k: len(v) for k, v in sorted(by.items()) if k != chosen}}


def add(cfg: Config, file: Path, model: str) -> dict:
    """Store what a model found, all or nothing. Each place needs words that are in the page now."""
    try:
        x = json.loads(file.read_text(encoding="utf-8"))
        given, read = x["findings"], x["read"]
        if x.get("contract") != "ReviewResult/1" or not all(isinstance(v, list) and all(isinstance(i, dict) for i in v) for v in (given, read)):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise BrainError("FINDING_INVALID", f"{file} is not a ReviewResult/1 file", 'Example: {"contract": "ReviewResult/1", "read": [{"path": "wiki/…", "mark": "…"}], "findings": []}')
    if not model.strip():
        raise BrainError("USAGE", "--model is empty")
    texts, wrong, rows = {}, [], []
    for i, f in enumerate(given, 1):
        try:
            rows.append(_checked(cfg, f, texts))
        except ValueError as e:
            wrong.append(f"finding {i}: {e}")
    if wrong:
        raise BrainError("FINDING_INVALID", "; ".join(wrong[:10]), "Nothing was stored. Correct these findings and send the complete file again")
    wiki = _wiki(cfg)
    fits = [r for r in read if r.get("path") in wiki and r.get("mark") == _mark(wiki[r["path"]])]
    out = {"added": [], "known": []}
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            _close(cfg, c)
            old = {(r["rule"], _key(json.loads(r["detail"])["places"])): r for r in _found(c, "1=1")}
            for rule, detail in rows:
                key = (rule, _key(detail["places"]))
                if (r := old.get(key)) and r["status"] != "fixed":
                    out["known"].append({"finding_id": r["finding_id"], "status": r["status"]})
                    continue
                name = r["finding_id"] if r else new_id("finding")  # a paragraph that is as it was before its correction
                text = json.dumps(detail | {"model": model.strip()}, ensure_ascii=False, sort_keys=True)
                if r:
                    c.execute("UPDATE finding SET status='open', detail=?, decided_by=NULL, decided_at=NULL WHERE finding_id=?", (text, name))
                else:
                    c.execute("INSERT INTO finding(finding_id,rule,target,severity,basis,detail,created_at) VALUES(?,?,?,?,'llm',?,?)", (name, rule, detail["places"][0]["path"], RULES[rule][0], text, now()))
                old[key] = c.execute("SELECT * FROM finding WHERE finding_id=?", (name,)).fetchone()
                out["added"].append(name)
            c.executemany("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", [(MARK + r["path"], r["mark"]) for r in fits])
    finally:
        c.close()
    return {"contract": "ReviewStored/1", "ok": True, **out, "read": len(fits), "read_again": [str(r.get("path")) for r in read if r not in fits]}


def _checked(cfg: Config, f: dict, texts: dict) -> tuple[str, dict]:
    rule, given = f.get("rule"), f.get("places")
    if rule not in RULES:
        raise ValueError(f"`rule` must be one of: {', '.join(RULES)}")
    if unknown := set(f) - {"rule", "places", "explanation", "settle"}:
        raise ValueError(f"unknown field: {', '.join(sorted(unknown))}")
    if not all(isinstance(f.get(k, ""), str) for k in ("explanation", "settle")) or not f.get("explanation", "").strip():
        raise ValueError("needs an `explanation`")
    if not isinstance(given, list) or not all(isinstance(p, dict) and isinstance(p.get("path"), str) and isinstance(p.get("quote"), str) for p in given):
        raise ValueError("`places` needs a list with `path` and `quote`")
    places = []
    for p in given:
        path, quote = p["path"], _flat(p["quote"])
        if path not in texts:
            texts[path] = _blocks(_read(cfg, path))
        if len(quote) < SHORT:
            raise ValueError(f"a quote needs at least {SHORT} characters")
        hit = next((b for b in texts[path] if quote in b["text"]), None)
        if not hit:
            raise ValueError(f"these words are not in one paragraph of {path}: \"{quote[:80]}\"")
        places.append({"path": path, "block": hit["hash"], "start": hit["text"].index(quote), "length": len(quote)})
    if len({(p["path"], p["block"]) for p in places}) < max(len(places), RULES[rule][1]):
        raise ValueError(f"`{rule}` needs {RULES[rule][1]} or more different paragraphs")
    if rule == "outdated_material" and not any(p["path"].startswith("learning/") for p in places):
        raise ValueError("`outdated_material` is about a file in learning/")
    if rule == "contradiction" and _never_together([next(b["text"] for b in texts[p["path"]] if b["hash"] == p["block"]) for p in places]):
        raise ValueError("these claims are about different versions, so both can be correct")
    return rule, {"places": places, "explanation": _flat(f["explanation"]), "settle": _flat(f.get("settle", "")) or None}


def _never_together(blocks: list[str]) -> bool:
    """Do all these claims name the same package, with version ranges of which no two have a version in common?"""
    given = [re.search(r"\[applies::\s*(\S+)\s+([^\]]+)\]", b) for b in blocks]
    if not all(given) or len({m[1] for m in given}) > 1:
        return False
    ranges = [_bounds(m[2]) for m in given]

    def before(a, b):
        """Does the range `a` end before `b` starts? `<0.28` and `>=0.28` have no version in common, but `<=0.28` and `>=0.28` have one."""
        ends = [(n, op != "<") for op, n in a if op in ("<", "<=", "==")]
        starts = [(n, op != ">") for op, n in b if op in (">", ">=", "==")]
        return any(end < start or end == start and not (with_end and with_start) for end, with_end in ends for start, with_start in starts)
    return all(before(a, b) or before(b, a) for i, a in enumerate(ranges) for b in ranges[i + 1:])


def report(cfg: Config, everything: bool = False) -> dict:
    """The list for the user. Claims have their own commands, so only their numbers are here. A page that could not be read asks for no decision, and
    a large import can have hundreds, so they are a number too, unless `everything`."""
    from ..wiki import claims
    from . import candidates, knowledge
    claims.ensure(cfg)
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            _close(cfg, c)
        docs, texts = knowledge.sources(c), {}
        out = [_shown(cfg, r, docs, texts) for r in c.execute("SELECT * FROM finding WHERE ? OR status IN ('open','accepted') AND rule<>'fetch' ORDER BY status<>'open', severity<>'warn', basis<>'llm', created_at, finding_id", (everything,)).fetchall()]
        waiting = candidates.waiting(c)
        later = sum(candidates.only_words(rows) for rows in waiting.values())
        return {"contract": "ReviewList/1", "ok": True, "findings": out, "claims": {"decide": len(waiting) - later, "later": later},
                "not_read": c.execute("SELECT count(*) FROM finding WHERE rule='fetch' AND status='open'").fetchone()[0]}
    finally:
        c.close()


def decide(cfg: Config, key: str, verdict: str, reason: str) -> dict:
    """`accepted`: the user agrees, and somebody must correct the pages. `dismissed`: it is no problem, and it does not come back."""
    if not (reason := _flat(reason)):
        raise BrainError("USAGE", "--reason is empty")
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            _close(cfg, c)
            r = c.execute("SELECT * FROM finding WHERE finding_id=?", (key,)).fetchone()
            if not r:
                raise BrainError("FINDING_UNKNOWN", f"No finding {key[:40]}", "List them with: brain review list")
            if r["status"] == "fixed":
                raise BrainError("FINDING_CLOSED", f"{key} is closed: its text changed, or the problem is gone", exit_code=4)
            if verdict == "accepted" and r["rule"] in STORED:
                raise BrainError("USAGE", "Only a finding about pages can be accepted. This one can be dismissed")
            if r["basis"] == "llm":
                c.execute("UPDATE finding SET detail=? WHERE finding_id=?", (json.dumps(json.loads(r["detail"]) | {"reason": reason}, ensure_ascii=False, sort_keys=True), key))
            c.execute("UPDATE finding SET status=?, decided_by='user', decided_at=? WHERE finding_id=?", (verdict, now(), key))
    finally:
        c.close()
    r = report(cfg, everything=True)
    return r | {"findings": [f for f in r["findings"] if f["finding_id"] == key]}


def open_ones(cfg: Config, c) -> list[dict]:
    """The findings of a model that still fit the pages. It writes nothing, for the dashboard."""
    texts = {}
    return [{"rule": r["rule"], "status": r["status"], "paths": [p["path"] for p in json.loads(r["detail"])["places"]]} for r in _found(c, "status IN ('open','accepted')") if _alive(cfg, r, texts)]


def _found(c, where: str) -> list:
    return c.execute(f"SELECT * FROM finding WHERE basis='llm' AND {where} ORDER BY created_at, finding_id").fetchall()


def _close(cfg: Config, c) -> None:
    texts = {}
    for r in _found(c, "status IN ('open','accepted')"):
        if not _alive(cfg, r, texts):
            c.execute("UPDATE finding SET status='fixed', decided_by='brain', decided_at=? WHERE finding_id=?", (now(), r["finding_id"]))


def _alive(cfg: Config, r, texts: dict) -> bool:
    return all(_block(cfg, p, texts) for p in json.loads(r["detail"])["places"])


def _block(cfg: Config, place: dict, texts: dict) -> dict | None:
    path = place["path"]
    if path not in texts:
        try:
            texts[path] = _blocks(_read(cfg, path))
        except ValueError:
            texts[path] = []
    return next((b for b in texts[path] if b["hash"] == place["block"]), None)


def _shown(cfg: Config, r, docs: dict, texts: dict) -> dict:
    out = {"finding_id": r["finding_id"], "rule": r["rule"], "severity": r["severity"], "status": r["status"], "created_at": r["created_at"], "places": [], "sources": [], "explanation": None, "settle": None, "found_by": "brain",
           "decision": {"by": r["decided_by"], "at": r["decided_at"], "reason": None} if r["decided_at"] else None}
    if r["basis"] == "llm":
        x = json.loads(r["detail"])
        for p in x["places"]:
            b = _block(cfg, p, texts)
            out["places"].append({"path": p["path"], "line": b and b["line"], "quote": b and b["text"][p["start"]:p["start"] + p["length"]]})
        if out["decision"]:
            out["decision"]["reason"] = x.get("reason")
        return out | {"explanation": x["explanation"], "settle": x["settle"], "found_by": x["model"]}

    def source(d):
        return {"doc_id": None, "title": None} if not d or d["private"] else {"doc_id": d["doc_id"], "title": d["title"]}
    if r["rule"] == "possible_duplicate":
        out["sources"] = [source(docs.get(k)) for k in (r["target"], r["detail"].rpartition(" ")[2])]
    else:  # an address without a public source has no other record, so it is not shown
        d = next((d for d in docs.values() if d["canonical_url"] == r["target"] and not d["private"]), None)
        out |= {"sources": [source(d)], "explanation": r["detail"] if d else r["detail"].partition(":")[0]}
    return out


# ---- pages

def _read(cfg: Config, path: str) -> str:
    p = Path(path)
    if p.suffix != ".md" or p.is_absolute() or ".." in p.parts or p.parts[0] not in ("wiki", "learning") or path in ("wiki/index.md", "wiki/log.md"):
        raise ValueError(f"{path[:100]} is not a page in wiki/ or learning/")
    try:
        file = safe_path(cfg.vault, path)
        if file != cfg.vault.resolve() / path:  # a link could lead to a file that the user keeps for themself
            raise ValueError
        return file.read_text(encoding="utf-8")
    except (OSError, ValueError, BrainError):
        raise ValueError(f"{path[:100]} cannot be read") from None


def _domain(path: str, text: str) -> str:
    return STUDY if path.startswith("learning/") else _field(text, "domain") or "(none)"


def _wiki(cfg: Config) -> dict[str, str]:
    """Each page of the wiki and each study file, without links, because a link could lead to a private file."""
    return {p.relative_to(cfg.vault).as_posix(): p.read_text(encoding="utf-8", errors="replace") for p in sorted([*(cfg.vault / "wiki").glob("*/*.md"), *(cfg.vault / "learning").rglob("*.md")])
            if p.parent.name != "index" and p.resolve() == cfg.vault.resolve() / p.relative_to(cfg.vault)}


def _blocks(text: str) -> list[dict]:
    """Paragraphs, and each list item, heading or table row alone. Without the properties at the start, because a new date there is no correction."""
    head = re.match(r"---\n.*?\n---\n", text, re.S)
    out, start = [], None
    for i, line in enumerate([*text.split("\n"), ""], 1):
        if head and i <= head[0].count("\n"):
            continue
        if not line.strip():
            start = None
        elif start is None or re.match(r"\s*(?:[-*+]|\d+[.)])\s|\s*\||#{1,6}\s|\[\^", line):
            start = {"line": i, "text": _flat(line)}
            out.append(start)
        else:
            start["text"] += " " + _flat(line)
    return [b | {"hash": sha(b["text"])[:16]} for b in out]


def _flat(text: str) -> str:
    return " ".join(text.split())


def _key(places: list[dict]) -> tuple:
    return tuple(sorted((p["path"], p["block"]) for p in places))


def _mark(text: str) -> str:
    return sha(text)[:16]


def _field(text: str, name: str) -> str | None:
    head = re.match(r"---\n(.*?)\n---\n", text, re.S)
    found = head and re.search(rf"(?m)^{name}:\s*(.+?)\s*$", head[1])
    return found[1].strip("\"'") if found else None
