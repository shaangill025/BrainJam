"""A fair comparison of two ways to learn, for one person (docs/13 section 9, E2E-45).

The user names pairs of skills that are equally difficult. `brain` gives each skill of a pair one of the two methods at random, before the lesson.
After a fixed number of days, the first answers to new questions in an exam are the test. A grader that does not see the method judges them.
What counts is computed from the records, like a level: nobody can choose which answers are the test, and no score is shown before the end."""
import json
import re
import secrets
import sys
from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import new_id, precise
from . import records

FEWEST, MOST = 6, 20  # pairs: with fewer than six, even the same result in each pair can be chance
QUESTIONS, DAYS = 3, 7
EARLY = timedelta(hours=12)  # a test in the morning counts, although the lesson was in the evening
METHOD = re.compile(r"[a-z][a-z0-9-]{1,30}")


def create(cfg: Config, file: Path) -> dict:
    """Fix everything that could change the result later."""
    x = records._message(file, "Trial/1", {"question": str}, {"methods": list, "pairs": int, "questions": int, "days": int})
    methods = x.get("methods")
    if not isinstance(methods, list) or len(methods) != 2 or not all(isinstance(m, dict) and set(m) == {"id", "how"} and all(isinstance(v, str) and v.strip() for v in m.values()) and METHOD.fullmatch(m["id"]) for m in methods) \
            or methods[0]["id"] == methods[1]["id"]:
        raise BrainError("LEARNER_INPUT", "`methods` needs two different methods, each with `id` and `how`", 'For example: {"id": "difference", "how": "Teach only what changed"}. An ID has small letters, digits and -')
    design = {"methods": [{"id": m["id"], "how": " ".join(m["how"].split())} for m in methods], "pairs": x.get("pairs", FEWEST), "questions": x.get("questions", QUESTIONS), "days": x.get("days", DAYS)}
    for name, low, high in (("pairs", FEWEST, MOST), ("questions", 1, 10), ("days", 1, 90)):
        if not low <= design[name] <= high:
            raise BrainError("LEARNER_INPUT", f"`{name}` is {low} to {high}", "With fewer than six pairs, a result can always be chance" if name == "pairs" else "")
    with records._writing(cfg) as c:
        if row := _open(c):
            raise BrainError("TRIAL_OPEN", f"{row['trial_id']} is open", "One trial at a time. See it with: brain learner trial show", 4)
        key = new_id("trial")
        c.execute("INSERT INTO trial(trial_id,question,design_json,created_at) VALUES(?,?,?,?)", (key, " ".join(x["question"].split()), json.dumps(design, ensure_ascii=False), precise()))
        return _view(c, _find(c, key))


def pair(cfg: Config, first: str, second: str, why: str) -> dict:
    """Two skills that are equally difficult. The method of each is random, and it is stored before anybody teaches."""
    if not why.strip():
        raise BrainError("LEARNER_INPUT", "--why is empty", "Say why the two skills are equally difficult. Nobody can check it later without this")
    with records._writing(cfg) as c:
        row = _open(c)
        if not row:
            raise BrainError("TRIAL_UNKNOWN", "No trial is open", "Start one with: brain learner trial create FILE", 4)
        design, pairs = json.loads(row["design_json"]), _pairs(c, row)
        if sum(p["state"] != "broken" for p in pairs) >= design["pairs"]:
            raise BrainError("TRIAL_FULL", f"The trial has its {design['pairs']} pairs", "The number was fixed at the start, so nobody can add pairs until the result is good", 4)
        if first == second:
            raise BrainError("LEARNER_INPUT", "A pair needs two different skills")
        levels = []
        for key in (first, second):
            if not records.find(c, "competency", key)["active"]:
                raise BrainError("LEARNER_INPUT", f"{key} is retired")
            if c.execute("SELECT 1 FROM trial_skill WHERE trial_id=? AND competency_id=?", (row["trial_id"], key)).fetchone():
                raise BrainError("TRIAL_SKILL_USED", f"{key} is in this trial already", "Each skill counts once", 4)
            levels.append(records.measure(c, key).level)
        if c.execute("SELECT 1 FROM competency_prereq WHERE (competency_id=?1 AND prereq_id=?2) OR (competency_id=?2 AND prereq_id=?1)", (first, second)).fetchone():
            raise BrainError("PAIR_NOT_EQUAL", "One of these skills builds on the other, so a lesson about one helps with both", "Choose skills that do not need each other", 4)
        if levels[0] != levels[1]:
            say = lambda n: "not assessed" if n is None else f"level {n}"
            raise BrainError("PAIR_NOT_EQUAL", f"{first} is {say(levels[0])} and {second} is {say(levels[1])}", "Choose two skills with the same level", 4)
        n, at, ids = 1 + max((p["pair"] for p in pairs), default=0), precise(), [m["id"] for m in design["methods"]]
        if secrets.randbelow(2):
            ids.reverse()
        for key, method, level in zip((first, second), ids, levels):
            c.execute("INSERT INTO trial_skill VALUES(?,?,?,?,?,?,?)", (row["trial_id"], n, key, method, level, " ".join(why.split()), at))
        return _view(c, row)


