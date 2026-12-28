"""What to do with the minutes that the user has (docs/13 section 7). Rules choose, and each choice has its reason. Nothing is stored.

The minutes for each kind of work are guesses."""
from collections import Counter

from ..core import db
from ..core.config import Config
from ..core.ids import precise
from . import records, schedule, trial
from .policy import DAY, hours

WORK = {"trial_test": (10, "exam"), "source_changed": (15, "relearn"), "forgotten": (5, "drill"), "misconception": (5, "drill"), "skill_check": (5, "drill"), "recall": (1, "drill"), "practice": (10, "practice"), "learn": (20, "socratic")}  # minutes, session mode
CORRECTION = (10, "socratic")  # a wrong idea that is sure and was not taught since
QUESTION = 5  # a recheck without the teaching: a correct answer closes it
LONG = 45  # from here, a goal step comes before the recall questions above their share
TOPIC = 60  # the most for one topic
SHARE = 4  # recall gets a quarter of the time before other work
KNOWN = 3  # the level that a skill needs before the skills that build on it


def plan(cfg: Config, minutes: int, notes: dict | None = None) -> dict:
    waiting = schedule.due(cfg, notes=notes)["due"]
    skills, after, urgency = _skills(cfg)
    recall = [w for w in waiting if w["kind"] == "recall"]
    checks = [w for w in waiting if w["kind"] != "recall"]
    busy = {w["competency_id"] for w in checks}
    below = {k for k, s in skills.items() if (s["level"] or 0) < s["target_level"]}
    used_by = {p: skills[k]["statement"] for k, p in after if k in below or k in busy}  # a skill, and one that builds on it
    checks.sort(key=lambda w: (urgency.get(w["reassessment_id"]) != "before_migration", w["competency_id"] not in used_by, w["due_at"]))
    chosen, left = [], minutes

    def size(w):
        return CORRECTION if w["kind"] == "misconception" and w["misconception"]["needs"] == "correction" else WORK[w["kind"]]

    def take(kind, x, cost, *why):
        nonlocal left
        left -= cost
        before = used_by.get(x["competency_id"]) if kind != "recall" else None
        chosen.append({"kind": kind, "mode": size({"misconception": None, **x, "kind": kind})[1], "minutes": cost, "competency_id": x["competency_id"], "statement": x["statement"], "item_id": x.get("item_id"),
                       "reassessment_id": x.get("reassessment_id"), "misconception": x.get("misconception"), "why": "; ".join(filter(None, [*why, before and f"needed for: {before}"]))})

    def review(which):
        for w in which:
            full = size(w)[0]
            cost = full if left >= full else QUESTION if w["kind"] == "source_changed" else full
            if cost <= left:
                take(w["kind"], w, cost, w["why"], _late(w), cost < full and f"only the question, because teaching needs {full} minutes")

    def remember(n):
        for _ in range(min(n, left, len(recall))):
            w = recall.pop(0)
            take("recall", w, 1, w["why"], _late(w))

    def step(kind):
        if steps[kind] and left >= WORK[kind][0]:
            s = steps[kind][0]
            take(kind, s, WORK[kind][0], "not assessed yet" if s["level"] is None else f"level {s['level']}, goal {s['target_level']}; needs {s['missing'][0]}")

    known = lambda p: (skills[p]["level"] or 0) >= min(KNOWN, skills[p]["target_level"])
    ready = [skills[k] for k in skills if k in below - busy and not skills[k]["quiet"] and all(known(p) for other, p in after if other == k)]
    rested = lambda s: hours(s["last"], precise()) >= DAY
    first = lambda s: s["competency_id"] not in used_by
    steps = {"practice": sorted((s for s in ready if (s["level"] or 0) > 1 and rested(s)), key=lambda s: (first(s), s["last"])),
             "learn": sorted((s for s in ready if (s["level"] or 0) <= 1), key=lambda s: (first(s), s["level"] is None))}  # a started skill before a new one

    urgent = lambda w: urgency.get(w["reassessment_id"]) == "now"
    review([w for w in checks if urgent(w)])
    remember(minutes // SHARE)
    review([w for w in checks if not urgent(w)])
    for action in (lambda: step("learn"), lambda: step("practice"), lambda: remember(minutes)) if minutes >= LONG else (lambda: remember(minutes), lambda: step("practice"), lambda: step("learn")):
        action()
    for x in chosen:
        if x["kind"] == "learn":  # a topic can use the free time
            more = min(left, TOPIC - x["minutes"])
            x["minutes"] += more
            left -= more

    place = {"recall": 1, "practice": 2, "learn": 3}
    chosen.sort(key=lambda x: place.get(x["kind"], 0))  # the urgent checks stay first
    done = {(x["kind"], x["item_id"] or x["competency_id"]) for x in chosen}
    out = [{"kind": k, "count": n, "why": "no time left"} for k, n in Counter(w["kind"] for w in waiting if (w["kind"], w["item_id"] or w["competency_id"]) not in done).items()]
    if not chosen and not waiting:
        out += [{"kind": k, "count": len(s), "why": f"needs {WORK[k][0]} minutes"} for k, s in steps.items() if s]
        if n := sum((s["level"] or 0) > 1 and not rested(s) for s in ready):
            out.append({"kind": "practice", "count": n, "why": "the last answer is less than a day old"})
    return {"contract": "SessionPlan/1", "minutes": minutes, "planned_minutes": minutes - left, "choices": chosen, "left_out": out,
            "ask": None if steps["learn"] or left < WORK["learn"][0] and (chosen or waiting) else "What do you want to be able to do?",
            "note": "The minutes are estimates. Your projects count only for checks after a source change."}


def _skills(cfg: Config) -> tuple[dict, list, dict]:
    """Each active skill with its level, the pairs (skill, skill to learn first), and the urgency of each open check."""
    c = db.open_state(cfg.state)
    try:
        skills = {r["competency_id"]: dict(r) for r in c.execute("SELECT competency_id, statement, target_level FROM competency WHERE active=1 ORDER BY created_at, competency_id").fetchall()}
        tests = trial.steps(c)
        for key, s in skills.items():
            now, (answers, taught, _) = records.measure(c, key), records.evidence(c, key)
            s.update(quiet=tests.get(key, {}).get("step") in ("wait", "test"),  # practice before the test of a trial would change its result
                     level=now.level, missing=now.missing, last=max([a["at"] for a in answers] + [at for at, _ in taught], default=None))
        after = [(k, p) for k, p in c.execute("SELECT competency_id, prereq_id FROM competency_prereq ORDER BY 1, 2") if k in skills and p in skills]
        return skills, after, dict(c.execute("SELECT reassessment_id, urgency FROM reassessment WHERE status='open'").fetchall())
    finally:
        c.close()


def _late(w: dict) -> str | None:
    return f"{w['days_late']} day{'' if w['days_late'] == 1 else 's'} late" if w["days_late"] else None
