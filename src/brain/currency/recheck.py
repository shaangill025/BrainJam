"""From an affected claim to the skills that need a new check. Only a verdict of the user opens one. Only an answer closes one, or a waiver of the user.

A level never changes here: the world changed, not the person."""
import re
import sys

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import new_id, precise
from ..learner import records, report, schedule
from . import applicability

ENOUGH = 2  # a skill below this level is still being learned, so new material is sufficient
# the claim, and the claims that it replaced: a skill or a question can still name an old one
BEFORE = "WITH RECURSIVE f(id) AS (SELECT ? UNION SELECT claim_id FROM claim JOIN f ON successor_id=f.id)"
AFTER = "WITH RECURSIVE f(id) AS (SELECT ? UNION SELECT successor_id FROM claim JOIN f ON claim_id=f.id WHERE successor_id IS NOT NULL)"


def opened_by(c, claim: str, change_id: str, at: str) -> dict:
    """The effect of one `affected` verdict, inside its transaction."""
    release, version = release_of(c, change_id)
    out = {"opened": [], "too_low": [], "questions": [], "may_be_affected": []}
    for r in c.execute(f"{BEFORE} SELECT DISTINCT s.competency_id, s.highest_level FROM f JOIN competency_claim k ON k.claim_id=f.id AND k.role='required' JOIN competency_status s USING(competency_id) ORDER BY 1", (claim,)).fetchall():
        key = r["competency_id"]
        if (r["highest_level"] or 0) < ENOUGH:
            out["too_low"].append(key)
            continue
        if not c.execute("SELECT 1 FROM reassessment WHERE competency_id=? AND reason='external_change' AND release_key=? AND status='open'", (key, release)).fetchone():
            # without a version the new text is the only one that applies; with one, the projects say if it matters now: see applicability.set_urgency
            c.execute("INSERT INTO reassessment(reassessment_id,competency_id,reason,change_id,release_key,target_version,urgency,created_at) VALUES(?,?,'external_change',?,?,?,?,?)",
                      (new_id("reassessment"), key, change_id, release, version, "when_relevant" if version else "now", at))
        out["opened"].append(key)
        out["may_be_affected"] += [x[0] for x in c.execute("SELECT p.competency_id FROM competency_prereq p JOIN competency k USING(competency_id) WHERE prereq_id=? AND k.active=1", (key,))]
    for r in c.execute(f"{BEFORE} SELECT DISTINCT i.item_id, i.applies FROM f JOIN item_claim k ON k.claim_id=f.id JOIN item i USING(item_id) WHERE i.validity='usable' AND i.created_at<? ORDER BY 1", (claim, at)).fetchall():
        if not version:  # its answer can be wrong now, and no old version is left for it
            c.execute("UPDATE item SET validity='obsolete' WHERE item_id=?", (r["item_id"],))
        elif (new := _until(r["applies"], version)) != r["applies"]:
            c.execute("UPDATE item SET applies=? WHERE item_id=?", (new, r["item_id"]))
        else:
            continue
        out["questions"].append(r["item_id"])
    for key, in c.execute(f"SELECT DISTINCT competency_id FROM item WHERE item_id IN ({','.join('?' * len(out['questions']))})", out["questions"]).fetchall():
        schedule.sync(c, key)
    out["may_be_affected"] = sorted(set(out["may_be_affected"]) - set(out["opened"]))
    return out


def release_of(c, change_id: str) -> tuple[str, str | None]:
    """(what groups the changes of one release, the first version with the new rule). The user, the source or the heading of a changelog names the version."""
    r = applicability.event(c, change_id)
    version = r["effective_version"] or (r["new"] if r["new"] != r["old"] else None)
    if not version and applicability.is_log(r):
        found = re.match(r"\W*v?(\d+(?:\.\d+)+)", applicability.plain(r["section"]), re.I) or re.match(r"(\d+(?:\.\d+)+)", applicability.heading_version(r["section"], applicability.package_of(c, r)) or "")
        version = found[1] if found else None
    return (f"{r['subject']}@{version}" if version and r["subject"] else r["to_rev"]), version