def show(cfg: Config, key: str | None = None) -> dict:
    c = db.open_state(cfg.state)
    try:
        return _view(c, _find(c, key))
    finally:
        c.close()


def _open(c):
    return c.execute("SELECT * FROM trial WHERE closed_at IS NULL").fetchone()


def _find(c, key: str | None):
    if key:
        return records.find(c, "trial", key)
    row = c.execute("SELECT * FROM trial ORDER BY closed_at IS NOT NULL, created_at DESC LIMIT 1").fetchone()
    if not row:
        raise BrainError("TRIAL_UNKNOWN", "There is no trial", "Start one with: brain learner trial create FILE")
    return row


# ---- what counts. All of it follows from the records.

def _skill(c, trial, design: dict, r) -> dict:
    """One skill: its lessons since the assignment, the answers that are the test, and what comes next.

    The test is the first answers, up to the fixed number, that are observed, without help, in an exam, each to a question that nobody answered before, and long enough after the last lesson."""
    key, end = r["competency_id"], trial["closed_at"] or "9999"
    events = [(x["at"], 0, x) for x in c.execute("SELECT at, method, seconds FROM intervention WHERE competency_id=? AND at>? AND at<?", (key, r["at"], end))]
    events += [(x["at"], 1, x) for x in c.execute("""SELECT a.attempt_id, a.at, a.criteria_json, a.grader, i.rubric, i.prompt, a.response, s.mode, a.assistance, a.assistance_basis,
                                                       EXISTS (SELECT 1 FROM attempt o WHERE o.item_id=a.item_id AND (o.at, o.attempt_id)<(a.at, a.attempt_id)) AS old
                                                     FROM attempt a JOIN item i USING(item_id) LEFT JOIN session s USING(session_id) WHERE i.competency_id=? AND a.at>? AND a.at<?""", (key, r["at"], end))]
    lessons, test, other, broken, opens = [], [], 0, None, None
    for at, answer, x in sorted(events, key=lambda e: e[:2]):
        if len(test) == design["questions"]:
            break  # from here, nothing changes the result
        if not answer:
            if x["method"] != r["method"]:
                broken = f"a lesson on {at[:10]} did not use the method of the trial"
            elif test:
                broken = f"a lesson on {at[:10]} came in the middle of the test"
            if broken:
                break
            lessons.append(x)
            opens = _text(_time(at) + timedelta(days=design["days"]) - EARLY)
        elif opens and at >= opens and x["mode"] == "exam" and x["assistance"] == "independent" and x["assistance_basis"] == "observed" and not x["old"]:
            test.append(x)
        else:
            other += 1
    done = len(test) == design["questions"]
    skill = c.execute("SELECT statement, active FROM competency WHERE competency_id=?", (key,)).fetchone()
    if not (done or broken or skill["active"] or trial["closed_at"]):
        broken = "the skill is retired"
    step = "broken" if broken else "done" if done else "lesson" if not lessons else "test" if opens <= precise() else "wait"
    return {"competency_id": key, "statement": skill["statement"], "method": r["method"], "how": next(m["how"] for m in design["methods"] if m["id"] == r["method"]), "step": step, "broken": broken,
            "test_from": opens, "asked": len(test), "questions": design["questions"], "lessons": lessons, "test": test, "other_answers": other}


