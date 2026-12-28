"""A fair comparison of two ways to learn (E2E-45). The learner is simulated, and the clock is moved for each command."""
import json
import sqlite3

import jsonschema
import pytest
from test_dashboards import set_
from test_export import out, system, tables
from test_learner import SCHEMA, Learner

DAY = 24
TWO = [{"id": "what", "text": "Says what changed"}, {"id": "why", "text": "Says the reason"}]
FULL, HALF = "The default is ten seconds now, because thirty was too long.", "The default is ten seconds now."
METHODS = [{"id": "difference", "how": "Teach only what changed"}, {"id": "full-review", "how": "Teach the full topic again"}]


class Trial(Learner):
    def create(self, code=0, **more):
        return self("trial", "create", self.file("Trial/1", **{"question": "Is the difference sufficient?", "methods": METHODS, "questions": 1, **more}), code=code)

    def skills(self, n):
        """Skills without a command for each: they are only names here."""
        keys = [f"cmp-{chr(97 + i // 26)}{chr(97 + i % 26)}aaaaaa" for i in range(n)]
        for k in keys:
            set_(self.b, "INSERT INTO competency(competency_id,statement,created_at) VALUES(?,?,'2026-01-01T00:00:00.000000Z')", k, f"Skill {k}")
        return keys

    def pair(self, a, b, code=0, at=0):
        r = self("trial", "pair", a, b, "--why", "Both are one default value", code=code, at=at)
        return r if code else {s["competency_id"]: s["method"] for s in r["pairs"][-1]["skills"]}

    def lesson(self, k, method, at, code=0, *more, minutes=10):
        return self("taught", k, "--method", method, "--reason", "it changed", *(("--minutes", str(minutes)) if minutes else ()), *more, at=at, code=code)

    def reply(self, k, response, at, mode="exam", item=None, met=None, **more):
        day = (mode, int(at // DAY))
        self.sessions = getattr(self, "sessions", {})
        session = self.sessions.setdefault(day, None) or self.session(mode, at=at)
        self.sessions[day] = session
        if item:
            self("ask", item, "--session", session, at=at)
        else:
            new = self.file("Item/1", competency_id=k, form="explain", criteria=TWO, prompt="What is the default time limit now, and why?")
            item = self("ask", "--new", new, "--session", session, at=at)["item_id"]
        said = {"what": True, "why": response == FULL} if met is None else met
        return self.answer(item, session, response, at=at + 0.01, ask=False, criteria=[{"id": c, "met": m, **({"learner_quote": response} if m else {})} for c, m in said.items()], **more)["attempt"]["attempt_id"]

    def step(self, k, at):
        t = self("status", k, at=at)["competencies"][0]["trial"]
        return t and (t["step"], t["asked"])

    def blind(self, at, code=0, change=lambda g: g):
        """A second reader: it has only the task."""
        task = self("trial", "grade", at=at)
        grades = [{"code": x["code"], "criteria": [{"id": "what", "met": True, "learner_quote": "ten seconds"}, {"id": "why", "met": "because" in x["response"], **({"learner_quote": "because"} if "because" in x["response"] else {})}]} for x in task["answers"]]
        return task, self("trial", "grade", self.file("BlindGrades/1", grader_model="reader", grades=change(grades)), at=at, code=code)


@pytest.fixture
def t(ready):
    return Trial(ready)


def test_e2e_45_a_matched_trial(t):
    """Six pairs. After the lesson about the difference, this learner knows the reason; after the full review only the fact."""
    view = t.create()
    assert (view["planned_pairs"], view["days"], view["pairs"], view["complete"]) == (6, 7, [], False)
    keys, method = t.skills(12), {}
    for i in range(0, 12, 2):
        method |= t.pair(keys[i], keys[i + 1])
    assert all({method[keys[i]], method[keys[i + 1]]} == {"difference", "full-review"} for i in range(0, 12, 2))
    first = t("status", keys[0])["competencies"][0]["trial"]
    assert (first["step"], first["method"], first["how"]) == ("lesson", method[keys[0]], next(m["how"] for m in METHODS if m["id"] == method[keys[0]]))
    for k in keys:
        t.lesson(k, method[k], 1, minutes=5 if method[k] == "difference" else 20)
    wrong = {keys[0]: {"what": True, "why": method[keys[0]] != "difference"}}  # the tutor judges one answer the wrong way round, and the blind reader does not
    answers = {k: t.reply(k, FULL if method[k] == "difference" else HALF, 8 * DAY, met=wrong.get(k)) for k in keys}
    view = t("trial", "show", at=9 * DAY)
    assert (view["tested_pairs"], view["to_grade"], view["complete"]) == (6, 12, True) and "score" not in json.dumps(view)
    assert t("trial", "result", at=9 * DAY, code=4) == "TRIAL_OPEN"
    t("trial", "close", at=9 * DAY)
    assert t("trial", "result", at=9 * DAY, code=4) == "TRIAL_NOT_GRADED"
    level = t("status", keys[0], at=9 * DAY)
    task, stored = t.blind(9 * DAY)
    # the grader sees the question, the points and the answer, and nothing that shows the method
    assert stored["stored"] == 12 and task["later"] == 0 and all(set(x) == {"code", "prompt", "criteria", "response"} for x in task["answers"])
    text = json.dumps(task)
    assert not [w for w in (*keys, *answers.values(), "difference", "full-review", "pair", "ses-", "itm-", "tri-", "2026") if w in text]
    assert [x["code"] for x in task["answers"]] == sorted(x["code"] for x in task["answers"])
    assert t("status", keys[0], at=9 * DAY) == level  # a blind grade changes no level
    r = t("trial", "result", at=9 * DAY)
    assert (r["complete"], r["mean_difference"], r["chance"], r["left_out"]) == (True, 0.5, 0.0312, []) and r["reading"].startswith("`difference` was better in this trial")
    for p in r["pairs"]:
        a, b = p["skills"]
        assert (p["difference"], a["method"], a["score"], a["minutes"], a["lessons"], b["method"], b["score"], b["minutes"]) == (0.5, "difference", 1, 5, 1, "full-review", 0.5, 20)
        assert (a["answers"][0]["attempt_id"], a["answers"][0]["graded_by"], a["days_until_test"]) == (answers[a["competency_id"]], "reader", 8.0)
    assert "mean difference +0.50" in t.person("trial", "result", at=9 * DAY)[1]
    assert t.create(question="A second one")["trial_id"] != r["trial_id"]


def test_the_assignment_is_random_and_fixed(t):
    for bad in ({"pairs": 5}, {"pairs": 21}, {"questions": 0}, {"days": 0}, {"methods": METHODS[:1]}, {"methods": [METHODS[0]] * 2}, {"methods": [{"id": "A b", "how": "x"}, METHODS[1]]}, {"seed": 1}):
        assert t.create(code=1, **bad) == "LEARNER_INPUT"
    assert t("trial", "show", code=1) == "TRIAL_UNKNOWN"
    keys = t.skills(44)
    assert t.pair(*keys[:2], code=4) == "TRIAL_UNKNOWN"
    t.create(pairs=20)
    assert t.create(code=4) == "TRIAL_OPEN"
    set_(t.b, "INSERT INTO competency_prereq VALUES(?,?)", keys[42], keys[43])
    set_(t.b, "UPDATE competency SET active=0 WHERE competency_id=?", keys[41])
    t.answer(t.item(), t.session())  # the skill of the fixture has a level now
    assert t.pair(keys[0], keys[0], code=1) == "LEARNER_INPUT" and t.pair(keys[0], keys[41], code=1) == "LEARNER_INPUT"
    assert t.pair(keys[43], keys[42], code=4) == "PAIR_NOT_EQUAL" and t.pair(keys[0], t.k, code=4) == "PAIR_NOT_EQUAL"
    given = [t.pair(keys[i], keys[i + 1])[keys[i]] for i in range(0, 40, 2)]
    assert set(given) == {"difference", "full-review"}  # by chance alone, this fails once in 500,000 runs
    assert t.pair(keys[40], keys[42], code=4) == "TRIAL_FULL"
    for sql in ("UPDATE trial_skill SET method='difference'", "DELETE FROM trial_skill", "UPDATE trial SET design_json='{}'", "DELETE FROM trial"):
        with pytest.raises(sqlite3.IntegrityError):
            set_(t.b, sql)


def test_what_counts_as_the_test(t):
    a, b, c, d = t.skills(4)
    t.create(questions=2)
    method = t.pair(a, b)
    other = next(m["id"] for m in METHODS if m["id"] != method[a])
    assert t.pair(a, c, code=4) == "TRIAL_SKILL_USED"
    old = t.item("explain", competency_id=a, criteria=TWO)
    t.reply(a, HALF, 0.5, item=old)  # before the lesson
    assert t.lesson(a, other, 1, 4) == "TRIAL_METHOD" and t.lesson(a, method[a], 1, 4, minutes=None) == "TRIAL_MINUTES"
    assert t.lesson(a, method[a], 1, 1, "--outside-trial") == "USAGE" and t.lesson(c, "contrast", 1, 1, "--outside-trial") == "USAGE"
    t.lesson(a, method[a], 1)
    t.lesson(c, "contrast", 1, minutes=None)  # a skill outside the trial is as before
    assert t.step(a, 2) == ("wait", 0)
    t.reply(a, FULL, 3 * DAY)  # too early
    t.lesson(a, method[a], 4 * DAY)  # a second lesson starts the days again
    assert t.step(a, 8 * DAY) == ("wait", 0) and a not in {x["competency_id"] for x in t("plan", "--minutes", "240", at=8 * DAY)["choices"]}
    assert a not in {x["competency_id"] for x in t("due", at=10 * DAY)["due"]}  # its normal check is due, but the answer would be practice
    t.reply(a, FULL, 11 * DAY, item=old)  # a question that was answered before
    t.reply(a, FULL, 11 * DAY, mode="drill")
    t.reply(a, FULL, 11 * DAY, assistance="hinted")
    assert t.step(a, 11.2 * DAY) == ("test", 0)
    now = [x for x in t("due", at=11.2 * DAY)["due"] if x["competency_id"] == a]
    assert [x["kind"] for x in now] == ["trial_test"] and "2 new questions" in now[0]["why"]
    assert {(x["kind"], x["mode"]) for x in t("plan", "--minutes", "30", at=11.2 * DAY)["choices"] if x["competency_id"] == a} == {("trial_test", "exam")}
    one = t.reply(a, HALF, 11.3 * DAY)
    assert t.step(a, 11.4 * DAY) == ("test", 1) and t.lesson(a, method[a], 11.4 * DAY, 4) == "TRIAL_TEST_OPEN"
    two = t.reply(a, FULL, 11.5 * DAY)
    assert t.step(a, 11.6 * DAY) is None
    t.lesson(a, "contrast", 11.6 * DAY, minutes=None)  # after its test, the skill is free
    t.reply(a, FULL, 12 * DAY)
    # nobody can grade or see a score before the other skill of the pair has its test
    task, _ = t.blind(12 * DAY, 1)
    assert (task["answers"], task["later"]) == ([], 2) and t("trial", "close", at=12 * DAY, code=4) == "NEEDS_A_PERSON"
    # the user wants another lesson in the middle of the test of `b`: the pair does not count, and a new pair takes its place
    t.lesson(b, method[b], 12 * DAY)
    t.reply(b, FULL, 20 * DAY)
    t.lesson(b, method[b], 20.1 * DAY, 0, "--outside-trial")
    p, = t("trial", "show", at=21 * DAY)["pairs"]
    assert p["state"] == "broken" and [s["broken"] for s in p["skills"] if s["competency_id"] == b][0].endswith("came in the middle of the test")
    more = t.pair(c, d, at=21 * DAY)
    for k in (c, d):
        t.lesson(k, more[k], 22 * DAY)
        for hour in (0, 1):
            t.reply(k, HALF, 30 * DAY + hour)
    assert t.person("trial", "close", at=31 * DAY)[0] != 0  # it needs a reason
    assert t.person("trial", "close", "--reason", "no time", at=31 * DAY)[0] == 0
    t.blind(31 * DAY)
    r = t("trial", "result", at=31 * DAY)
    assert (r["complete"], r["close_reason"], r["mean_difference"], r["chance"]) == (False, "no time", 0, 1) and [x["pair"] for x in r["pairs"]] == [2] and [x["pair"] for x in r["left_out"]] == [1]
    assert r["reading"].startswith("The trial was ended early with 1 pairs") and "does not show that one method is better" in r["reading"]
    assert {one, two} & {a["attempt_id"] for p in r["pairs"] for s in p["skills"] for a in s["answers"]} == set()


def test_blind_grades_and_the_records_in_an_export(t, tmp_path_factory):
    a, b, c, d = t.skills(4)
    t.create(questions=2)
    method = t.pair(a, b)
    running = t.pair(c, d)
    t.lesson(c, running[c], 1)
    for k in (a, b):
        t.lesson(k, method[k], 1)
        t.reply(k, HALF, 8 * DAY)
        t.answer(t.item(competency_id=k, at=8 * DAY), t.session(at=8 * DAY), "timeout=5" if k == a else "timeout=6", at=8.1 * DAY)  # brain compares a key itself
    again = lambda: {x["code"] for x in t("trial", "grade", at=9 * DAY)["answers"]}
    codes = again()
    assert len(codes) == 2 and again() == codes  # the same codes until they have a grade
    null = lambda g: [{**x, "criteria": [{**k, "met": None} for k in x["criteria"]]} for x in g]
    false_quote = lambda g: [{**x, "criteria": [{"id": k["id"], "met": True, "learner_quote": "words that nobody said"} for k in x["criteria"]]} for x in g]
    for change, code, name in ((null, 1, "LEARNER_INPUT"), (false_quote, 2, "QUOTE_NOT_IN_ANSWER"), (lambda g: g * 2, 1, "LEARNER_INPUT"), (lambda g: [*g, {**g[0], "code": "abc"}], 4, "GRADE_UNKNOWN"),
                               (lambda g: [{**x, "criteria": x["criteria"][:1]} for x in g], 1, "LEARNER_INPUT")):
        assert t.blind(9 * DAY, code, change)[1] == name and again() == codes  # all grades or none
    t.blind(9 * DAY)
    assert again() == set()
    old = t.file("BlindGrades/1", grader_model="reader", grades=[{"code": min(codes), "criteria": [{"id": "what", "met": False}, {"id": "why", "met": False}]}])
    assert t("trial", "grade", old, at=9 * DAY, code=4) == "GRADE_UNKNOWN"
    with pytest.raises(sqlite3.IntegrityError):
        set_(t.b, "UPDATE trial_grade SET criteria_json='[]'")
    # an export has the trial, and it continues in the new system
    x = system(tmp_path_factory.mktemp("new") / "x", t)
    folder = out(t, at=10 * DAY)
    x("import", folder, at=10 * DAY)
    assert tables(x) == tables(t) and x("trial", "show", at=10 * DAY) == t("trial", "show", at=10 * DAY)
    assert "## Trial: Is the difference sufficient?" in (folder / "summary.md").read_text()
    assert t.person("trial", "close", "--reason", "enough", at=11 * DAY)[0] == 0
    r = t("trial", "result", at=11 * DAY)
    scores = {s["competency_id"]: ([n["score"] for n in s["answers"]], [n["graded_by"] for n in s["answers"]]) for s in r["pairs"][0]["skills"]}
    assert scores == {a: ([0.5, 1], ["reader", "key"]), b: ([0.5, 0], ["reader", "key"])} and r["left_out"] == [{"pair": 2, "why": "the test is not complete"}]


def test_a_database_from_before_the_trial(ready):
    """Schema 5 had no trial. The records stay, and an export from that time can be read."""
    x = Trial(ready)
    x.answer(x.item(), x.session())
    folder, before = out(x, "old"), x("status", at=1)
    head, *rows = (folder / "learner.jsonl").read_text().split("\n")
    head = json.loads(head)
    head["counts"] = {k: n for k, n in head["counts"].items() if not k.startswith("trial")}
    (folder / "learner.jsonl").write_text("\n".join([json.dumps(head), *rows]))
    c = sqlite3.connect(ready.data / "state.sqlite")
    c.executescript("DROP TABLE trial_grade; DROP TABLE trial_skill; DROP TABLE trial; UPDATE meta SET value='5' WHERE key='schema_version';")
    c.close()
    assert x("status", code=4) == "SCHEMA_OLD"
    r = ready("migrate")
    assert (r["from"], r["to"]) == (5, 6) and r["backup"] and x("status", at=1) == before and ready("doctor")["ok"]
    jsonschema.validate(head, {"$ref": "#/$defs/LearnerExport", **SCHEMA})
    y = system(ready.tmp / "y", x)
    assert y("import", folder)["counts"]["attempt"] == 1