def newest(c, changes: list[str]) -> str:
    """The change that gives the release, if one verdict is for more than one change: the one with the highest version. A page without a version
    does not hide the version that the changelog names. If no change has a version, it is the last one."""
    def rank(change_id: str) -> tuple:
        r, version = applicability.event(c, change_id), release_of(c, change_id)[1]
        if r["tier"] == "removed" and not r["effective_version"] and r["new"] == r["old"]:
            version = None  # an old entry of a changelog that is gone is not a change in that version
        return version is not None, _number(version or "") or ()
    return max(reversed(changes), key=rank)  # `max` takes the first of equal ones


def _number(version: str) -> tuple[int, ...] | None:
    found = re.match(r"\s*v?(\d+(?:\.\d+)*)", version)
    if not found:
        return None
    parts = [int(x) for x in found[1].split(".")]
    while parts and not parts[-1]:
        parts.pop()  # 0.28 and 0.28.0 are one version
    return tuple(parts)


def _bounds(applies: str | None) -> list[tuple[str, tuple]]:
    return [(op, n) for op, v in re.findall(r"(<=|>=|==|<|>)\s*([^\s,]+)", applies or "") if (n := _number(v)) is not None]


def _until(applies: str | None, version: str) -> str:
    """The same range, but it ends before this version. A range that starts there or ended earlier stays."""
    limit = _number(version)
    if limit is None or any(op in (">=", ">", "==") and n >= limit or op == "<" and n <= limit or op in ("<=", "==") and n < limit for op, n in _bounds(applies)):
        return applies
    return f"{applies},<{version}" if applies else f"<{version}"


def _for_version(target: str | None, given: str | None, applies: str | None) -> bool:
    if not target:
        return True
    want, have = _number(target), _number(given or "")
    if want is None or have is None:
        return given == target
    return have >= want and not any(op == "<" and n <= want or op in ("<=", "==") and n < want for op, n in _bounds(applies))


def _claims(c, r) -> list:
    """The claims that this check is about: the user called them affected by this release, and the skill requires them."""
    out = {}
    for x in c.execute("SELECT i.*, e.from_rev, e.to_rev, e.section, d.sensitivity FROM claim_impact i JOIN change_event e USING(change_id) JOIN document d USING(doc_id) WHERE i.basis='human' AND i.verdict='affected' AND i.decided_at BETWEEN ? AND ? ORDER BY i.decided_at", (r["created_at"], r["decided_at"] or "9999")).fetchall():
        if release_of(c, x["change_id"])[0] == r["release_key"] and c.execute(f"{BEFORE} SELECT 1 FROM f JOIN competency_claim k ON k.claim_id=f.id WHERE k.role='required' AND k.competency_id=?", (x["claim_id"], r["competency_id"])).fetchone():
            out[x["claim_id"]] = x
    return list(out.values())


def _answered(c, r, claim: str):
    """The first answer that proves the new rule: a question that was written after the change, for this claim and version."""
    for a in c.execute(f"""{AFTER} SELECT DISTINCT a.attempt_id, a.at, a.subject_version, i.applies FROM f JOIN item_claim k ON k.claim_id=f.id JOIN item i USING(item_id) JOIN attempt_effective a USING(item_id)
                           WHERE i.competency_id=? AND i.created_at>? AND i.validity='usable' AND i.form<>'mcq' AND a.purpose='reassessment' AND a.final_outcome='correct' AND a.assistance='independent' AND a.assistance_basis='observed'
                           ORDER BY a.at, a.attempt_id""", (claim, r["competency_id"], r["created_at"])):
        if _for_version(r["target_version"], a["subject_version"], a["applies"]):
            return a
    return None


