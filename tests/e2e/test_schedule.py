"""When to ask again (E2E-49). The clock is moved for each command; the FSRS package is the real one."""
import json
import sqlite3
from datetime import datetime

import pytest
from test_candidates import C, lib  # noqa: F401
from test_learner import RUBRIC, Learner
from test_recheck import climb, decide, release

DAY = 24


@pytest.fixture
def x(ready):
    return Learner(ready)


def due(x, at, *args):
    return x("due", *args, at=at)


def kinds(x, at, *args):
    return [(d["kind"], d["item_id"] or d["competency_id"]) for d in due(x, at, *args)["due"]]


def stored(x):
    """{question or skill: (method, days from its last answer or check to the next)}"""
    out = {}
    for method, item, skill, state, at in x.b.sql("SELECT scheduler, item_id, competency_id, state_json, due_at FROM review_schedule"):
        state = json.loads(state)
        last = datetime.fromisoformat(state.get("last") or state["since"])
        out[item or skill] = (method, (datetime.fromisoformat(at) - last).days)
    return out


def check(x, at, met=True, **more):
    """One practical question, new each time."""
    return x.judged(x.item("apply", criteria=RUBRIC, at=at), x.session(at=at), met, at=at, **more)


def test_e2e_49_recall_questions_follow_fsrs(x):
    """The first intervals are the default parameters of FSRS-6: 0.21, 1.29, 2.31 and 8.30 days, at least one day."""
    s = x.session()
    cases = {"wrong": ({"response": "timeout=0"}, 1), "help": ({"assistance": "hinted"}, 1), "right": ({}, 2), "easy": ({"seconds": 4, "learner_confidence": 95}, 8), "slow": ({"seconds": 60, "learner_confidence": 95}, 2),
             "guess": ({"learner_confidence": 10}, 1), "not seen": ({"ask": False}, 1)}
    items = {name: x.item("recall") for name in cases}
    for name, (how, _) in cases.items():
        x.answer(items[name], s, **how)
    assert stored(x) == {items[name]: ("fsrs6", days) for name, (_, days) in cases.items()}  # recall alone starts no skill check
    x.answer(x.item("recall"), s, assistance="ai_produced")
    x.item("recall")  # never answered
    assert len(stored(x)) == len(cases) and kinds(x, 1) == [] and due(x, 1)["next_due_at"]
    r = due(x, 2 * DAY)["due"]
    assert {d["item_id"] for d in r} == {items[k] for k, (_, days) in cases.items() if days < 8} and {d["kind"] for d in r} == {"recall"}
    assert [d["due_at"] for d in r] == sorted(d["due_at"] for d in r)
    first = r[0]
    # a correct answer on the day moves it further away each time; a wrong one brings it back
    right, days, at = items["right"], [2], 2 * DAY
    for _ in range(5):
        x.answer(right, x.session(at=at), at=at)
        days.append(stored(x)[right][1])
        at += days[-1] * DAY
    assert days == [2, 11, 46, 163, 365, 365]  # no random days, and at most one year
    x.answer(right, x.session(at=at), "timeout=0", at=at)
    assert stored(x)[right][1] == 8 and first["days_late"] in (0, 1) and due(x, 30 * DAY)["due"][0]["days_late"] > 20


def test_e2e_49_skills_are_checked_after_7_30_and_90_days(x):
    check(x, 0, assistance="hinted")
    assert stored(x) == {}
    check(x, 1)
    assert stored(x) == {x.k: ("ladder", 7)} and kinds(x, 5 * DAY) == [] and kinds(x, 5 * DAY, "--days", "7") == [("skill_check", x.k)]
    check(x, 3 * DAY)  # too early to say anything about memory
    check(x, 4 * DAY, met=False)
    assert stored(x) == {x.k: ("ladder", 7)} and x.b.sql("SELECT * FROM reassessment") == []
    at = 8 * DAY
    assert kinds(x, at) == [("skill_check", x.k)] and "7 days after" in due(x, at)["due"][0]["why"]
    for days in (30, 90, 90):
        check(x, at)
        assert stored(x) == {x.k: ("ladder", days)} and kinds(x, at + 1) == []
        at += days * DAY
    # a failed check wants a new answer now
    r = check(x, at, met=False)["competencies"][0]
    assert r["demonstrated_level"] == 3 and r["currency"] == "not_monitored" and r["last_recheck"] is None
    d, = due(x, at + 1)["due"]
    assert (d["kind"], d["competency_id"]) == ("forgotten", x.k) and "was not correct" in d["why"]
    check(x, at + 1, met=False)
    x("taught", x.k, "--method", "contrast", "--reason", "it was gone", at=at + 2)
    assert kinds(x, at + 2) == [("forgotten", x.k)]  # teaching is not an answer
    key = check(x, at + 3)["attempt"]["attempt_id"]
    assert kinds(x, at + 4) == [] and stored(x) == {x.k: ("ladder", 7)}
    assert [(c["reason"], c["status"], c["satisfied_by"]) for c in x("show", x.k)["rechecks"]] == [("forgotten", "satisfied", key)]
    assert x.b.sql("SELECT count(*) FROM review_schedule WHERE item_id IS NOT NULL AND competency_id IS NOT NULL") == [(0,)]


