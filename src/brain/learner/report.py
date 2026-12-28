"""Read the learning records. The dimensions stay separate; there is no total score."""
import json

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from . import misconceptions, records, trial


def status(cfg: Config, only: str | None = None, *, attempt: str | None = None) -> dict:
    c = db.open_state(cfg.state)
    try:
        if only:
            records.find(c, "competency", only)
        rows = c.execute("SELECT * FROM competency_status WHERE ?1 IS NULL OR competency_id=?1 ORDER BY statement COLLATE NOCASE", (only,)).fetchall()
        out = {"contract": "LearnerStatus/1", "competencies": [_one(c, r) for r in rows]}
        if attempt:
            a = c.execute("SELECT * FROM attempt_effective WHERE attempt_id=?", (attempt,)).fetchone()
            out["attempt"] = {"attempt_id": attempt, "outcome": a["final_outcome"], "grader": a["grader"], "assistance": a["assistance"], "assistance_basis": a["assistance_basis"],
                              **(records.next_step(c, a["session_id"], only) if a["session_id"] else {"lesson_first": None, "change_skill": None})}
        return out
    finally:
        c.close()


def one(c, key: str) -> dict:
    return _one(c, c.execute("SELECT * FROM competency_status WHERE competency_id=?", (key,)).fetchone())


def _one(c, r) -> dict:
    now = records.measure(c, r["competency_id"])
    last = c.execute("SELECT status, target_version, COALESCE(decided_at, created_at) AS at FROM reassessment WHERE competency_id=? AND reason='external_change' ORDER BY status<>'open', at DESC LIMIT 1", (r["competency_id"],)).fetchone()
    return {"contract": "CompetencyStatus/1", **{k: r[k] for k in ("competency_id", "statement", "target_level", "highest_level", "independent_evidence_n", "last_independent_success_at",
                                                                 "review_due_at", "oldest_check_at", "currency")},
            "demonstrated_level": now.level, "delayed_check_pending": r["last_independent_success_at"] is not None and not now.delayed, "because": now.because, "missing": now.missing, "trial": trial.steps(c).get(r["competency_id"]), "last_recheck": dict(last) if last else None}


def resume(cfg: Config, key: str | None = None) -> dict:
    """What another agent needs to continue a session: recorded facts, not the old conversation."""
    c = db.open_state(cfg.state)
    try:
        if not key:
            row = c.execute("SELECT session_id FROM session WHERE ended_at IS NULL ORDER BY started_at DESC LIMIT 1").fetchone()
            if not row:
                raise BrainError("SESSION_UNKNOWN", "No open session", "Start one with: brain learner session start --mode MODE")
            key = row[0]
        s = records.open_session(c, key)
        state = json.loads(s["resume_json"])
        asked = {i: at for i, at in state["asked"].items() if records.find(c, "item", i)["validity"] == "usable"}
        waiting = max(asked, key=asked.get, default=None)
        attempts = c.execute("""SELECT a.item_id, i.competency_id, i.prompt, a.final_outcome AS outcome, a.assistance, a.final_error_kind AS error_kind, a.at
                                FROM attempt_effective a JOIN item i USING(item_id) WHERE a.session_id=? ORDER BY a.at, a.attempt_id""", (key,)).fetchall()
        taught = c.execute("SELECT competency_id, method, rationale AS reason, at FROM intervention WHERE session_id=? ORDER BY at", (key,)).fetchall()
        touched = {r["competency_id"] for r in [*attempts, *taught]} | set(state.get("skills", [])) | {c.execute("SELECT competency_id FROM item WHERE item_id=?", (i,)).fetchone()[0] for i in asked}
        skills = [_one(c, r) for r in c.execute("SELECT * FROM competency_status ORDER BY statement COLLATE NOCASE") if r["competency_id"] in touched]
        below = [x for x in skills if (x["demonstrated_level"] or 0) < x["target_level"]]
        low = min(below, key=lambda x: x["demonstrated_level"] or 0, default=None)
        changed = next((x for x in skills if x["currency"] == "needs_recheck"), None)
        steps = {x["competency_id"]: records.next_step(c, key, x["competency_id"]) for x in skills}
        lessons, changes = ([{"competency_id": k, "why": x[name]} for k, x in steps.items() if x[name]] for name in ("lesson_first", "change_skill"))
        if low and not waiting and steps[low["competency_id"]]["change_skill"]:  # another skill of this session, if there is one
            low = min((x for x in below if not steps[x["competency_id"]]["change_skill"]), key=lambda x: x["demonstrated_level"] or 0, default=low)
        about = c.execute("SELECT competency_id FROM item WHERE item_id=?", (waiting,)).fetchone()[0] if waiting else low and low["competency_id"]
        lesson = next((x for x in lessons if x["competency_id"] == about), None)
        leave = lesson and steps[about]["change_skill"]
        focus = f"{about}: {leave}. Take another skill, or end the session" if leave else f"Give a lesson about {about} first: {lesson['why']}. Then {'give out the waiting question again: ' + waiting if waiting else 'ask a new question'}" if lesson else f"Give out the waiting question again: {waiting}" if waiting else f"Recheck after a source change: {changed['competency_id']}. See: brain learner recheck list" if changed else f"{low['competency_id']} {low['statement']}: {'; '.join(low['missing'])}" if low else "Choose the first skill" if not skills else "A question that needs several of these skills"
        ideas = [{k: m[k] for k in ("misconception_id", "idea", "status", "needs", "competency_id")} for m in misconceptions.active(c) if m["competency_id"] in touched]
        return {"contract": "SessionState/1", "session_id": key, "mode": s["mode"], "goal": s["goal"], "started_at": s["started_at"], **({"code": state["code"]} if "code" in state else {}), "competencies": skills, "asked_item_ids": sorted({r["item_id"] for r in attempts} | set(asked)),
                "waiting_item_id": waiting, "last_attempts": [dict(r) for r in attempts[-10:]], "taught": [dict(r) for r in taught], "misconceptions": ideas, "lesson_first": lessons, "change_skill": changes, "next_focus": focus,
                "evidence_note": "Levels are derived from recorded attempts. A model must not change them."}
    finally:
        c.close()