def _next(c, r, claim: str) -> str:
    """What comes before the answer that closes this claim. `probe`: nobody asked about the change yet. `teach`: the last answer was wrong and no lesson
    came after it. `check`: a lesson came, or a correct answer did not count, for example because of a hint."""
    last = c.execute(f"""{AFTER} SELECT a.at, a.final_outcome, a.final_error_kind FROM f JOIN item_claim k ON k.claim_id=f.id JOIN item i USING(item_id) JOIN attempt_effective a USING(item_id)
                         WHERE i.competency_id=? AND i.created_at>? AND i.validity<>'invalid' AND a.purpose='reassessment' AND a.final_outcome<>'void' ORDER BY a.at DESC, a.attempt_id DESC LIMIT 1""", (claim, r["competency_id"], r["created_at"])).fetchone()
    if not last:
        return "probe"
    if last["final_outcome"] == "correct" or last["final_error_kind"] == "slip" or c.execute("SELECT 1 FROM intervention WHERE competency_id=? AND at>=?", (r["competency_id"], last["at"])).fetchone():
        return "check"
    return "teach"


def settle(cfg: Config) -> None:
    """Close each check that the answers satisfy, and open it again if the user graded such an answer down. The projects set the urgency. Repeating it changes nothing."""
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            for r in c.execute("SELECT * FROM reassessment WHERE reason='external_change' AND change_id IS NOT NULL AND status<>'waived' ORDER BY created_at").fetchall():
                proof = [_answered(c, r, x["claim_id"]) for x in _claims(c, r)]
                last = max(proof, key=lambda a: a["at"]) if proof and all(proof) else None
                if last and r["satisfied_by"] != last["attempt_id"]:
                    c.execute("UPDATE reassessment SET status='satisfied', satisfied_by=?, decided_by='brain', decided_at=? WHERE reassessment_id=?", (last["attempt_id"], last["at"], r["reassessment_id"]))
                elif not last and r["status"] == "satisfied" and not c.execute("SELECT 1 FROM reassessment WHERE competency_id=? AND reason=? AND release_key=? AND status='open'", (r["competency_id"], r["reason"], r["release_key"])).fetchone():
                    c.execute("UPDATE reassessment SET status='open', satisfied_by=NULL, decided_by=NULL, decided_at=NULL WHERE reassessment_id=?", (r["reassessment_id"],))
                else:
                    continue
                records.update_level(c, r["competency_id"])
            for key, in c.execute("SELECT competency_id FROM competency WHERE active=1").fetchall():
                _forgotten(c, key)
            applicability.set_urgency(c)
    finally:
        c.close()


def _forgotten(c, competency: str) -> None:
    """One record for each failed check. The answers decide if it is open. If a new grade takes the failure away, the record stays, but it is closed."""
    known = {r["created_at"]: r for r in c.execute("SELECT * FROM reassessment WHERE competency_id=? AND reason='forgotten'", (competency,)).fetchall()}
    waived = [r["decided_at"] for r in known.values() if r["status"] == "waived" and r["decided_by"] == "user"]
    found = schedule.ladder(*records.evidence(c, competency), waived)
    failures = dict(found.failures) if found else {}
    for at, r in known.items():
        if at not in failures and r["status"] != "waived":
            c.execute("UPDATE reassessment SET status='waived', satisfied_by=NULL, decided_by='brain', decided_at=?, waive_reason='a new grade: this check was not wrong' WHERE reassessment_id=?", (at, r["reassessment_id"]))
    for at, proof in failures.items():
        r = known.get(at)
        if r and (r["decided_by"] == "user" or r["status"] == ("satisfied" if proof else "open") and r["satisfied_by"] == proof):
            continue
        key = r["reassessment_id"] if r else new_id("reassessment")
        if not r:
            c.execute("INSERT INTO reassessment(reassessment_id,competency_id,reason,urgency,created_at) VALUES(?,?,'forgotten','now',?)", (key, competency, at))
        if proof:
            c.execute("UPDATE reassessment SET status='satisfied', satisfied_by=?, decided_by='brain', decided_at=(SELECT at FROM attempt WHERE attempt_id=?) WHERE reassessment_id=?", (proof, proof, key))
        elif r:
            c.execute("UPDATE reassessment SET status='open', satisfied_by=NULL, decided_by=NULL, decided_at=NULL, waive_reason=NULL WHERE reassessment_id=?", (key,))


