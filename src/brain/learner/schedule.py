"""When to ask again (docs/13 section 6). A schedule is computed from the recorded answers, like a level, and nobody can set one.

Two methods, never both for one thing: FSRS for a recall question, and fixed steps for a skill, because FSRS predicts the memory of one
question and not a skill. The steps are guesses."""
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from ..core import db
from ..core.config import Config
from ..core.ids import new_id, precise
from . import misconceptions
from .policy import DAY, TEACHING, hours

STEPS = (7, 30, 90)  # days
EARLY = 24  # hours: a check on the evening before counts
QUICK, SURE = 10, 90  # seconds, and percent of confidence


@dataclass
class Ladder:
    due: str
    step: int
    since: str
    failed: str | None  # the time of a failed check that no correct answer followed
    failures: list[tuple[str, str | None]]  # (failed, the attempt that was correct again)


def ladder(answers: list[dict], taught: list[tuple[str, str | None]], probes: list[tuple[str, str | None, str]], waived: list[str]) -> Ladder | None:
    """A first answer without help starts the steps. Teaching starts them again. A failed check asks for a new answer now."""
    logged, events = {session for _, session in taught}, [(t, 2, None) for t, _ in taught] + [(t, 1, None) for t in waived]
    for a in answers:
        events.append((a["at"], 0, a))
        if a["mode"] in TEACHING and a["session_id"] not in logged:
            events.append((a["at"], 2, None))  # teaching that nobody recorded
    step = since = failed = None
    failures = []
    for at, kind, a in sorted(events, key=lambda e: e[:2]):
        if kind:
            if step is not None and (kind == 2 or failed):
                step, since, failed = 0, at, failed if kind == 2 else None
            continue
        if a["assistance"] != "independent" or a["assistance_basis"] != "observed" or a["form"] in ("mcq", "recall"):  # a recall question has its own schedule
            continue
        gap = hours(since, at) if since else 0
        on_time = step is not None and gap >= STEPS[step] * 24 - EARLY
        if a["final_outcome"] == "correct":
            if failed:
                failures[-1] = (failed, a["attempt_id"])
                step, since, failed = 0, at, None
            elif step is None:
                step, since = 0, at
            elif on_time:
                step, since = min(step + 1, len(STEPS) - 1), at
        elif a["final_error_kind"] != "slip" and step is not None and not failed and (on_time or a["purpose"] == "delayed" and gap >= DAY):
            if a["purpose"] == "reassessment" and any(start <= at <= (end or at) for start, end, _ in probes):
                continue  # the rule changed; nothing was forgotten
            step, since, failed = 0, at, at
            failures.append((at, None))
    if step is None:
        return None
    return Ladder(failed or _text(_time(since) + timedelta(days=STEPS[step])), step, since, failed, failures)


def recall(answers: list[dict]) -> dict | None:
    """The FSRS state of one question after all its answers, with the default settings of the package."""
    from fsrs import Card, Rating, Scheduler
    from fsrs.state import State
    # no steps of minutes: a session is once a day. No random days: the same answers must give the same date.
    method, card = Scheduler(learning_steps=(), relearning_steps=(), maximum_interval=365, enable_fuzzing=False), None
    for a in answers:
        if a["assistance"] == "ai_produced":
            continue
        if a["final_outcome"] != "correct" or a["final_error_kind"] == "guess":
            rating = Rating.Again
        elif a["assistance"] != "independent" or a["assistance_basis"] != "observed":
            rating = Rating.Hard
        else:
            easy = a["seconds"] is not None and a["seconds"] <= QUICK and (a["learner_confidence"] or 0) >= SURE
            rating = Rating.Easy if easy else Rating.Good
        at = _time(a["at"])
        card, _ = method.review_card(card or Card(card_id=0, state=State.Learning, due=at), rating, at)
    return {"due": _text(card.due), "stability": round(card.stability, 4), "difficulty": round(card.difficulty, 4), "last": _text(card.last_review)} if card else None


def sync(c, competency: str) -> None:
    """Make the stored schedules of one skill equal to what its answers say."""
    from . import records
    answers, taught, probes = records.evidence(c, competency)
    wanted = {}
    waived = [r[0] for r in c.execute("SELECT decided_at FROM reassessment WHERE competency_id=? AND reason='forgotten' AND status='waived' AND decided_by='user'", (competency,))]
    if x := ladder(answers, taught, probes, waived):
        wanted["ladder", competency] = (x.due, {"step": x.step, "days": STEPS[x.step], "since": x.since, "failed": x.failed})
    for r in c.execute("""SELECT item_id, applies FROM item i WHERE competency_id=? AND form='recall' AND validity='usable'
                          AND NOT EXISTS (SELECT 1 FROM item_claim JOIN claim USING(claim_id) WHERE item_id=i.item_id AND state IN ('superseded','retired'))""", (competency,)).fetchall():
        if re.search(r"<|==", r["applies"] or ""):
            continue  # it is only for versions that ended
        if card := recall([a for a in answers if a["item_id"] == r["item_id"]]):
            wanted["fsrs6", r["item_id"]] = (card.pop("due"), card)
    for r in c.execute("SELECT * FROM review_schedule WHERE competency_id=?1 OR item_id IN (SELECT item_id FROM item WHERE competency_id=?1)", (competency,)).fetchall():
        new = wanted.pop((r["scheduler"], r["item_id"] or r["competency_id"]), None)
        if not new:
            c.execute("DELETE FROM review_schedule WHERE schedule_id=?", (r["schedule_id"],))
        elif new != (r["due_at"], json.loads(r["state_json"])):
            c.execute("UPDATE review_schedule SET due_at=?, state_json=? WHERE schedule_id=?", (new[0], json.dumps(new[1]), r["schedule_id"]))
    for (method, key), (due, state) in wanted.items():
        c.execute("INSERT INTO review_schedule(schedule_id,item_id,competency_id,scheduler,state_json,due_at) VALUES(?,?,?,?,?,?)",
                  (new_id("schedule"), key if method == "fsrs6" else None, key if method == "ladder" else None, method, json.dumps(state), due))