def show(cfg: Config, key: str) -> dict:
    """One skill with its questions, answers, teaching and level history."""
    c = db.open_state(cfg.state)
    try:
        row = records.find(c, "competency", key)
        r = c.execute("SELECT * FROM competency_status WHERE competency_id=?", (key,)).fetchone()
        return {"contract": "CompetencyHistory/1", "competency_id": key, "statement": row["statement"], "active": bool(row["active"]), "status": _one(c, r) if r else None,
                "claims": [dict(x) for x in c.execute("SELECT claim_id, role FROM competency_claim WHERE competency_id=? ORDER BY claim_id", (key,))],
                "prerequisites": [x[0] for x in c.execute("SELECT prereq_id FROM competency_prereq WHERE competency_id=? ORDER BY 1", (key,))],
                "items": [{**{k: x[k] for k in ("item_id", "form", "prompt", "validator", "validity", "applies")}, **({"code": code} if (code := json.loads(x["rubric"]).get("code")) else {})}
                          for x in c.execute("SELECT * FROM item WHERE competency_id=? ORDER BY created_at, item_id", (key,))],
                "attempts": [{**dict(x), "grades": [dict(g) for g in c.execute("SELECT at, outcome, error_kind, basis, reason FROM grade_revision WHERE attempt_id=? ORDER BY at", (x["attempt_id"],))]}
                             for x in c.execute("""SELECT attempt_id, item_id, session_id, at, response, outcome, final_outcome, final_error_kind AS error_kind, assistance, assistance_basis, learner_confidence, grader, purpose, subject_version
                                                   FROM attempt_effective JOIN item USING(item_id) WHERE competency_id=? ORDER BY at, attempt_id""", (key,))],
                "rechecks": [dict(x) for x in c.execute("SELECT reassessment_id, reason, release_key AS release, target_version, status, created_at AS opened_at, satisfied_by, decided_by, decided_at, waive_reason FROM reassessment WHERE competency_id=? ORDER BY created_at", (key,))],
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
    for key, status in c.execute("SELECT misconception_id, status FROM misconception ORDER BY 1").fetchall():
        if misconceptions.state(c, key).status != status:
            if not repair:
                add("warn", "MISCONCEPTION_DIFFERS", "The stored status does not follow from the answers. Run: brain doctor --repair", key)
            else:
                with db.transaction(c):
                    done += [f"computed the status of {k} again" for k in misconceptions.sync(c)]
    return done
