"""Wrong ideas behind errors (E2E-13). Only answers change a status. The clock is moved for each command."""
import sqlite3

import pytest
from conftest import codes
from test_learner import RUBRIC, Learner

DAY = 24
IDEA = {"statement": "A read timeout limits the total time", "why_wrong": "Each new byte starts the limit again", "correction": "It limits the time without network activity"}
WRONG = "It stops the download after five seconds in total."


@pytest.fixture
def x(ready):
    return Learner(ready)


def error(x, key=None, at=0, response=WRONG, item=None, mode="exam", **more):
    """A wrong answer. Returns its attempt_id."""
    item = item or x.item("explain", competency_id=key or x.k, criteria=RUBRIC, at=at)
    return x.answer(item, x.session(mode, at=at), response, criteria=[{"id": "a", "met": False}], at=at, **more)["attempt"]["attempt_id"]


def add(x, attempt, quote="five seconds in total", at=0, code=0, **more):
    r = x("misconception", "add", x.file("Misconception/1", **{**IDEA, "attempt_id": attempt, "learner_quote": quote, **more}), at=at, code=code)
    return r if code else r["misconception_id"]


def group(x, *members, at=0, code=0, statement="A limit is always for the whole operation"):
    r = x("misconception", "add", x.file("Misconception/1", **{**IDEA, "statement": statement, "members": list(members)}), at=at, code=code)
    return r if code else r["misconception_id"]


def probe(x, *ideas, key=None, at=0, form="apply", code=0, predicts="timeout=300", **more):
    """A question for which the idea predicts the answer timeout=300."""
    return x.item(form, competency_id=key or x.k, at=at, code=code, misconceptions=[{"id": i, "predicts": predicts} for i in ideas], **more)


def ask(x, *ideas, response="timeout=5", at=0, key=None, mode="exam", form="apply", **more):
    return x.answer(probe(x, *ideas, key=key, at=at, form=form), x.session(mode, at=at), response, at=at, **more)


def show(x, idea, at=5000):
    return next(m for m in x("misconception", "list", "--all", at=at)["misconceptions"] if m["misconception_id"] == idea)


def status(x, idea):
    m = show(x, idea)
    return m["status"], m["needs"]


def test_e2e_13_an_idea_is_confirmed_corrected_and_comes_back(x):
    idea = add(x, error(x))
    assert status(x, idea) == ("suspected", "test")
    ask(x, idea, response="timeout=300", at=1)  # brain itself sees the predicted answer
    m = show(x, idea)
    assert (m["status"], m["needs"], len(m["seen"]), len(m["tested_by"])) == ("confirmed", "correction", 2, 1) and "another question" in m["because"]
    assert [a["error_kind"] for a in x("show", x.k)["attempts"]].count("misconception") == 1
    x("taught", x.k, "--method", "contrast", "--reason", "total time", at=2)
    assert status(x, idea) == ("confirmed", "check")
    ask(x, idea, at=3)
    ask(x, idea, at=4)
    assert status(x, idea)[0] == "confirmed"  # two questions, but one day
    again = probe(x, idea, at=40)
    x.answer(again, x.session(at=40), at=40)
    m = show(x, idea)
    assert (m["status"], m["needs"]) == ("corrected", None) and "two questions" in m["because"]
    item = x.item("explain", criteria=RUBRIC, at=200)
    error(x, at=200, item=item, shows=[{"id": idea, "learner_quote": "five seconds in total"}])
    m = show(x, idea)
    assert (m["status"], m["needs"]) == ("relapsed", "correction") and "after the correction on" in m["because"]
    ask(x, idea, at=201)
    assert status(x, idea) == ("relapsed", "check")  # the correct answers from before do not count
    ask(x, idea, at=240)
    assert status(x, idea)[0] == "corrected"


def test_the_same_question_on_two_days_corrects_nothing(x):
    idea = add(x, error(x))
    ask(x, idea, response="timeout=300", at=1)
    item = probe(x, idea, at=30)
    for at in (30, 60):
        x.answer(item, x.session(at=at), at=at)
    assert status(x, idea) == ("confirmed", "check")
    ask(x, idea, at=90)
    assert status(x, idea)[0] == "corrected"


@pytest.mark.parametrize("name,how,expected", [
    ("correct", {}, "rejected"), ("another error", {"response": "timeout=0"}, "rejected"), ("does not know", {"response": "?", "error_kind": "gap"}, "suspected"),
    ("a guess", {"response": "timeout=0", "learner_confidence": 10}, "suspected"), ("guessed as predicted", {"response": "timeout=300", "learner_confidence": 10}, "suspected"), ("with a hint", {"assistance": "hinted"}, "suspected"),
    ("a choice", {"form": "mcq"}, "suspected"), ("not seen", {"ask": False}, "suspected"), ("written by an AI", {"response": "timeout=300", "assistance": "ai_produced"}, "suspected"), ("predicted", {"response": "timeout=300"}, "confirmed")])
