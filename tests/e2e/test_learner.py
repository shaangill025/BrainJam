"""Skills, questions, answers and levels (E2E-30, 38). The clock is moved for each command; nothing else is replaced."""
import json
import os
import pty
import random
import sqlite3
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

import jsonschema
import pytest
from conftest import ROOT, codes

SCHEMA = json.loads((ROOT / "docs/schemas/contracts.schema.json").read_text())
CLOCK = str(Path(__file__).parent / "clock")
SAID = "It limits the time without network activity."


class Learner:
    """The steps of a tutor."""

    def __init__(self, brain):
        self.b, self.n, self.start = brain, 0, datetime.now(UTC).isoformat()
        self.k = self("competency", "add", "Set an HTTPX timeout")["competency_id"]

    def env(self, hour):
        return {"PYTHONPATH": os.pathsep.join(filter(None, [CLOCK, os.environ.get("PYTHONPATH")])), "TEST_HOURS": str(hour), "TEST_START": self.start}

    def __call__(self, *args, code=0, at=0):
        r = self.b("learner", *args, code=code, env=self.env(at))
        if code:
            return r["error"]["code"].removeprefix("BRAIN_E_")
        name = r["contract"].split("/")[0]
        jsonschema.validate(r, {"$ref": f"#/$defs/{name}", **SCHEMA})
        return r

    def file(self, contract, **values):
        self.n += 1
        message = {"contract": contract, **values}
        return self.b.file(f"m{self.n}.json", json.dumps(message))

    def item(self, form="apply", at=0, code=0, **more):
        if not {"key", "criteria"} & set(more):
            more["key"] = ["timeout=5"]
        r = self("item", "add", self.file("Item/1", **{"competency_id": self.k, "form": form, "prompt": "Set a timeout of five seconds.", **more}), at=at, code=code)
        return r if code else r["item_id"]

    def session(self, mode="exam", at=0):
        return self("session", "start", "--mode", mode, at=at)["session_id"]

    def answer(self, item, session=None, response="timeout=5", assistance="independent", purpose="check", at=0, code=0, ask=True, **more):
        if session and ask:
            self("ask", item, "--session", session, at=at)
        x = {"item_id": item, "response": response, "assistance": assistance, "purpose": purpose, **({"session_id": session} if session else {}), **more}
        return self("attempt", "add", self.file("Attempt/1", **x), at=at, code=code)

    def judged(self, item, session, met=True, **more):
        return self.answer(item, session, SAID, criteria=[{"id": "a", "met": met, **({"learner_quote": SAID} if met else {})}], **more)

    def grade(self, attempt, *typed, at=0):
        return self.person("grade", attempt, typed=typed, at=at)

    def person(self, *args, typed=(), at=0):
        """A person at a terminal."""
        main, side = pty.openpty()
        p = subprocess.Popen([Path(sys.executable).parent / "brain", "learner", *args], stdin=side, stdout=side, stderr=side, env={**self.b.env, **self.env(at)}, start_new_session=True)
        os.close(side)
        os.write(main, "".join(f"{t}\n" for t in typed).encode() + b"\x04")  # then the end of the input, so a further question cannot wait
        limit = threading.Timer(20, p.kill)
        limit.start()
        out = b""
        try:
            while part := os.read(main, 4096):
                out += part
        except OSError:  # the program closed the terminal
            pass
        os.close(main)
        limit.cancel()
        return p.wait(timeout=20), out.decode()

    def level(self, at=5000):
        return self("status", self.k, at=at)["competencies"][0]


RUBRIC = [{"id": "a", "text": "Says that the limit is for inactivity"}]


@pytest.fixture
def learner(ready):
    return Learner(ready)


