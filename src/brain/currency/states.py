"""Six things that must not look the same in a report (CUR-09): the learner was never asked, forgot, or has a wrong idea; or the rule changed,
the rule is not for the projects of the user, or a question is old. The first three are about the person, the others are not.

A state is derived from the records each time. It is never stored, it never changes a level, and a skill can have several."""
import re

from ..core import db
from ..core.config import Config
from ..learner import misconceptions
from ..project.versions import within
from .recheck import AFTER, _bounds


def add(cfg: Config, result: dict) -> dict:
    """The same report, with the states of each skill."""
    skills = result["competencies"] if "competencies" in result else [result["status"]] if result["status"] else []
    if skills:
        c = db.open_state(cfg.state)
        try:
            ideas = misconceptions.active(c)
            for x in skills:
                key = x["competency_id"]
                x["states"] = [*_person(c, x, [m for m in ideas if m["competency_id"] == key]), *_rule(c, key), *_projects(c, key), *_questions(c, key)]
        finally:
            c.close()
    return result


def _state(name: str, text: str, since: str | None = None, certain: bool = True) -> dict:
    return {"state": name, "text": text, "since": since, "certain": certain}


def _person(c, x: dict, ideas: list[dict]) -> list[dict]:
    if x["currency"] == "never_assessed":
        return [_state("never_assessed", "no answer is recorded, so nothing is known about it")]
    out = [_state("forgotten", f"the later check on {at[:10]} was not correct", at)
           for at, in c.execute("SELECT created_at FROM reassessment WHERE competency_id=? AND reason='forgotten' AND status='open' ORDER BY created_at DESC LIMIT 1", (x["competency_id"],))]
    return out + [_state("misunderstood", f"{m['idea']} ({m['because']})", certain=m["status"] != "suspected") for m in ideas]


def _rule(c, key: str) -> list[dict]:
    return [_state("claim_changed", f"a source changed it ({r['release_key']}). The level does not fall for this reason", r["created_at"])
            for r in c.execute("SELECT release_key, created_at FROM reassessment WHERE competency_id=? AND reason='external_change' AND status='open' ORDER BY created_at", (key,))]


def _projects(c, key: str) -> list[dict]:
    """The newest form of each rule that the skill requires, if no registered project that has the package uses a version in its range."""
    out = {}
    for old, in c.execute("SELECT claim_id FROM competency_claim WHERE competency_id=? AND role='required' ORDER BY claim_id", (key,)).fetchall():
        r = c.execute(f"{AFTER} SELECT subject, applies FROM f JOIN claim ON claim_id=id WHERE successor_id IS NULL AND state<>'retired'", (old,)).fetchone()
        if not r or not r["applies"]:
            continue
        used = [(p["name"], p["version"].split()) for p in c.execute("SELECT name, version FROM project_dependency JOIN project USING(project_id) WHERE subject=? ORDER BY name", (r["subject"],))]
        if used and all(within(r["subject"], r["applies"], v) is False for _, versions in used for v in versions):  # if one version is not clear, say nothing
            out[r["subject"], r["applies"]] = _state("claim_not_applicable", f"the rule is for {r['subject']} {r['applies']}, and {', '.join(f'{name} uses {" and ".join(versions)}' for name, versions in used)}")
    return list(out.values())


def _questions(c, key: str) -> list[dict]:
    """Questions about an old rule, if no newer question about the same rule replaces them."""
    rows = c.execute("SELECT item_id, validity, applies, created_at FROM item WHERE competency_id=? AND validity IN ('usable','obsolete')", (key,)).fetchall()
    old = {r["item_id"] for r in rows if r["validity"] == "obsolete" or any(op in ("<", "<=", "==") for op, _ in _bounds(r["applies"]))}
    alone = 0
    for r in rows:
        if r["item_id"] in old:
            claims = {x[0] for (k,) in c.execute("SELECT claim_id FROM item_claim WHERE item_id=?", (r["item_id"],)).fetchall() for x in c.execute(f"{AFTER} SELECT id FROM f", (k,))}
            newer = [n["item_id"] for n in rows if n["item_id"] not in old and n["created_at"] > r["created_at"]]
            alone += not any(not claims or claims & {x[0] for x in c.execute("SELECT claim_id FROM item_claim WHERE item_id=?", (n,))} for n in newer)
    return [_state("item_obsolete", f"{alone} question{' is' if alone == 1 else 's are'} about an old rule, and no newer question replaces {'it' if alone == 1 else 'them'}")] if alone else []