def test_teaching_starts_the_steps_again(x):
    check(x, 0)
    check(x, 7 * DAY)
    assert stored(x) == {x.k: ("ladder", 30)}
    x("taught", x.k, "--method", "explanation", "--reason", "a question", at=20 * DAY)
    assert stored(x) == {x.k: ("ladder", 7)} and kinds(x, 25 * DAY) == [] and kinds(x, 27 * DAY) == [("skill_check", x.k)]
    x.judged(x.item("apply", criteria=RUBRIC), x.session("socratic", at=27 * DAY), at=27 * DAY)  # a tutor taught and did not record it
    assert stored(x) == {x.k: ("ladder", 7)} and kinds(x, 28 * DAY) == []


def test_the_user_corrects_a_failed_check(x):
    check(x, 0)
    key = check(x, 8 * DAY, met=False)["attempt"]["attempt_id"]
    rows = lambda: x.b.sql("SELECT status, decided_by FROM reassessment")
    assert rows() == [("open", None)]
    assert x.grade(key, "c", "it was right", at=8 * DAY + 1)[0] == 0
    assert rows() == [("waived", "brain")] and kinds(x, 9 * DAY) == [] and stored(x) == {x.k: ("ladder", 30)}
    x.grade(key, "i", "no, it was wrong", at=8 * DAY + 2)
    assert rows() == [("open", None)] and stored(x) == {x.k: ("ladder", 0)} and kinds(x, 9 * DAY) == [("forgotten", x.k)]
    rea = due(x, 9 * DAY)["due"][0]["reassessment_id"]
    assert x.person("recheck", "waive", rea, "--reason", "not needed", at=9 * DAY)[0] == 0
    assert rows() == [("waived", "user")] and kinds(x, 10 * DAY) == [] and kinds(x, 16 * DAY) == [("skill_check", x.k)]
    assert kinds(x, 16 * DAY) == [("skill_check", x.k)] and x.b.sql("SELECT count(*) FROM reassessment") == [(1,)]


def test_a_slip_and_a_retired_skill(x):
    check(x, 0)
    key = check(x, 8 * DAY, met=False)["attempt"]["attempt_id"]
    x.grade(key, "s", "a typing error", at=8 * DAY)
    assert kinds(x, 8 * DAY) == [("skill_check", x.k)]
    x("competency", "retire", x.k)
    assert kinds(x, 8 * DAY) == [] and x("due", "--days", "-1", code=1) == "USAGE"


def test_a_source_change_and_the_schedule(lib, site):  # noqa: F811
    x = Learner(lib)
    x.k = x("competency", "add", "Send requests through another server", "--requires", C)["competency_id"]
    climb(x, x.k, [C])
    old = x.item("recall", claims=[C])
    x.answer(old, x.session(at=61), at=61)
    other = x("competency", "add", "Something else")["competency_id"]
    x.judged(x.item("apply", competency_id=other, criteria=RUBRIC), x.session(at=61), at=61)
    assert set(stored(x)) == {old, x.k, other}
    release(x, site, C)
    decide(x, C)
    assert set(stored(x)) == {x.k, other}  # the old question would train the old rule
    assert kinds(x, 60 * DAY) == [("source_changed", x.k), ("skill_check", other)]  # one entry for one skill
    x.judged(x.item("apply", criteria=RUBRIC), x.session(at=101), False, at=101, purpose="reassessment", subject_version="0.28.0")
    x.judged(x.item("apply", criteria=RUBRIC), x.session(at=40 * DAY), False, at=40 * DAY, purpose="reassessment", subject_version="0.28.0")
    assert x.b.sql("SELECT reason FROM reassessment") == [("external_change",)]  # the old rule is not forgotten knowledge


def test_schedules_are_made_again_and_shown(x):
    check(x, 0)
    x.answer(x.item("recall"), x.session())
    before = stored(x)
    c = sqlite3.connect(x.b.data / "state.sqlite")
    with c:
        c.execute("DELETE FROM review_schedule")
    c.close()
    text = x.person("due", at=9 * DAY)[1]
    assert stored(x) == before and "skill check: Set an HTTPX timeout (check 7 days after" in text and "2 days late" in text and "recall question" in text
    assert "next question due on" in x.person("status")[1] and x("status")["competencies"][0]["review_due_at"]
    assert "Nothing is due" in x.person("due")[1]


def test_a_partly_correct_check_is_a_failed_check(x):
    """Found in a trial: the wrong command, but the right number of commits, was put off for a week."""
    two = [{"id": "a", "text": "Uses the right command"}, {"id": "b", "text": "Names the right target"}]
    check(x, 0)
    item, said = x.item("apply", criteria=two), "git reset --hard HEAD~2"
    r = x.answer(item, x.session(at=8 * DAY), said, at=8 * DAY, criteria=[{"id": "a", "met": False}, {"id": "b", "met": True, "learner_quote": "HEAD~2"}])
    assert r["attempt"]["outcome"] == "partial" and kinds(x, 8 * DAY + 1) == [("forgotten", x.k)]
    assert "(the check on" in (text := x.person("due", at=9 * DAY)[1]) and "1 day late" in text and "1 days" not in text