def history(x, steps, taught=(), mode="exam", observed=True, change=None):
    """One step is (hour, form, outcome, assistance, grader, error kind). The grader is a key, a model or a person."""
    todo = sorted([(h, 0, None) for h in taught] + [(s[0], 1, s) for s in steps] + ([(change, 0, "change")] if change is not None else []), key=lambda t: t[:2])
    attempts = []
    for hour, _, s in todo:
        if s is None:
            x("taught", x.k, "--method", "explanation", "--reason", "a gap", at=hour)
        elif s == "change":  # a later command makes these rows
            c = sqlite3.connect(x.b.data / "state.sqlite")
            with c:
                c.execute("INSERT INTO reassessment(reassessment_id,competency_id,reason,urgency,created_at) SELECT 'rea-1',?,'external_change','now',max(at) || '' FROM attempt", (x.k,))
            c.close()
        else:
            hour, form, outcome, assistance, grader, *kind = s
            good, session = outcome == "correct", x.session(mode, at=hour) if mode else None
            more = {"assistance": assistance, "at": hour + 0.01, "ask": observed, "purpose": "reassessment" if change is not None and hour >= change else "check"}
            if kind and kind[0] != "slip":
                more["error_kind"] = kind[0]
            if grader == "key":
                r = x.answer(x.item(form, at=hour), session, "timeout=5" if good else "timeout=0", **more)
            else:
                r = x.judged(x.item(form, criteria=RUBRIC, at=hour), session, good, **more)
            key = r["attempt"]["attempt_id"]
            if grader == "human" or kind == ["slip"]:
                assert x.grade(key, "c" if good else "s", "my reason", at=hour + 0.02)[0] == 0
            attempts.append(key)
    return attempts


I, C, W = "independent", "correct", "incorrect"
FOUR = [(30, "apply", C, I, "key"), (60, "explain", C, I, "llm")]
WRONG = (90, "debug", W, I, "key", "misconception")
HISTORIES = {
    "no answers": ([], {}, None),
    "only multiple choice": ([(24 * i, "mcq", C, I, "key") for i in range(5)], {}, 1),
    "hinted practical tasks on many days": ([(24 * i, "apply", C, "hinted", "key") for i in range(4)], {}, 3),
    "correct code from an AI": ([(24 * i, "apply", C, "ai_produced", "key") for i in range(3)], {}, 1),
    "two successes on one day": ([(1, "apply", C, I, "key"), (2, "explain", C, I, "llm")], {}, 3),
    "two dates, one night in UTC": ([(14.9, "apply", C, I, "key"), (15.2, "explain", C, I, "llm")], {}, 3),
    "always just after teaching": ([(1, "apply", C, I, "key"), (25, "explain", C, I, "llm")], {"taught": (0, 24)}, 3),
    "teaching that nobody recorded": ([(1, "apply", C, I, "key"), (25, "explain", C, I, "llm")], {"mode": "socratic"}, 3),
    "no session": (FOUR, {"mode": None}, 3),
    "two days, delayed, checked by a key": (FOUR, {"taught": (0,)}, 4),
    "judged only by a model": ([(30, "apply", C, I, "llm"), (60, "explain", C, I, "llm")], {"taught": (0,)}, 3),
    "confirmed by a person": ([(30, "apply", C, I, "human"), (60, "explain", C, I, "llm")], {"taught": (0,)}, 4),
    "then a wrong answer": ([*FOUR, WRONG], {}, 3),
    "then multiple choice": ([*FOUR, WRONG, (120, "mcq", C, I, "key")], {}, 3),
    "then a practical task": ([*FOUR, WRONG, (120, "debug", C, I, "key")], {}, 4),
    "then a slip": ([*FOUR, (90, "debug", W, I, "key", "slip")], {}, 4),
    "an old answer to a changed rule": ([*FOUR, (90, "apply", W, I, "key", "gap")], {"change": 80}, 4),
    "questions that brain did not ask": ([(24 * i, "apply", C, I, "key") for i in range(4)], {"observed": False}, 3),
    "teaching others just after teaching": ([(30, "apply", C, I, "key"), (201, "teach", C, I, "human"), (202, "transfer", C, I, "key")], {"taught": (0, 200)}, 4),
    "teaching others a week later": ([(200, "apply", C, I, "key"), (230, "teach", C, I, "human"), (260, "transfer", C, I, "key")], {"taught": (0,)}, 5),
}


@pytest.mark.parametrize("name", HISTORIES)
def test_e2e_38_levels_follow_from_the_history(learner, name):
    steps, options, expected = HISTORIES[name]
    history(learner, steps, **options)
    x = learner.level()
    assert x["demonstrated_level"] == expected, x
    assert x["because"] and bool(x["missing"]) == (expected != 5)
    levels = learner("show", learner.k)["levels"]
    assert [e["level"] for e in levels][-1:] == ([expected] if expected is not None else []) and all(e["policy_version"] == "p1" and e["because"] for e in levels)
    assert x["highest_level"] == max((e["level"] for e in levels), default=None)
    if name.startswith("then"):
        assert x["highest_level"] == 4
    assert learner.b("doctor")["findings"] == []


