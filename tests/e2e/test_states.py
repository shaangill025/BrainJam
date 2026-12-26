"""Six things that must not look the same in a report (E2E-44): three about the person, three about the rule, the projects and the questions."""
import subprocess
import sys
from pathlib import Path

import pytest
from test_candidates import B, C, E, PKG, lib  # noqa: F401
from test_learner import Learner
from test_misconceptions import add, ask, error
from test_project import cmd, npm, project
from test_recheck import NOW, climb, decide, probe, release, x  # noqa: F401
from test_refresh import DOC, put, run
from test_run import Wiki
from test_schedule import DAY, check

NAMES = {"never_assessed", "forgotten", "misunderstood", "claim_changed", "claim_not_applicable", "item_obsolete"}


def states(x, k=None, at=NOW + 90):  # noqa: F811
    r = x("status", k or x.k, at=at)["competencies"][0]
    assert x("show", k or x.k, at=at)["status"]["states"] == r["states"]
    return {s["state"]: s["text"] for s in r["states"]}


def text(x, k, at=NOW + 90):  # noqa: F811
    r = subprocess.run([Path(sys.executable).parent / "brain", "learner", "status", k], capture_output=True, text=True, env={**x.b.env, **x.env(at)}, check=True)
    return r.stdout


def new_rule(x, applies=f"{PKG} >=0.28"):  # noqa: F811
    """The wiki gets a new claim for the old one."""
    w = x.b.w
    w.begin()
    p = w.read("concepts/p0.md")
    old = next(line for line in p.split("\n") if line.endswith(f"^{C}"))
    w.run("commit", "-m", "new", w.edit("concepts/p0.md", p.replace(old, old + f"\n- Use `proxy` now. [class:: judgment] [applies:: {applies}] [supersedes:: {C}] ^{E}")), w.log("new"))


def test_e2e_44_six_different_states(x, site):  # noqa: F811
    skill = lambda name, *more: x("competency", "add", name, *more)["competency_id"]
    never, forgot, wrong, project_, old = skill("Never"), skill("Forgot"), skill("Wrong"), skill("Project", "--requires", C), skill("Old")
    for k, at, met in ((forgot, 0, True), (forgot, 8 * DAY, False)):
        x.answer(x.item(competency_id=k, at=at), x.session(at=at), "timeout=5" if met else "timeout=0", at=at)
    add(x, error(x, key=wrong, at=NOW), at=NOW)
    climb(x, project_, [C])
    project(x.b, "shop", {"httpx": "0.28.1"})
    climb(x, old, [B])
    put(site, {**DOC, "Pools": "The pool has no limit.", "Proxies": "Pass the `proxies` argument to send all requests to another server."})
    run(x.b, x.b.doc)
    decide(x, B)  # no version, so the old questions are right for no version
    at = 9 * DAY
    levels = x.b.sql("SELECT * FROM mastery_event")
    found = {k: states(x, k, at) for k in (never, forgot, wrong, project_, old)}
    assert {k: set(v) for k, v in found.items()} == {never: {"never_assessed"}, forgot: {"forgotten"}, wrong: {"misunderstood"}, project_: {"claim_not_applicable"}, old: {"item_obsolete"}}
    assert found[project_]["claim_not_applicable"] == f"the rule is for {PKG} >=0.18,<0.28, and shop uses 0.28.1"
    assert "2 questions are" in found[old]["item_obsolete"] and "A read timeout limits the total time (the answer on " in found[wrong]["misunderstood"]
    release(x, site, C)
    decide(x, C, at=at)
    assert set(states(x, project_, at + 1)) == {"claim_changed", "claim_not_applicable", "item_obsolete"} and f"{PKG}@0.28.0" in states(x, project_, at + 1)["claim_changed"]
    words = [text(x, never, at), text(x, forgot, at), text(x, wrong, at), text(x, old, at), text(x, project_, at + 1)]
    for n, name in enumerate(["NOT ASKED YET: ", "FORGOTTEN: ", "POSSIBLE WRONG IDEA: ", "OLD QUESTION: ", "THE RULE CHANGED, not you: "]):
        assert [name in w for w in words[:4]] == [i == n for i in range(4)] and (n < 3) is (name not in words[4]), name
    assert "NOT FOR YOUR PROJECTS: " in words[4] and "recheck this" not in words[4]
    assert x.b.sql("SELECT * FROM mastery_event") == levels  # a report changes no level


