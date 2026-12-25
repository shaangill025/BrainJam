"""A plan for the minutes that the user has (E2E-18). The clock is moved for each command."""
import sqlite3

import pytest
from test_candidates import C, lib  # noqa: F401
from test_learner import RUBRIC, Learner
from test_project import project
from test_recheck import climb, decide, release

DAY = 24


@pytest.fixture
def x(ready):
    return Learner(ready)


def plan(x, minutes, at=0):
    p = x("plan", "--minutes", str(minutes), at=at)
    assert p["planned_minutes"] == sum(k["minutes"] for k in p["choices"]) <= minutes and all(k["why"] for k in p["choices"])
    assert x("plan", "--minutes", str(minutes), at=at)["choices"] == p["choices"]  # planning changes nothing
    return p


def short(p):
    return [(k["kind"], k["minutes"]) for k in p["choices"]]


def skill(x, name, *args, at=0):
    return x("competency", "add", name, *args, at=at)["competency_id"]


def shown(x, key, at=0, met=True, **more):
    """One practical answer without help."""
    return x.judged(x.item("apply", competency_id=key, criteria=RUBRIC, at=at), x.session(at=at), met, at=at, **more)


def recalls(x, n, key):
    s = x.session()
    for _ in range(n):
        x.answer(x.item("recall", competency_id=key), s)


def test_e2e_18_45_minutes_with_an_urgent_recheck(lib, site):  # noqa: F811
    x = Learner(lib)
    changed = skill(x, "Send requests through another server", "--requires", C)
    climb(x, changed, [C])
    recalls(x, 15, x.k)
    old = skill(x, "Read a trace")
    shown(x, old)
    release(x, site, C)
    decide(x, C)
    new = skill(x, "Choose a pool size")
    c = sqlite3.connect(lib.data / "state.sqlite")
    with c:
        c.execute("UPDATE reassessment SET created_at='2027-01-20T09:00:00.000000Z'")
    c.close()
    folder = project(lib, "service", {"httpx": "0.28.1"})  # a project uses the new version, so the check is urgent
    at = 20 * DAY
    p = plan(x, 45, at)
    assert short(p) == [("source_changed", 15), ("skill_check", 5)] + [("recall", 1)] * 15 + [("practice", 10)]
    assert p["choices"][0]["competency_id"] == changed and p["choices"][0]["reassessment_id"] and "a source changed" in p["choices"][0]["why"] and "affects now service (0.28.1)" in p["choices"][0]["why"]
    assert [k["competency_id"] for k in p["choices"] if k["kind"] == "skill_check"] == [old]
    assert [k["mode"] for k in p["choices"]] == ["relearn"] + ["drill"] * 16 + ["practice"]
    assert short(plan(x, 60, at))[-2:] == [("recall", 1), ("learn", 25)] and plan(x, 60, at)["choices"][-1]["competency_id"] == new
    # an urgent recheck comes first in any time; without time to teach, it is only the question
    assert short(plan(x, 5, at)) == [("source_changed", 5)] and "only the question" in plan(x, 5, at)["choices"][0]["why"]
    assert short(plan(x, 20, at)) == [("source_changed", 15)] + [("recall", 1)] * 5
    lib("project", "remove", folder.name)
    late = plan(x, 13, at)  # not urgent: the skill check has waited longer
    assert short(late) == [("skill_check", 5), ("source_changed", 5)] + [("recall", 1)] * 3 and "1 day late" in late["choices"][1]["why"]


def test_recall_does_not_push_out_other_work(x):
    recalls(x, 30, x.k)
    shown(x, checked := skill(x, "Read a trace"))
    topic = skill(x, "Choose a pool size")
    at = 9 * DAY
    p = plan(x, 20, at)
    assert short(p)[0] == ("skill_check", 5) and p["choices"][0]["competency_id"] == checked and short(p)[1:] == [("recall", 1)] * 15
    assert p["left_out"] == [{"kind": "recall", "count": 15, "why": "no time left"}]
    assert short(plan(x, 5, at)) == [("recall", 1)] * 5  # one minute is for recall, and a check does not fit into four
    long = plan(x, 45, at)  # from 45 minutes, a topic comes before more recall
    assert [k["competency_id"] for k in long["choices"] if k["kind"] == "learn"] == [topic] and long["planned_minutes"] == 45
    assert sum(k["kind"] == "recall" for k in long["choices"]) >= 11 and long["choices"][-1]["kind"] == "learn"
    text = x.person("plan", "--minutes", "20", at=at)[1]
    assert "Plan: 20 of 20 minutes" in text and "Not in this plan: 15 x recall question, no time left" in text and "skill check: Read a trace (check 7 days after" in text