@pytest.mark.parametrize("seed", range(4))
def test_e2e_38_help_never_gives_level_4(learner, seed):
    r = random.Random(seed)
    steps = [(r.randrange(2000), r.choice(["mcq", "recall", "explain", "apply", "debug", "teach", "transfer"]), C, r.choice(["open_book", "hinted", "guided", "ai_produced"]), "key") for _ in range(8)]
    history(learner, steps)
    assert learner.level()["highest_level"] <= 3


def test_e2e_30_own_work_and_work_with_an_ai(learner):
    x = learner
    s = x.session()
    q = x.item()
    r = x.answer(q, s, assistance="ai_produced")
    assert r["competencies"][0]["because"] == ["only work of an AI"]
    assert r["competencies"][0]["demonstrated_level"] == 1 and r["competencies"][0]["independent_evidence_n"] == 0
    r = x.answer(q, s, assistance="independent", at=1)
    assert r["attempt"] == {**r["attempt"], "outcome": "correct", "grader": "key", "assistance_basis": "observed"} and r["competencies"][0]["demonstrated_level"] == 3
    # an answer counts as observed once for each time that brain gave out the question
    assert x.answer(q, s, ask=False)["attempt"]["assistance_basis"] == "self_report"
    assert x.answer(q)["attempt"]["assistance_basis"] == "self_report"
    y = x("show", x.k)
    assert [a["assistance"] for a in y["attempts"]].count("ai_produced") == 1 and len(y["attempts"]) == 4
    # help between the question and the answer
    x("ask", q, "--session", s, at=2)
    x("taught", x.k, "--session", s, "--method", "hint", "--reason", "stuck", at=2.1)
    assert x.answer(q, s, ask=False, at=2.2, code=4) == "NOT_INDEPENDENT"
    assert x.answer(q, s, ask=False, at=2.2, assistance="guided")["attempt"]["assistance_basis"] == "observed"
    x("session", "end", s, at=3)
    assert x("ask", q, "--session", s, code=4) == x("session", "end", s, code=4) == "SESSION_ENDED"


def test_a_tutor_cannot_set_the_result(learner):
    x, s = learner, None
    s = x.session()
    q = x.item(criteria=[{"id": "a", "text": "Inactivity"}, {"id": "b", "text": "Not the total", "required": True}, {"id": "c", "text": "Names a value", "required": False}])
    for field in ({"grader": "human"}, {"assistance_basis": "observed"}, {"outcome": "correct"}, {"level": 5}):
        assert x.answer(q, s, code=1, **field) == "SET_BY_BRAIN"
    yes = lambda k, quote="limits  the\ntime": {"id": k, "met": True, "learner_quote": quote}
    no = lambda k, met=False: {"id": k, "met": met}
    outcome = lambda *criteria: x.answer(q, s, SAID, criteria=list(criteria))["attempt"]["outcome"]
    assert outcome(yes("a"), yes("b"), no("c")) == "correct"
    assert outcome(yes("a"), no("b"), no("c")) == outcome(no("a"), no("b"), yes("c")) == "partial"
    assert outcome(no("a"), no("b"), no("c")) == "incorrect"
    assert outcome(yes("a"), no("b", None), no("c")) == "void" and outcome(yes("a"), yes("b"), no("c", None)) == "correct"
    refused = lambda code, *criteria: x.answer(q, s, SAID, criteria=list(criteria), code=code)
    assert refused(2, yes("a", "the total time"), yes("b"), no("c")) == refused(2, no("a", True), yes("b"), no("c")) == "QUOTE_NOT_IN_ANSWER"
    assert refused(1, yes("a"), yes("b")) == refused(1, yes("a"), yes("a"), no("c")) == refused(1, yes("a"), yes("b"), {"id": "c"}) == refused(1, yes("a"), yes("b"), no("c", 1)) == "LEARNER_INPUT"
    key = x.item()
    assert x.answer(key, s, criteria=[yes("a")], code=1) == "LEARNER_INPUT"
    assert "timeout=5" not in json.dumps(x("ask", key, "--session", s))  # the key is not shown
    assert x.answer(key, s, "x", error_kind="slip", code=4) == "NOT_A_SLIP"
    x.answer(key, s, " timeout=5 \n")
    assert x.answer(key, s, "Timeout=5", error_kind="slip")["attempt"]["outcome"] == "incorrect"  # case counts
    x.answer(key, s, learner_confidence=20)
    assert [a["error_kind"] for a in x("show", x.k)["attempts"]][-2:] == ["slip", "guess"]
    n = x.b.sql("SELECT count(*) FROM attempt")
    for wrong in ({"learner_confidence": 101}, {"seconds": -1}, {"assistance": "alone"}, {"purpose": "x"}, {"note": "x"}, {"seconds": True}):
        assert x.answer(key, s, code=1, **wrong) == "LEARNER_INPUT"
    assert x.b.sql("SELECT count(*) FROM attempt") == n