def test_a_state_goes_away_with_its_reason(x, site):  # noqa: F811
    assert states(x) == {}
    release(x, site, C)
    decide(x, C)
    assert set(states(x)) == {"claim_changed", "item_obsolete"}
    probe(x)
    assert states(x) == {}  # the new question replaces the old ones, and its answer closes the check
    check(x, 0)
    check(x, 8 * DAY, met=False)
    assert set(states(x, at=9 * DAY)) == {"forgotten"}
    check(x, 9 * DAY)
    assert states(x, at=9 * DAY + 1) == {}


def test_a_newer_question_about_another_rule_replaces_nothing(x, site):  # noqa: F811
    release(x, site, C)
    decide(x, C)
    x.item("explain", criteria=[{"id": "a", "text": "Says it"}], claims=[B], at=NOW + 2)
    assert "2 questions are" in states(x)["item_obsolete"]
    new_rule(x)
    x.item("explain", criteria=[{"id": "a", "text": "Says it"}], claims=[E], at=NOW + 3)  # about the claim that replaced the old one
    assert set(states(x)) == {"claim_changed"}


def test_the_newest_rule_and_all_projects_count(x):  # noqa: F811
    project(x.b, "shop", {"httpx": "0.27.2"})
    project(x.b, "other", {"requests": "2.0"})
    assert states(x) == {}  # the old rule is right for this project
    new_rule(x)
    assert states(x) == {"claim_not_applicable": f"the rule is for {PKG} >=0.28, and shop uses 0.27.2"}
    project(x.b, "new", {"httpx": "0.28.1"})
    assert states(x) == {}
    cmd(x.b, "remove", "shop")
    cmd(x.b, "remove", "new")
    assert states(x) == {}  # no project has the package


@pytest.mark.parametrize("applies, version, outside", [("<0.28", "0.28.0", True), ("<=0.28", "0.28.0", False), (">0.28", "0.28", True), (">=0.28", "0.28.0", False), (">=0.3", "0.28.0", False), ("==0.27.2", "0.27.2", False), ("==0.27.2", "0.27.3", True),
                                                       ("<0.28", "0.28.0rc1", False), (">=0.28", "0.28.0rc1", False), (">=0.28", "0.27.0rc1", True), ("since autumn", "0.28.0", False), (">=0.18, <0.28", "0.28.0", True)])
def test_the_edges_of_a_range(ready, applies, version, outside):
    w = Wiki(ready)
    w.add(0, f"- A rule. [class:: judgment] [applies:: {PKG} {applies}] ^{C}")
    x = Learner(ready)
    k = x("competency", "add", "Skill", "--requires", C)["competency_id"]
    project(ready, "shop", {"httpx": version})
    x.answer(x.item(competency_id=k), x.session())
    assert set(states(x, k)) == ({"claim_not_applicable"} if outside else set())


def test_a_confirmed_idea_and_an_npm_project(ready):
    w = Wiki(ready)
    w.add(0, f"- A rule. [class:: judgment] [applies:: pkg:npm/left >=2] ^{C}")
    x = Learner(ready)
    k = x("competency", "add", "Skill", "--requires", C)["competency_id"]
    project(ready, "web", **{"package-lock.json": npm({"node_modules/left": {"version": "1.9.0"}, "node_modules/a/node_modules/left": {"version": "1.8.0"}})})
    idea = add(x, error(x, key=k))
    ask(x, idea, key=k, response="timeout=300", at=1)
    found = states(x, k)
    assert found["claim_not_applicable"] == "the rule is for pkg:npm/left >=2, and web uses 1.8.0 and 1.9.0"
    assert "   WRONG IDEA: " in text(x, k) and "it predicted the wrong answer" in found["misunderstood"]