def due(cfg: Config, days: int = 0, notes: dict | None = None) -> dict:
    """What to ask until the end of this day, the most urgent first, each with its reason. `notes` says what a check means for the projects of the user."""
    from . import records, trial
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            for key, in c.execute("SELECT competency_id FROM competency WHERE active=1").fetchall():
                sync(c, key)
        now = precise()
        today = _time(now).astimezone().replace(hour=23, minute=59, second=59, microsecond=999999)
        until = _text(today + timedelta(days=days))
        out, busy = [], set()
        tests, quiet = trial.steps(c), set()
        ideas = {}
        for m in misconceptions.active(c):
            ideas.setdefault(m["competency_id"], m)  # one for each skill, the most urgent
        late = lambda at: max(0, (today.date() - _time(at).astimezone().date()).days)
        for key, x in tests.items():  # the test comes first. While a skill waits for it, only a source change can come before it: other answers would be practice
            if x["step"] == "test":
                busy.add(key)
                out.append({"kind": "trial_test", "competency_id": key, "statement": records.find(c, "competency", key)["statement"], "item_id": None, "reassessment_id": None, "misconception": None,
                            "due_at": x["test_from"], "days_late": late(x["test_from"]), "why": f"the test of a trial: {x['questions'] - x['asked']} new questions in an exam, without a lesson before it"})
            if x["step"] in ("wait", "test"):
                quiet.add(key)
        for r in c.execute("""SELECT r.*, k.statement FROM reassessment r JOIN competency k USING(competency_id)
                              WHERE r.status='open' AND k.active=1 ORDER BY CASE r.urgency WHEN 'now' THEN 0 WHEN 'before_migration' THEN 1 ELSE 2 END, r.created_at""").fetchall():
            changed = r["reason"] == "external_change"
            if r["competency_id"] in busy or r["competency_id"] in quiet and not changed:
                continue
            busy.add(r["competency_id"])
            why = f"a source changed: {r['release_key']}" if changed else f"the check on {r['created_at'][:10]} was not correct"
            if note := (notes or {}).get(r["reassessment_id"]):
                why += f"; {note}"
            out.append({"kind": "source_changed" if changed else "forgotten", "competency_id": r["competency_id"], "statement": r["statement"], "item_id": None, "reassessment_id": r["reassessment_id"], "misconception": None if changed else _idea(ideas.get(r["competency_id"])),
                        "due_at": r["created_at"], "days_late": late(r["created_at"]), "why": why})
        for key, m in ideas.items():  # one question can be about the idea and also be the skill check
            if key not in busy | quiet and m["due_at"] <= until:
                busy.add(key)
                out.append({"kind": "misconception", "competency_id": key, "statement": m["statement"], "item_id": None, "reassessment_id": None, "misconception": _idea(m),
                            "due_at": m["due_at"], "days_late": late(m["due_at"]), "why": f"a wrong idea is {m['status']}: {m['because']}"})
        rows = c.execute("""SELECT s.*, k.competency_id AS skill, k.statement FROM review_schedule s LEFT JOIN item i ON i.item_id=s.item_id JOIN competency k ON k.competency_id=COALESCE(s.competency_id, i.competency_id)
                            WHERE k.active=1 ORDER BY s.scheduler<>'ladder', s.due_at, s.schedule_id""").fetchall()
        for r in rows:
            state = json.loads(r["state_json"])
            if r["due_at"] > until or r["skill"] in quiet or r["scheduler"] == "ladder" and r["skill"] in busy:
                continue
            why = f"check {state['days']} days after {state['since'][:10]}" if r["scheduler"] == "ladder" else f"last answer {state['last'][:10]}"
            out.append({"kind": "skill_check" if r["scheduler"] == "ladder" else "recall", "competency_id": r["skill"], "statement": r["statement"], "item_id": r["item_id"], "reassessment_id": None, "misconception": None,
                        "due_at": r["due_at"], "days_late": late(r["due_at"]), "why": why})
        after = [x["test_from"] for x in tests.values() if x["step"] == "wait"] + [r["due_at"] for r in rows if r["due_at"] > until and r["skill"] not in quiet and not (r["scheduler"] == "ladder" and r["skill"] in busy)] + [m["due_at"] for key, m in ideas.items() if m["due_at"] > until and key not in busy | quiet]
        return {"contract": "DueList/1", "until": until, "due": out, "next_due_at": min(after, default=None), "recall_method": "FSRS-6 with default settings"}
    finally:
        c.close()


def _idea(m: dict | None) -> dict | None:
    return m and {k: m[k] for k in ("misconception_id", "idea", "status", "needs")}


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _text(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