def test_only_a_person_grades(learner):
    x = learner
    s = x.session()
    key = x.judged(x.item(criteria=RUBRIC), s)["attempt"]["attempt_id"]
    assert x("grade", key, code=4) == "NEEDS_A_PERSON"
    code, text = x.grade(key, "", at=1)
    assert code == 4 and SAID in text and "Says that the limit is for inactivity" in text and x("show", x.k)["attempts"][0]["grades"] == []
    code, text = x.grade(key, "v", "The question has two answers", at=1)
    assert code == 0 and "not assessed" in text
    now = x.level()
    assert (now["demonstrated_level"], now["highest_level"], now["independent_evidence_n"]) == (None, 3, 0)
    x.grade(key, "c", "", at=2)
    a = x("show", x.k)["attempts"][0]
    assert (a["outcome"], a["final_outcome"], [(g["outcome"], g["basis"], g["reason"]) for g in a["grades"]]) == ("correct", "correct", [("void", "human", "The question has two answers"), ("correct", "human", "judged by the user")])
    assert x.level()["demonstrated_level"] == 3


def test_text_for_a_person(learner):
    x, s = learner, learner.session()
    say = lambda *args: subprocess.run([Path(sys.executable).parent / "brain", "learner", *args], capture_output=True, text=True, env={**x.b.env, **x.env(1)}, check=True).stdout
    assert "not assessed" in say("status")
    q = x.item(criteria=RUBRIC)
    assert say("ask", q, "--session", s) == "Set a timeout of five seconds.\n"  # the criteria would give the answer away
    x("taught", x.k, "--session", s, "--method", "contrast", "--reason", "a mix-up")
    x.judged(q, s, at=2)
    text = say("show", x.k)
    assert "level 3 of 5, goal 4" in text and "next level needs: " in text and SAID in text and "taught: contrast (a mix-up)" in text
    assert "socratic" not in say("session", "resume") and "Next: " in say("session", "resume")
    x("competency", "retire", x.k)
    assert "retired" in say("show", x.k) and say("status") == "No skills yet\n"


def test_e2e_12_another_agent_continues(learner):
    x = learner
    assert x("session", "resume", code=1) == "SESSION_UNKNOWN"
    s = x.session("socratic")
    r = x("session", "resume")
    assert (r["session_id"], r["competencies"], r["waiting_item_id"], r["next_focus"]) == (s, [], None, "Choose the first skill")
    other = x("competency", "add", "Not in this session")["competency_id"]
    done, new = x.item(), x.file("Item/1", competency_id=x.k, form="explain", prompt="What does it limit?", criteria=RUBRIC)
    x.answer(done, s, "timeout=0", error_kind="gap", at=1)
    x("taught", x.k, "--session", s, "--method", "contrast", "--reason", "a mix-up", at=1.1)
    q = x("ask", "--new", new, "--session", s, at=1.2)
    assert q["prompt"] == "What does it limit?" and q["criteria"] == [{**RUBRIC[0], "required": True}]
    r = x("session", "resume", s)  # the first agent stopped here
    assert r["waiting_item_id"] == q["item_id"] and q["item_id"] in r["next_focus"] and r["asked_item_ids"] == sorted([done, q["item_id"]])
    assert [(a["item_id"], a["outcome"], a["error_kind"]) for a in r["last_attempts"]] == [(done, "incorrect", "gap")] and [t["reason"] for t in r["taught"]] == ["a mix-up"]
    assert [c["competency_id"] for c in r["competencies"]] == [x.k] and other not in json.dumps(r)
    assert x("ask", q["item_id"], "--session", s, at=2)["criteria"] == q["criteria"]
    assert x.judged(q["item_id"], s, at=2.1, ask=False)["attempt"]["assistance_basis"] == "observed"
    r = x("session", "resume")
    assert r["waiting_item_id"] is None and r["next_focus"].startswith(x.k) and len(r["last_attempts"]) == 2
    n = x.b.sql("SELECT count(*) FROM item")
    x("session", "end", s)
    assert x("ask", "--new", new, "--session", s, code=4) == x("session", "resume", s, code=4) == "SESSION_ENDED"
    assert x("ask", "--session", s, code=1) == x("ask", done, "--new", new, "--session", s, code=1) == "USAGE"
    assert x.b.sql("SELECT count(*) FROM item") == n  # a refused question is not stored


