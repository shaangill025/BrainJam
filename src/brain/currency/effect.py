"""What uses a claim: the places in pages and study files that name it, the questions, and the skills. It only looks. The user and an agent
correct the pages, and a place that is corrected is no longer in the list."""
import re

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.git import git
from .recheck import BEFORE, _bounds

SHOWN = ("wiki", "learning", ":(exclude)wiki/log.md")  # the log tells history. `notes/` and `personal/` belong to the user and are never searched


def report(cfg: Config, only: str | None = None) -> dict:
    """One claim, also before a verdict. Or all claims that the user called affected and that still leave work."""
    from ..wiki import claims
    claims.ensure(cfg)
    c = db.open_state(cfg.state)
    try:
        if only and not c.execute("SELECT 1 FROM claim WHERE claim_id=?", (only,)).fetchone():
            raise BrainError("CLAIM_UNKNOWN", f"No claim {only[:40]}", "List them with: brain claim list")
        commit = claims.synced(c)
        here = {f["claim_id"]: f for f in claims.read(cfg, commit, quotes=False)}
        out = []
        for r in c.execute("""SELECT k.claim_id, k.state, k.successor_id, v.decided_at, v.rationale FROM claim k LEFT JOIN
                              (SELECT *, ROW_NUMBER() OVER (PARTITION BY claim_id ORDER BY decided_at DESC, rowid DESC) AS n FROM claim_impact WHERE basis='human') v ON v.claim_id=k.claim_id AND v.n=1 AND v.verdict='affected'
                              WHERE CASE WHEN ?1 IS NULL THEN v.claim_id IS NOT NULL AND k.state<>'current' ELSE k.claim_id=?1 END ORDER BY v.decided_at, k.claim_id""", (only,)).fetchall():
            key, active = r["claim_id"], r["state"] in claims.ACTIVE
            places = _places(cfg, commit, key, here.get(key, {}).get("page"), active)
            questions = _questions(c, key, r["decided_at"])
            if not only and not active and not places and not any(q["state"] == "in_use" for q in questions):
                continue  # nothing is left to do
            skills = [dict(x) for x in c.execute(f"{BEFORE} SELECT s.competency_id, s.statement, min(k.role)='required' AS required, s.currency FROM f JOIN competency_claim k ON k.claim_id=f.id JOIN competency_status s USING(competency_id) GROUP BY s.competency_id ORDER BY s.statement", (key,))]
            out.append({"claim_id": key, "text": here[key]["text"] if key in here else claims.last_text(cfg, key), "state": r["state"], "successor_id": r["successor_id"], "affected_since": r["decided_at"], "reason": r["rationale"],
                        "places": places, "questions": questions, "skills": [s | {"required": bool(s["required"])} for s in skills]})
        return {"contract": "EffectReport/1", "ok": True, "commit": commit, "claims": out}
    finally:
        c.close()


def _lines(cfg: Config, commit: str, text: str, *where: str) -> list[tuple[str, int, str]]:
    found = git(cfg.vault, "grep", "-n", "-z", "-I", "-F", "-e", text, commit, "--", *where, check=False)
    return [(path.partition(":")[2], int(n), line) for path, n, line in (x.split("\0", 2) for x in found.split("\n") if x.count("\0") >= 2)]


def _places(cfg: Config, commit: str, key: str, page: str | None, active: bool) -> list[dict]:
    """`claim`: the line of the claim itself. `link`: a line that names it. `page`: a study file that links the page of the claim, but not the claim."""
    from ..wiki.check import WIKILINK
    out = []
    for path, n, line in _lines(cfg, commit, key, *SHOWN):
        own = path.startswith("wiki/") and re.search(rf"\s\^{key}\s*$", line)
        if own and not active or f"supersedes:: {key}" in line and not own and line.count(key) == 1:
            continue  # an old claim stays in its page with its versions, and the new one names it
        out.append({"path": path, "line": n, "how": "claim" if own else "link"})
    if page and active:
        name, named = page.rpartition("/")[2].removesuffix(".md"), {x["path"] for x in out}
        out += [{"path": path, "line": n, "how": "page"} for path, n, line in _lines(cfg, commit, name, "learning")
                if path not in named and any(m[1].strip().rpartition("/")[2].removesuffix(".md") == name and not (m[2] or "").startswith("#^") for m in WIKILINK.finditer(line))]
    return sorted(out, key=lambda x: (("claim", "link", "page").index(x["how"]), x["path"], x["line"]))


def _questions(c, key: str, since: str | None) -> list[dict]:
    """The questions from before the verdict. One that names no claim is there too if its skill requires this one: nobody knows what it asks."""
    rows = c.execute(f"""{BEFORE} SELECT i.item_id, i.competency_id, i.validity, i.applies, EXISTS (SELECT 1 FROM item_claim k JOIN f ON f.id=k.claim_id WHERE k.item_id=i.item_id) AS named FROM item i
                         WHERE i.validity IN ('usable','obsolete') AND (?2 IS NULL OR i.created_at<?2) AND (named OR NOT EXISTS (SELECT 1 FROM item_claim k WHERE k.item_id=i.item_id)
                           AND i.competency_id IN (SELECT k.competency_id FROM competency_claim k JOIN f ON f.id=k.claim_id WHERE k.role='required')) ORDER BY i.item_id""", (key, since)).fetchall()
    return [{"item_id": r["item_id"], "competency_id": r["competency_id"], "names_the_claim": bool(r["named"]), "applies": r["applies"],
             "state": "obsolete" if r["validity"] == "obsolete" else "old_versions" if any(op in ("<", "<=", "==") for op, _ in _bounds(r["applies"])) else "in_use"} for r in rows]