def waiting(cfg: Config, only: str | None = None, private: bool = False) -> dict:
    """The open checks, with everything that a tutor needs to teach only the difference."""
    from ..wiki import claims
    claims.ensure(cfg)
    settle(cfg)
    c = db.open_state(cfg.state)
    try:
        if only:
            records.find(c, "competency", only)
        texts = {f["claim_id"]: f["text"] for f in claims.read(cfg, claims.synced(c), quotes=False)}
        out = []
        for r in c.execute("""SELECT r.* FROM reassessment r JOIN competency k USING(competency_id) WHERE r.status='open' AND r.reason='external_change' AND k.active=1 AND (?1 IS NULL OR r.competency_id=?1)
                              ORDER BY CASE r.urgency WHEN 'now' THEN 0 WHEN 'before_migration' THEN 1 ELSE 2 END, r.created_at, r.reassessment_id""", (only,)).fetchall():
            about = []
            for x in _claims(c, r):
                done = _answered(c, r, x["claim_id"]) is not None
                hidden = x["sensitivity"] == "private" and not private
                new = [k[0] for k in c.execute(f"{AFTER} SELECT id FROM f JOIN claim ON claim_id=id WHERE successor_id IS NULL AND id<>?", (x["claim_id"], x["claim_id"]))]
                about.append({"claim_id": x["claim_id"], "text": texts.get(x["claim_id"]) or claims.last_text(cfg, x["claim_id"]), "state": c.execute("SELECT state FROM claim WHERE claim_id=?", (x["claim_id"],)).fetchone()[0],
                              "now": {"claim_id": new[0], "text": texts.get(new[0])} if new else None, "from_rev": x["from_rev"], "to_rev": x["to_rev"], "section": "(hidden)" if hidden else x["section"],
                              "reason": "(hidden)" if hidden else x["rationale"], "answered": done, "next": None if done else _next(c, r, x["claim_id"])})
            out.append({"reassessment_id": r["reassessment_id"], "competency": report.one(c, r["competency_id"]), "release": r["release_key"], "target_version": r["target_version"], "urgency": r["urgency"], "opened_at": r["created_at"], "claims": about,
                        "projects": applicability.answers(c, applicability.change_of(c, r["change_id"])),
                        "may_be_affected": [dict(x) for x in c.execute("SELECT k.competency_id, k.statement FROM competency_prereq p JOIN competency k USING(competency_id) WHERE p.prereq_id=? AND k.active=1 ORDER BY k.statement", (r["competency_id"],))]})
        return {"contract": "RecheckList/1", "rechecks": out}
    finally:
        c.close()


def waive(cfg: Config, key: str, reason: str) -> dict:
    """The user does not want this check. It needs a terminal, like a grade, so a tutor cannot skip a check."""
    if not " ".join(reason.split()):
        raise BrainError("USAGE", "--reason is empty")
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise BrainError("NEEDS_A_PERSON", "Only the user can waive a check, in a terminal", f"Ask the user to run: brain learner recheck waive {key[:60]} --reason TEXT", 4)
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            r = c.execute("SELECT * FROM reassessment WHERE reassessment_id=?", (key,)).fetchone()
            if not r or r["status"] != "open":
                raise BrainError("RECHECK_UNKNOWN", f"No open check {key[:60]}", "List them with: brain learner due", 1 if not r else 4)
            c.execute("UPDATE reassessment SET status='waived', decided_by='user', decided_at=?, waive_reason=? WHERE reassessment_id=?", (precise(), " ".join(reason.split()), key))
            records.update_level(c, r["competency_id"])
    finally:
        c.close()
    return report.status(cfg, r["competency_id"])