def test_records_cannot_change(learner):
    history(learner, FOUR)
    before = learner("show", learner.k)
    c = sqlite3.connect(learner.b.data / "state.sqlite")
    c.execute("PRAGMA recursive_triggers=ON")
    for command in ("UPDATE attempt SET response='x'", "UPDATE attempt SET assistance='independent'", "DELETE FROM attempt", "INSERT OR REPLACE INTO attempt SELECT * FROM attempt", "UPDATE mastery_event SET level=5", "DELETE FROM mastery_event"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            c.execute(command)
    c.rollback()
    c.execute("INSERT INTO mastery_event VALUES(?,'2030-01-01T00:00:00.000000Z',5,'p1','[]')", (learner.k,))
    c.commit()
    c.close()
    assert learner.level()["demonstrated_level"] == 4  # a level without evidence is not shown
    assert codes(learner.b("doctor")) == {"LEVEL_DIFFERS"}
    learner.b("doctor", "--repair", env=learner.env(40000))
    assert learner.b("doctor")["findings"] == [] and learner("show", learner.k)["attempts"] == before["attempts"]


def test_skills_and_questions(learner):
    x = learner
    page = "---\nid: pg-aaaaaaaa\ntype: concept\ntitle: T\nsummary: One line\ndomain: net\nstatus: active\nupdated: 2026-12-24\n---\n# T\n\n- Use a timeout. [class:: judgment] ^clm-aaaaaaaa\n"
    (x.b.vault / "wiki/concepts/t.md").write_text(page)
    x.b.git("add", "-A")
    x.b.git("commit", "-qm", "my page", "--no-verify")
    k = x("competency", "add", "Explain what a timeout limits", "--requires", "clm-aaaaaaaa", "--after", x.k, "--target", "5")["competency_id"]
    y = x("show", k)
    assert y["claims"] == [{"claim_id": "clm-aaaaaaaa", "role": "required"}] and y["prerequisites"] == [x.k] and y["status"]["target_level"] == 5
    assert (y["status"]["demonstrated_level"], y["status"]["currency"]) == (None, "never_assessed")
    assert x.item(claims=["clm-aaaaaaaa"], key=["x"]).startswith("itm-") and x.item(claims=["clm-zzzzzzzz"], key=["x"], code=1) == "CLAIM_UNKNOWN"
    assert x("competency", "add", "explain WHAT a timeout limits", code=4) == "COMPETENCY_EXISTS"
    n = x.b.sql("SELECT count(*) FROM competency")
    assert x("competency", "add", "Another", "--requires", "clm-zzzzzzzz", code=1) == "CLAIM_UNKNOWN" and x("competency", "add", "Another", "--after", "cmp-no", code=1) == "COMPETENCY_UNKNOWN"
    assert x("competency", "add", " ", code=1) == "LEARNER_INPUT" and x.b.sql("SELECT count(*) FROM competency") == n  # nothing is half stored
    for wrong in ({"key": ["a"], "criteria": RUBRIC}, {"key": []}, {"key": [" "]}, {"key": "a"}, {"criteria": [{"id": "a"}]}, {"criteria": RUBRIC * 2}, {"criteria": [{**RUBRIC[0], "required": False}]}, {"key": ["a"], "level": 5}, {"key": ["a"], "prompt": ""}):
        assert x.item(code=1, **wrong) in ("LEARNER_INPUT", "SET_BY_BRAIN"), wrong
    assert x.item("mcq", criteria=RUBRIC, code=1) == "LEARNER_INPUT"
    assert x.answer(x.item("mcq", key=["b"]), x.session(), "B")["attempt"]["outcome"] == "correct"
    assert x("item", "add", x.b.file("bad.json", "{"), code=1) == "LEARNER_INPUT"
    x("competency", "retire", x.k)
    assert [c["competency_id"] for c in x("status")["competencies"]] == [k] and x("show", x.k)["active"] is False and len(x("show", x.k)["attempts"]) == 1
    assert x.b("doctor")["findings"] == [] and x.b.git("status", "--porcelain") == ""  # nothing about the learner is in the vault
