"""Read the learning records. The dimensions stay separate; there is no total score."""
import json

from ..core import db
from ..core.config import Config
from . import records


def status(cfg: Config, only: str | None = None, *, attempt: str | None = None) -> dict:
    c = db.open_state(cfg.state)
    try:
        if only:
            records.find(c, "competency", only)
        rows = c.execute("SELECT * FROM competency_status WHERE ?1 IS NULL OR competency_id=?1 ORDER BY statement COLLATE NOCASE", (only,)).fetchall()
        out = {"contract": "LearnerStatus/1", "competencies": [_one(c, r) for r in rows]}
        if attempt:
            a = c.execute("SELECT * FROM attempt_effective WHERE attempt_id=?", (attempt,)).fetchone()
            out["attempt"] = {"attempt_id": attempt, "outcome": a["final_outcome"], "grader": a["grader"], "assistance": a["assistance"], "assistance_basis": a["assistance_basis"]}
        return out
    finally:
        c.close()


def _one(c, r) -> dict:
    now = records.measure(c, r["competency_id"])
    return {"contract": "CompetencyStatus/1", **{k: r[k] for k in ("competency_id", "statement", "target_level", "highest_level", "independent_evidence_n", "last_independent_success_at",
                                                                 "review_due_at", "oldest_check_at", "currency")},
            "demonstrated_level": now.level, "delayed_check_pending": r["last_independent_success_at"] is not None and not now.delayed, "because": now.because, "missing": now.missing}


def show(cfg: Config, key: str) -> dict:
    """One skill with its questions, answers, teaching and level history."""
    c = db.open_state(cfg.state)
    try:
        row = records.find(c, "competency", key)
        r = c.execute("SELECT * FROM competency_status WHERE competency_id=?", (key,)).fetchone()
        return {"contract": "CompetencyHistory/1", "competency_id": key, "statement": row["statement"], "active": bool(row["active"]), "status": _one(c, r) if r else None,
                "claims": [dict(x) for x in c.execute("SELECT claim_id, role FROM competency_claim WHERE competency_id=? ORDER BY claim_id", (key,))],
                "prerequisites": [x[0] for x in c.execute("SELECT prereq_id FROM competency_prereq WHERE competency_id=? ORDER BY 1", (key,))],
                "items": [dict(x) for x in c.execute("SELECT item_id, form, prompt, validator, validity, applies FROM item WHERE competency_id=? ORDER BY created_at, item_id", (key,))],
                "attempts": [{**dict(x), "grades": [dict(g) for g in c.execute("SELECT at, outcome, error_kind, basis, reason FROM grade_revision WHERE attempt_id=? ORDER BY at", (x["attempt_id"],))]}
                             for x in c.execute("""SELECT attempt_id, item_id, session_id, at, response, outcome, final_outcome, final_error_kind AS error_kind, assistance, assistance_basis, learner_confidence, grader, purpose, subject_version
                                                   FROM attempt_effective JOIN item USING(item_id) WHERE competency_id=? ORDER BY at, attempt_id""", (key,))],
                "taught": [dict(x) for x in c.execute("SELECT at, session_id, method, rationale AS reason FROM intervention WHERE competency_id=? ORDER BY at", (key,))],
                "levels": [{**dict(x), "because": json.loads(x["because"])} for x in c.execute("SELECT at, level, policy_version, because_json AS because FROM mastery_event WHERE competency_id=? ORDER BY at", (key,))]}
    finally:
        c.close()


def diagnose(cfg: Config, c, add, repair: bool) -> list[str]:
    """Each stored level must follow from the answers."""
    done = []
    for key, in c.execute("SELECT competency_id FROM competency ORDER BY 1").fetchall():
        found = records.measure(c, key).level
        if found is None or found == records.stored_level(c, key):
            continue
        if repair:
            with db.transaction(c):
                if records.update_level(c, key):
                    done.append(f"computed the level of {key} again")
        else:
            add("warn", "LEVEL_DIFFERS", "The stored level does not follow from the answers. Run: brain doctor --repair", key)
    return done