def _pairs(c, trial) -> list[dict]:
    design, found = json.loads(trial["design_json"]), {}
    for r in c.execute("SELECT * FROM trial_skill WHERE trial_id=? ORDER BY pair, method", (trial["trial_id"],)).fetchall():
        p = found.setdefault(r["pair"], {"pair": r["pair"], "level": r["level"], "why": r["why"], "skills": []})
        p["skills"].append(_skill(c, trial, design, r))
    for p in found.values():
        steps = [s["step"] for s in p["skills"]]
        p["state"] = "broken" if "broken" in steps else "tested" if steps == ["done", "done"] else "running"
    return list(found.values())


def steps(c) -> dict[str, dict]:
    """The skills that the open trial still needs, each with its next step. The tutor sees it with the skill."""
    trial = _open(c)
    if not trial:
        return {}
    names = ("method", "how", "step", "test_from", "asked", "questions")
    return {s["competency_id"]: {"trial_id": trial["trial_id"], **{k: s[k] for k in names}} for p in _pairs(c, trial) if p["state"] == "running" for s in p["skills"] if s["step"] != "done"}


def check_lesson(c, competency: str, method: str, minutes: int | None, outside: bool) -> None:
    """A lesson that does not fit the trial would make the pair useless, so it needs a decision of the user."""
    x = steps(c).get(competency)
    if not x:
        if outside:
            raise BrainError("USAGE", f"No trial waits for {competency}, so --outside-trial has no meaning")
        return
    fits = method == x["method"] and not x["asked"]
    if outside and fits:
        raise BrainError("USAGE", "This lesson is the one of the trial", "Leave out --outside-trial")
    if outside:
        return
    more = "Only if the user wants this lesson now: --outside-trial. This pair then does not count, and another pair can take its place"
    if x["asked"]:
        raise BrainError("TRIAL_TEST_OPEN", f"The test of this skill has {x['asked']} of {x['questions']} answers", f"Complete the test before the next lesson. {more}", 4)
    if not fits:
        raise BrainError("TRIAL_METHOD", f"This skill is in a trial, and its method is `{x['method']}`: {x['how']}", f"Teach in this way, and record it with --method {x['method']} --minutes N. {more}", 4)
    if not minutes:
        raise BrainError("TRIAL_MINUTES", "A lesson of a trial needs --minutes", "The two methods can need a different time, and the result shows it", 4)


# ---- grades without the method

def task(cfg: Config) -> dict:
    """The answers that wait for a grade, in random order. Nothing here says the skill, the pair, the method or the first grade."""
    with records._writing(cfg) as c:
        out, hidden = [], 0
        for trial in c.execute("SELECT * FROM trial ORDER BY created_at").fetchall():
            for p in _pairs(c, trial):
                answers = [a for s in p["skills"] for a in s["test"] if a["grader"] != "key"]
                if p["state"] != "tested":
                    hidden += len(answers) if p["state"] == "running" and not trial["closed_at"] else 0
                    continue
                for a in answers:
                    row = c.execute("SELECT * FROM trial_grade WHERE trial_id=? AND attempt_id=?", (trial["trial_id"], a["attempt_id"])).fetchone()
                    if row and row["criteria_json"]:
                        continue
                    code = row["code"] if row else secrets.token_hex(6)
                    if not row:
                        c.execute("INSERT INTO trial_grade(code,trial_id,attempt_id) VALUES(?,?,?)", (code, trial["trial_id"], a["attempt_id"]))
                    out.append({"code": code, "prompt": a["prompt"], "criteria": json.loads(a["rubric"])["criteria"], "response": a["response"]})
        return {"contract": "BlindTask/1", "answers": sorted(out, key=lambda x: x["code"]), "later": hidden}  # a random code gives a random order