def test_a_question_decides_about_a_suspicion(x, name, how, expected):
    idea = add(x, error(x))
    ask(x, idea, at=1, **how)
    m = show(x, idea)
    assert m["status"] == expected, name
    if expected == "rejected":
        assert "but the answer was" in m["because"] and x("misconception", "list")["misconceptions"] == []


def test_an_idea_that_returns_after_a_rejection(x):
    """One question, again and again, does not make an idea sure. A rejected idea can be recorded again."""
    idea = add(x, error(x))
    item = probe(x, idea, at=1)
    for at, response, expected in ((1, "timeout=5", "rejected"), (2, "timeout=300", "suspected"), (3, "timeout=300", "suspected")):
        x.answer(item, x.session(at=at), response, at=at)
        assert status(x, idea)[0] == expected
    x.answer(item, x.session(at=4), at=4)
    assert status(x, idea)[0] == "rejected" and add(x, error(x, at=5), at=5) != idea


def test_a_correct_answer_after_teaching_does_not_reject(x):
    """The learner had the idea, and the teaching worked."""
    idea = add(x, error(x))
    x("taught", x.k, "--method", "contrast", "--reason", "total time", at=1)
    ask(x, idea, at=2)
    assert status(x, idea) == ("suspected", "check")
    ask(x, idea, at=30)
    assert status(x, idea)[0] == "corrected"
    other = add(x, error(x, at=50), at=50, statement="A pool has no limit")
    ask(x, other, at=51, mode="socratic")  # a teaching session without a record of teaching
    assert status(x, other)[0] == "suspected"


def test_e2e_13_a_shared_cause_needs_a_question_of_its_own(x):
    cache = x("competency", "add", "Explain when a cache entry ends")["competency_id"]
    a, b = add(x, error(x)), add(x, error(x, cache), statement="A cache entry ends after its total age")
    root = group(x, a, b, at=1)
    m = show(x, root)
    assert (m["status"], m["needs"], m["members"], len(m["seen"]), {s["competency_id"] for s in m["seen"]}) == ("suspected", "test", [a, b], 2, {x.k, cache})
    assert show(x, a)["root"] == root
    ask(x, a, response="timeout=300", at=2)  # one member is sure; that says nothing about the shared cause
    x("taught", x.k, "--method", "contrast", "--reason", "total time", at=3)
    assert status(x, a)[0] == "confirmed" and status(x, root) == ("suspected", "test")
    ask(x, root, response="timeout=300", at=4, key=cache)
    assert status(x, root) == ("confirmed", "correction") and status(x, b)[0] == "suspected"
    assert group(x, a, b, at=5, code=4, statement="Another cause") == "LEARNER_INPUT"  # one shared cause for each idea


def test_a_rejected_shared_cause_frees_its_members(x):
    cache = x("competency", "add", "Explain when a cache entry ends")["competency_id"]
    a, b = add(x, error(x)), add(x, error(x, cache), statement="A cache entry ends after its total age")
    root = group(x, a, b, at=1)
    ask(x, root, at=2)
    assert [status(x, i)[0] for i in (root, a, b)] == ["rejected", "suspected", "suspected"]
    second = group(x, a, b, at=3, statement="Every limit starts one time")
    assert status(x, second)[0] == "suspected" and show(x, a)["root"] == second
    third = add(x, error(x, at=4), at=4, statement="A third idea")
    for other in (root, second):  # a rejected idea, and an idea that is a shared cause itself
        assert group(x, third, other, at=5, code=4, statement="Another cause") == "LEARNER_INPUT"