def test_a_goal_step_when_nothing_is_due(x):
    assert plan(x, 15)["choices"] == [] and plan(x, 15)["left_out"] == [{"kind": "learn", "count": 1, "why": "needs 20 minutes"}] and plan(x, 15)["ask"] is None
    p = plan(x, 30)
    assert short(p) == [("learn", 30)] and p["choices"][0]["mode"] == "socratic" and p["choices"][0]["why"] == "not assessed yet"
    assert short(plan(x, 240)) == [("learn", 60)]  # one topic, with a limit
    shown(x, x.k)
    assert plan(x, 30, at=5)["choices"] == [] and "less than a day old" in plan(x, 30, at=5)["left_out"][0]["why"]
    p = plan(x, 30, at=30)
    assert short(p) == [("practice", 10)] and "level 3, goal 4; needs correct answers without help to two different questions on two days" in p["choices"][0]["why"]
    x("competency", "retire", x.k)
    assert plan(x, 30, at=30)["ask"] == "What do you want to be able to do?" and x("plan", "--minutes", "4", code=1) == "USAGE" == x("plan", "--minutes", "481", code=1)
    done = skill(x, "Name the default", "--target", "3")
    shown(x, done)
    assert plan(x, 30, at=30)["ask"]  # the goal is reached


def test_free_time_asks_for_a_new_topic(x):
    shown(x, x.k)
    p = plan(x, 30, at=9 * DAY)
    assert short(p) == [("skill_check", 5)] and p["ask"]  # no second task for the skill that has a check
    assert plan(x, 20, at=9 * DAY)["ask"] is None


def test_a_skill_waits_for_the_skills_before_it(x):
    shown(x, alone := skill(x, "Close a client"))
    last = skill(x, "Design a client", "--after", x.k)
    other = skill(x, "Read a trace")
    basic = skill(x, "Name the four limits")
    skill(x, "Tune the limits", "--after", basic)
    p = plan(x, 60)["choices"]
    assert p[0]["competency_id"] == x.k and "needed for: Design a client" in p[0]["why"]
    shown(x, x.k)
    assert plan(x, 60, at=1)["choices"][0]["competency_id"] == basic
    shown(x, basic)
    x.answer(x.item("explain", competency_id=other), x.session(), "timeout=0")  # started, level 0
    p = plan(x, 60, at=1)["choices"]
    assert p[0]["competency_id"] == other and "level 0, goal 4; needs one correct" in p[0]["why"]
    x("competency", "retire", other)
    assert plan(x, 60, at=1)["choices"][0]["competency_id"] == last
    # among the due checks, a skill that another one builds on comes first
    checks = [k["competency_id"] for k in plan(x, 60, at=9 * DAY)["choices"] if k["kind"] == "skill_check"]
    assert set(checks) == {x.k, basic, alone} and checks[-1] == alone


def test_a_skill_is_not_a_topic_before_its_basis_is_known(x):
    last = skill(x, "Design a client", "--after", x.k)
    x.answer(x.item(), x.session(), assistance="guided")
    assert x.level(1)["demonstrated_level"] == 2 and plan(x, 60, at=1)["choices"] == []
    shown(x, x.k, at=2)
    assert [k["competency_id"] for k in plan(x, 60, at=3)["choices"]] == [last]


def test_a_failed_check_comes_before_other_checks(x):
    shown(x, x.k)
    shown(x, failed := skill(x, "Read a trace"))
    shown(x, failed, at=9 * DAY, met=False)
    p = plan(x, 6, at=9 * DAY + 1)
    assert [(k["kind"], k["competency_id"]) for k in p["choices"]] == [("forgotten", failed)] and p["left_out"] == [{"kind": "skill_check", "count": 1, "why": "no time left"}]
    assert [k["kind"] for k in plan(x, 10, at=9 * DAY + 1)["choices"]] == ["forgotten", "skill_check"]