def grade(cfg: Config, file: Path) -> dict:
    """Store the judgment of a grader that saw only the task. It changes no level."""
    x = records._message(file, "BlindGrades/1", {"grader_model": str}, {"grades": list})
    given = x.get("grades") or []
    if not given or not all(isinstance(g, dict) and set(g) == {"code", "criteria"} and isinstance(g["code"], str) and isinstance(g["criteria"], list) for g in given) or len({g["code"] for g in given}) < len(given):
        raise BrainError("LEARNER_INPUT", "`grades` needs `code` and `criteria` for each answer, each code once")
    with records._writing(cfg) as c:
        for g in given:
            row = c.execute("SELECT g.*, a.response, i.rubric FROM trial_grade g JOIN attempt a USING(attempt_id) JOIN item i USING(item_id) WHERE code=?", (g["code"],)).fetchone()
            if not row or row["criteria_json"]:
                raise BrainError("GRADE_UNKNOWN", f"No answer with the code {g['code'][:40]} waits for a grade. Nothing was stored", "Get the task with: brain learner trial grade", 4)
            judged = records._judged(json.loads(row["rubric"])["criteria"], {"criteria": g["criteria"], "response": row["response"]})
            if any(k["met"] is None for k in judged):
                raise BrainError("LEARNER_INPUT", f"{g['code']}: `met` must be true or false here", "If the answer does not clearly say the point, it is false")
            c.execute("UPDATE trial_grade SET criteria_json=?, grader_model=?, at=? WHERE code=?", (json.dumps(judged, ensure_ascii=False), x["grader_model"], precise(), g["code"]))
    return {"contract": "BlindResult/1", "ok": True, "stored": len(given)}


# ---- the end

def close(cfg: Config, reason: str | None) -> dict:
    """When each pair has its test, anybody can close the trial. Before that, only the user can, and the result says so."""
    with records._writing(cfg) as c:
        trial = _open(c)
        if not trial:
            raise BrainError("TRIAL_UNKNOWN", "No trial is open", exit_code=4)
        complete = _complete(json.loads(trial["design_json"]), _pairs(c, trial))
        if not complete and not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise BrainError("NEEDS_A_PERSON", "The trial is not complete. Only the user can end it now, in a terminal", "Ask the user to run: brain learner trial close --reason TEXT", 4)
        if not complete and not (reason or "").strip():
            raise BrainError("USAGE", "The trial is not complete, so it needs --reason")
        c.execute("UPDATE trial SET closed_at=?, close_reason=? WHERE trial_id=?", (precise(), " ".join((reason or "").split()) or "complete", trial["trial_id"]))
        return _view(c, _find(c, trial["trial_id"]))


def _complete(design: dict, pairs: list[dict]) -> bool:
    return sum(p["state"] == "tested" for p in pairs) >= design["pairs"]


def result(cfg: Config, key: str | None) -> dict:
    """All raw data, the differences, and how often chance alone gives a difference of this size."""
    c = db.open_state(cfg.state)
    try:
        trial = _find(c, key)
        if not trial["closed_at"]:
            raise BrainError("TRIAL_OPEN", "The trial is open, and a result before the end can change what you do", "See the next steps with: brain learner trial show", 4)
        design, pairs = json.loads(trial["design_json"]), _pairs(c, trial)
        grades = {r["attempt_id"]: r for r in c.execute("SELECT * FROM trial_grade WHERE trial_id=? AND criteria_json IS NOT NULL", (trial["trial_id"],))}
        tested = [p for p in pairs if p["state"] == "tested"]
        if wait := sum(a["grader"] != "key" and a["attempt_id"] not in grades for p in tested for s in p["skills"] for a in s["test"]):
            raise BrainError("TRIAL_NOT_GRADED", f"{wait} answers wait for a grade without the method", "Get them with: brain learner trial grade", 4)
        one, two = (m["id"] for m in design["methods"])
        rows, differences = [], []
        for p in tested:
            scores, skills = {}, {}
            for s in p["skills"]:
                answers = [_score(a, grades.get(a["attempt_id"])) for a in s["test"]]
                scores[s["method"]] = score = sum(answers, Fraction()) / len(answers)
                skills[s["method"]] = {"competency_id": s["competency_id"], "statement": s["statement"], "method": s["method"], "score": _round(score), "lessons": len(s["lessons"]), "minutes": sum(x["seconds"] or 0 for x in s["lessons"]) // 60,
                                       "days_until_test": round((_time(s["test"][0]["at"]) - _time(s["lessons"][-1]["at"])).total_seconds() / 86400, 1), "other_answers": s["other_answers"],
                                       "answers": [{"attempt_id": a["attempt_id"], "at": a["at"], "score": _round(n), "graded_by": "key" if a["grader"] == "key" else grades[a["attempt_id"]]["grader_model"]} for a, n in zip(s["test"], answers)]}
            differences.append(scores[one] - scores[two])
            rows.append({"pair": p["pair"], "why": p["why"], "level": p["level"], "difference": _round(differences[-1]), "skills": [skills[one], skills[two]]})
        chance, complete = _chance(differences), _complete(design, pairs)
        mean = sum(differences, Fraction()) / len(differences) if differences else None
        return {"contract": "TrialResult/1", "trial_id": trial["trial_id"], "question": trial["question"], "methods": design["methods"], "planned_pairs": design["pairs"], "complete": complete, "closed_at": trial["closed_at"], "close_reason": trial["close_reason"],
                "pairs": rows, "left_out": [{"pair": p["pair"], "why": next((s["broken"] for s in p["skills"] if s["broken"]), "the test is not complete")} for p in pairs if p["state"] != "tested"],
                "mean_difference": None if mean is None else _round(mean), "chance": None if chance is None else round(float(chance), 4), "reading": _reading(one, two, mean, chance, len(rows), complete)}
    finally:
        c.close()