def test_what_cannot_be_recorded(x):
    wrong = error(x)
    s = x.session()
    right, gap = x.judged(x.item(criteria=RUBRIC), s)["attempt"]["attempt_id"], error(x, response="No idea", error_kind="gap")
    assert add(x, wrong, "ten seconds", code=2) == "QUOTE_NOT_IN_ANSWER" and add(x, "att-0", code=1) == "ATTEMPT_UNKNOWN"
    assert add(x, right, "It limits", code=4) == add(x, gap, "No idea", code=4) == "SHOWS_NO_IDEA"
    assert add(x, wrong, status="confirmed", code=1) == add(x, wrong, members=["mis-aaaaaaaa", "mis-bbbbbbbb"], code=1) == "LEARNER_INPUT"
    assert x("misconception", "list", "--all")["misconceptions"] == []  # nothing is half stored
    idea = add(x, wrong)
    assert add(x, wrong, statement=IDEA["statement"].upper(), code=4) == "MISCONCEPTION_EXISTS"
    same = add(x, error(x), statement="A second idea")
    assert group(x, idea, same, code=1) == group(x, idea, idea, code=1) == "LEARNER_INPUT"  # one skill; one idea
    assert show(x, idea)["root"] is None
    assert probe(x, idea, predicts=" timeout=5 ", code=1) == "LEARNER_INPUT"  # the correct answer tests nothing
    assert probe(x, "mis-aaaaaaaa", code=1) == "MISCONCEPTION_UNKNOWN" and probe(x, idea, idea, code=1) == "LEARNER_INPUT"
    item = x.item("explain", criteria=RUBRIC)
    x("ask", item, "--session", s)
    how = {"criteria": [{"id": "a", "met": False}], "ask": False}
    assert x.answer(item, s, WRONG, code=2, shows=[{"id": idea, "learner_quote": "ten"}], **how) == "QUOTE_NOT_IN_ANSWER"
    assert x.answer(item, s, WRONG, code=1, shows=[{"id": "mis-aaaaaaaa", "learner_quote": "five"}], **how) == "MISCONCEPTION_UNKNOWN"
    assert len(x("show", x.k)["attempts"]) == 4


def test_a_new_grade_and_a_repair_follow_the_answers(x):
    attempt = error(x)
    idea = add(x, attempt)
    with (c := sqlite3.connect(x.b.data / "state.sqlite")):
        c.execute("UPDATE misconception SET status='corrected'")
    c.close()
    assert status(x, idea)[0] == "suspected" and codes(x.b("doctor")) == {"MISCONCEPTION_DIFFERS"}
    x.b("doctor", "--repair")
    assert x.b("doctor")["findings"] == [] and x.b.sql("SELECT status FROM misconception") == [("suspected",)]
    assert x.grade(attempt, "c", "I said that", at=1)[0] == 0
    assert status(x, idea)[0] == "rejected" and x.b.sql("SELECT status FROM misconception") == [("rejected",)]


def test_open_ideas_are_due_and_planned(x):
    idea = add(x, error(x))
    second = add(x, error(x, at=1), at=1, statement="A pool has no limit")
    d = x("due", at=2)["due"]
    assert [(k["kind"], k["misconception"]["misconception_id"], k["misconception"]["needs"]) for k in d] == [("misconception", idea, "test")]  # one for each skill
    p = x("plan", "--minutes", "30", at=2)
    assert [(k["kind"], k["mode"], k["minutes"]) for k in p["choices"]][0] == ("misconception", "drill", 5) and "a wrong idea is suspected" in p["choices"][0]["why"]
    ask(x, second, response="timeout=300", at=3)
    d = x("due", at=4)["due"]
    assert [k["misconception"]["misconception_id"] for k in d if k["misconception"]] == [second]  # the sure one first
    p = x("plan", "--minutes", "30", at=4)["choices"][0]
    assert (p["mode"], p["minutes"], p["misconception"]["needs"]) == ("socratic", 10, "correction")
    s = x.session("socratic", at=4)
    x("taught", x.k, "--session", s, "--method", "contrast", "--reason", "no limit", at=5)
    assert [m["misconception_id"] for m in x("session", "resume", s, at=5)["misconceptions"]] == [second, idea]
    late = x("due", at=5)
    assert late["due"] == [] and late["next_due_at"] and x("due", at=40)["due"][0]["misconception"]["needs"] == "check"
    text = x.person("misconception", "list", at=6)[1]
    assert IDEA["statement"] in text and "suspected: the answer on" in text and WRONG in text and "needs a correct answer on another day" in text
    other = x("competency", "add", "Explain when a cache entry ends", at=40)["competency_id"]
    x.answer(x.item(competency_id=other, at=40), s2 := x.session(at=40), at=40)
    assert x("session", "resume", s2, at=40)["misconceptions"] == []  # only for the skills of the session
    x("competency", "retire", x.k, at=41)
    assert x("due", at=42)["due"] == []


def test_a_failed_check_and_an_idea_are_one_piece_of_work(x):
    x.judged(x.item("apply", criteria=RUBRIC), x.session())
    late = 8 * DAY
    add(x, error(x, at=late, purpose="delayed"), at=late)
    d = x("due", at=late + 1)["due"]
    assert [(k["kind"], k["misconception"]["needs"]) for k in d] == [("forgotten", "test")]


def test_e2e_43_errors_stay_out_of_search_and_the_vault(x):
    add(x, error(x))
    assert x.b("search", "timeout limits the total time")["wiki"] == [] and x.b.git("status", "--porcelain") == ""