def _score(a, blind) -> Fraction:
    """The part of the required points that the answer says. A key gives all or nothing."""
    rubric = json.loads(a["rubric"])
    met = {k["id"]: bool(k["met"]) for k in json.loads(a["criteria_json"] if a["grader"] == "key" else blind["criteria_json"])}
    if a["grader"] == "key":
        return Fraction(met["key"])
    needed = [k["id"] for k in rubric["criteria"] if k["required"]]
    return Fraction(sum(met[k] for k in needed), len(needed))


def _chance(differences: list[Fraction]) -> Fraction | None:
    """Paired randomization test, two-sided and exact: if the method had no effect, each difference could have the other sign."""
    if not differences:
        return None
    sums = {Fraction(): 1}
    for d in differences:
        new = {}
        for total, n in sums.items():
            for x in (total + d, total - d):
                new[x] = new.get(x, 0) + n
        sums = new
    seen = abs(sum(differences, Fraction()))
    return Fraction(sum(n for total, n in sums.items() if abs(total) >= seen), 2 ** len(differences))


def _reading(one: str, two: str, mean: Fraction | None, chance: Fraction | None, n: int, complete: bool) -> str:
    if mean is None:
        return "No pair has a complete test, so there is no result."
    out = [] if complete else [f"The trial was ended early with {n} pairs, so the result is weak, also if it looks clear."]
    if chance < Fraction(1, 20) and complete:
        out.append(f"`{one if mean > 0 else two}` was better in this trial. Chance alone gives such a difference in {float(chance):.1%} of the cases.")
    else:
        out.append(f"The trial does not show that one method is better. Chance alone gives such a difference in {float(chance):.1%} of the cases. This does not prove that the methods are equal.")
    return " ".join([*out, "It is about one person and these skills."])


def _round(x: Fraction) -> float:
    return round(float(x), 3)


def _view(c, trial) -> dict:
    """The design and the progress. The scores stay hidden until the trial is closed."""
    design, pairs = json.loads(trial["design_json"]), _pairs(c, trial)
    names = ("competency_id", "statement", "method", "step", "broken", "test_from", "asked", "questions")
    wait = c.execute("SELECT count(*) FROM trial_grade WHERE trial_id=? AND criteria_json IS NOT NULL", (trial["trial_id"],)).fetchone()[0]
    ready = sum(a["grader"] != "key" for p in pairs if p["state"] == "tested" for s in p["skills"] for a in s["test"])
    return {"contract": "TrialView/1", "trial_id": trial["trial_id"], "question": trial["question"], **design_view(design), "created_at": trial["created_at"], "closed_at": trial["closed_at"], "close_reason": trial["close_reason"],
            "pairs": [{"pair": p["pair"], "level": p["level"], "why": p["why"], "state": p["state"], "skills": [{k: s[k] for k in names} for s in p["skills"]]} for p in pairs],
            "tested_pairs": sum(p["state"] == "tested" for p in pairs), "to_grade": ready - wait, "complete": _complete(design, pairs)}


def design_view(design: dict) -> dict:
    return {"methods": design["methods"], "planned_pairs": design["pairs"], "questions": design["questions"], "days": design["days"]}


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _text(at: datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
