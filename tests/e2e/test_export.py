"""All learning records out, and into a system without them (E2E-42, second part)."""
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess

import jsonschema
import pytest
import test_misconceptions as ideas
from conftest import ROOT, Brain
from test_candidates import B, C, lib  # noqa: F401
from test_learner import RUBRIC, SCHEMA, Learner
from test_recheck import NOW, climb, decide, probe, release

LATER = 2000  # the hour at which both systems are compared


class Same(Learner):
    """The commands of a tutor on another system, with the same clock."""

    def __init__(self, brain, first):
        self.b, self.n, self.start, self.k = brain, 0, first.start, first.k


def system(tmp, first, vault=None):
    """A new system, with an empty vault or a clone."""
    tmp.mkdir()
    b = Brain(tmp)
    if vault:
        subprocess.run(["git", "clone", "-q", vault, b.vault], check=True, env=b.env, capture_output=True)
        b("init", "--vault", b.vault, "--existing")
    else:
        b.init()
    return Same(b, first)


def tables(x):
    """Every learner table of the schema, so a new one cannot be forgotten."""
    sql = (ROOT / "docs/schemas/state.sql").read_text()
    names = re.findall(r"CREATE TABLE (\w+)", sql[sql.index("===== LEARNER"):sql.index("===== CURRENCY")]) + ["reassessment"]
    assert len(names) >= 14
    return {t: sorted(x.b.sql(f"SELECT * FROM {t}"), key=repr) for t in names}


def seen(x, *more):
    """What the system says about the learner."""
    skills = [k for k, in x.b.sql("SELECT competency_id FROM competency ORDER BY 1")]
    due = x("due", at=LATER)
    return {"due": {k: v for k, v in due.items() if k != "until"}, "plan": x("plan", "--minutes", "60", at=LATER), "status": x("status", at=LATER), "show": [x("show", k, at=LATER) for k in skills],
            "more": [x(*m, at=LATER) for m in more]}


def out(x, name="export", at=LATER, code=0):
    folder = x.b.tmp / name
    r = x("export", folder, at=at, code=code)
    return r if code else folder


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """The history is made once. Each test starts with an exact copy of it in the same place."""
    base = tmp_path_factory.mktemp("made")
    (base / "now").mkdir()
    b = Brain(base / "now")
    b.init()
    x = history(b)
    shutil.copytree(b.tmp, base / "saved", symlinks=True)
    return x, base


@pytest.fixture
def full(made):
    x, base = made
    shutil.rmtree(base / "now")
    shutil.copytree(base / "saved", base / "now", symlinks=True)
    return x


def history(ready):
    """Something in each kind of record: a new grade, a void one, a failed check, recall, ideas with a shared cause, a retired skill, an open session."""
    x = Learner(ready)
    second = x("competency", "add", "Explain a timeout", "--after", x.k, "--target", "5")["competency_id"]
    x("taught", x.k, "--method", "contrast", "--reason", "a mix-up", at=0)
    climb(x, x.k, [])
    s = x.session("socratic", at=61)
    x("taught", x.k, "--session", s, "--method", "worked example", "--reason", "Größe ≠ Zeit\u2028neu", at=61)
    first = x.judged(x.item("explain", criteria=RUBRIC, competency_id=second), s, at=62)["attempt"]["attempt_id"]
    x.grade(first, "i", "not what I said", at=63)
    x.grade(first, "c", "I read it again", at=64)
    voided = x.answer(x.item(), s, at=65)["attempt"]["attempt_id"]
    x.grade(voided, "v", "bad question", at=66)
    x.recall = x.item("recall", at=69)
    for at, answer in ((70, "timeout=5"), (100, "timeout=0")):
        x.answer(x.recall, s, answer, at=at, seconds=5, learner_confidence=95)
    x("ask", x.recall, "--session", s, "--no-lesson", at=130)
    x.answer(x.recall, s, "timeout=5\n```\n# not a heading", at=130, error_kind="gap", ask=False)
    x.answer(x.item(competency_id=second), x.session(at=300), "timeout=0", purpose="delayed", at=300)  # a failed check, open
    x.answer(x.item(), x.session(at=300), "timeout=0", purpose="delayed", at=300)  # another, closed by the next answer
    x.answer(x.item(), x.session(at=301), at=301)
    old = x("competency", "add", "Use an old tool")["competency_id"]
    x.answer(x.item(competency_id=old), None, assistance="hinted", at=5)
    x("competency", "retire", old)
    x("ask", x.item(), "--session", s, "--no-lesson", at=302)  # a question that waits for its answer
    a, b = ideas.add(x, ideas.error(x, at=310), at=310), ideas.add(x, ideas.error(x, second, at=310), at=310, statement="A cache entry ends after its total age")
    ideas.group(x, a, b, at=311)
    ideas.ask(x, a, response="timeout=300", at=312)  # confirmed
    ideas.ask(x, b, at=313)  # rejected
    x("due", at=320)
    x.s = s
    return x


def test_e2e_42_both_systems_say_the_same(full, tmp_path):
    before = tables(full)
    assert all(before[t] for t in before if t not in ("competency_claim", "item_claim") and not t.startswith("trial")), before  # test_trial.py exports a trial
    assert {m["status"] for m in full("misconception", "list", "--all")["misconceptions"]} == {"confirmed", "rejected", "suspected"}
    folder = out(full)
    y = system(tmp_path / "other", full)
    r = y("import", folder, at=LATER)
    assert (r["dropped_claims"], r["dropped_changes"], r["ended_questions"], r["schedules_changed"]) == ([], [], [], 0)
    more = ("session", "resume", full.s), ("misconception", "list", "--all")
    assert tables(y) == tables(full) == before and r["counts"] == {t: len(rows) for t, rows in before.items()}
    assert seen(y, *more) == seen(full, *more)
    assert tables(y) == before and y.b("doctor")["findings"] == []
    again = out(y)
    assert (again / "learner.jsonl").read_bytes().split(b"\n")[1:] == (folder / "learner.jsonl").read_bytes().split(b"\n")[1:]
    # both go on in the same way
    for x in (full, y):
        waiting = x("session", "resume", full.s, at=LATER)["waiting_item_id"]
        assert x.answer(waiting, full.s, at=LATER, ask=False)["attempt"]["assistance_basis"] == "observed"
    assert [v["because"] for v in y("status", at=LATER)["competencies"]] == [v["because"] for v in full("status", at=LATER)["competencies"]]
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        y.b.sql("UPDATE attempt SET response='x'")


def test_the_files_can_be_read_without_brain(full):
    folder = out(full)
    assert sorted(p.name for p in folder.iterdir()) == ["learner.jsonl", "summary.md"]
    assert folder.stat().st_mode & 0o77 == 0 and all(p.stat().st_mode & 0o77 == 0 for p in folder.iterdir())
    head, *lines = [json.loads(line) for line in (folder / "learner.jsonl").read_text().split("\n")[:-1]]
    jsonschema.validate(head, {"$ref": "#/$defs/LearnerExport", **SCHEMA})
    assert {t: sum(r["record"] == t for r in lines) for t in head["counts"]} == head["counts"]
    text = (folder / "summary.md").read_text()
    for part in ("| Set an HTTPX timeout |", "Use an old tool (retired)", "Accepted: timeout=5", "New grade", "not what I said", "taught with contrast: a mix-up", "new check, forgotten", "not observed by brain", "**Private:**", "## Wrong ideas", "Wrong because: Each new byte starts the limit again", "````text\ntimeout=5\n```\n# not a heading\n````"):
        assert part in text, part


def test_the_folder_of_an_export(full):
    x, tmp = full, full.b.tmp
    taken = tmp / "taken"
    taken.mkdir()
    (taken / "learner.jsonl").write_text("mine")
    (tmp / "link").symlink_to(tmp / "nowhere")
    assert out(x, "taken", code=4) == out(x, "taken/learner.jsonl", code=4) == out(x, "link", code=4) == "EXPORT_EXISTS"
    assert (taken / "learner.jsonl").read_text() == "mine" and out(x, "no/such", code=1) == "FOLDER_MISSING"
    assert out(x, "vault/personal/export", code=1) == "EXPORT_IN_VAULT" and x.b.git("status", "--porcelain") == ""
    (tmp / "empty").mkdir()
    assert (out(x, "empty") / "learner.jsonl").exists()
    # a Git repository is a risk only if it can send the file away
    repo = tmp / "repo"
    git = lambda *a: subprocess.run(["git", "-C", repo, *a], check=True, env=x.b.env, capture_output=True)
    repo.mkdir()
    git("init", "-q")
    warned = lambda name: [f["code"] for f in x("export", repo / name, at=LATER)["findings"]]
    assert warned("a") == []
    git("remote", "add", "origin", "https://example.org/x.git")
    assert warned("b") == ["EXPORT_IN_GIT"]
    (repo / ".gitignore").write_text("c/\n")
    assert warned("c") == []
    assert sorted(p.name for p in tmp.iterdir() if p.name.startswith(".")) == []  # no half export is left


def test_import_needs_a_system_without_records(full, tmp_path):
    folder = out(full)
    y = system(tmp_path / "other", full)
    y("session", "start", "--mode", "exam")
    before = tables(y)
    assert y("import", folder, code=4) == full("import", folder, code=4) == "LEARNER_NOT_EMPTY" and tables(y) == before


def change(table, number=0, **values):
    """Edit one record. A value `...` takes the field away."""
    def edit(head, rows):
        r = [r for r in rows if r["record"] == table][number]
        for k, v in values.items():
            if v is ...:
                del r[k]
            else:
                r[k] = v(r[k]) if callable(v) else v
    return edit


def without(table):
    def edit(head, rows):
        rows[:] = [r for r in rows if r["record"] != table]
        head["counts"][table] = 0
    return edit


def double(head, rows):
    rows.append(next(r for r in rows if r["record"] == "attempt"))
    head["counts"]["attempt"] += 1


BAD = {
    "an unknown field": change("attempt", note="x"),
    "an absent field": change("attempt", seconds=...),
    "an unknown table": change("attempt", record="project"),
    "an empty field": change("attempt", response=None),
    "a text for a number": change("attempt", item_version="1"),
    "true for a number": change("competency", active=True),
    "a very large number": change("attempt", seconds=2**70),
    "a broken character": change("attempt", response="\ud800"),
    "a word that the schema refuses": change("attempt", outcome="good"),
    "a time without a zone": change("attempt", at="2027-01-01T09:00:00"),
    "a time that does not exist": change("attempt", at="2027-02-31T09:00:00Z"),
    "an ID of another kind": change("session", session_id="att-1"),
    "two rows with one ID": double,
    "an answer without its question": without("item"),
    "answers without their session": without("session"),
    "a grade without its answer": change("grade_revision", attempt_id="att-0"),
    "a waiting question that is unknown": change("session", resume_json='{"asked": {"itm-0": "2027-01-01T09:00:00Z"}}'),
    "a session without a state": change("session", resume_json=None),
    "criteria of another question": change("attempt", criteria_json='[{"id": "z", "met": true}]'),
    "a question without a rubric": change("item", rubric="{}"),
    "a rubric with more": change("item", rubric=lambda r: json.dumps({**json.loads(r), "level": 5})),
    "a question about an unknown idea": change("item", rubric=lambda r: json.dumps({**json.loads(r), "misconceptions": [{"id": "mis-0", "predicts": "x"}]})),
    "a check closed by another skill": change("reassessment", satisfied_by=lambda _: "OTHER"),
    "a claim that the head does not name": change("item", record="item_claim"),
    "a claim that no record names": lambda head, rows: head["claims"].update({"clm-aaaaaaaa": "current"}),
    "wrong counts": lambda head, rows: head["counts"].update(attempt=1),
    "a head with more": lambda head, rows: head.update(level=5),
    "another format": lambda head, rows: head.update(contract="LearnerExport/2"),
    "an unknown shared cause": change("misconception", root_hypothesis="mis-0"),
    "an idea in an answer for another skill": lambda head, rows: change("misconception_occurrence", competency_id=next(r["competency_id"] for r in rows if r["record"] == "misconception_occurrence" and r["competency_id"] != next(q["competency_id"] for q in rows if q["record"] == "misconception_occurrence")))(head, rows),
    "an idea with another status": change("misconception", status="corrected"),
    "a level without answers": change("mastery_event", -1, level=5),
}


@pytest.mark.parametrize("part", range(3))  # three parts, so that they can run at the same time
def test_a_wrong_file_changes_nothing(full, tmp_path, part):
    good = (out(full) / "learner.jsonl").read_text()
    y = system(tmp_path / "other", full)
    empty = tables(y)

    def refused(text, name):
        code = y("import", y.b.file("bad.jsonl", text), code=2)
        assert tables(y) == empty, name
        return code

    for name, edit in list(BAD.items())[part::3]:
        head, *rows = [json.loads(line) for line in good.split("\n")[:-1]]
        edit(head, rows)
        for r in rows:
            if r.get("satisfied_by") == "OTHER":
                skill = {i["item_id"]: i["competency_id"] for i in rows if i["record"] == "item"}
                r["satisfied_by"] = next(a["attempt_id"] for a in rows if a["record"] == "attempt" and skill[a["item_id"]] != r["competency_id"])
        body = "".join(json.dumps(r) + "\n" for r in rows)
        head["sha256"] = hashlib.sha256(body.encode()).hexdigest()  # the checksum is right, so only the check of the content can refuse it
        assert refused(json.dumps(head) + "\n" + body, name) == ("RECORDS_DIFFER" if name in ("a level without answers", "an idea with another status") else "EXPORT_INVALID"), name
    if part:
        return
    for name, text in {"changed": good.replace("a mix-up", "a mixup"), "cut": good[:-200], "last line lost": good[:good[:-1].rindex("\n") + 1], "empty": "", "text": "hello\n", "no body": good.split("\n")[0]}.items():
        assert refused(text, name) == "EXPORT_INVALID", name
    y("import", y.b.file("good.jsonl", good), at=LATER)
    assert tables(y) == tables(full)


def test_a_different_level_is_not_exported(full):
    with (c := sqlite3.connect(full.b.data / "state.sqlite")):
        c.execute("INSERT INTO mastery_event VALUES(?,'2030-01-01T00:00:00.000000Z',5,'p1','[]')", (full.k,))
    c.close()
    assert out(full, code=2) == "RECORDS_DIFFER" and not (full.b.tmp / "export").exists()
    full.b("doctor", "--repair", env=full.env(40000))
    out(full)


@pytest.fixture
def linked(lib, site):  # noqa: F811
    """Two skills that need a claim. A source changed: one check is closed with an answer, and one is open."""
    x = Learner(lib)
    x.done = x("competency", "add", "Send requests through another server", "--requires", C)["competency_id"]
    x.open = x("competency", "add", "Configure a client", "--requires", C, "--supported-by", B)["competency_id"]
    climb(x, x.done, [C])
    climb(x, x.open, [])
    release(x, site, C)
    decide(x, C)
    x.old = x.item("recall", competency_id=x.done, claims=[C], at=NOW + 1)
    x.answer(x.old, x.session(at=NOW + 1), at=NOW + 1)
    probe(x, k=x.done, at=NOW + 5)
    x("due", at=NOW + 6)
    return x


def checks(x):
    return {s["competency_id"]: (s["demonstrated_level"], s["highest_level"], s["currency"], s["last_recheck"] and s["last_recheck"]["status"]) for s in x("status", at=NOW + 90)["competencies"]}


def test_claims_come_from_the_vault_and_changes_do_not(linked, tmp_path):
    x, folder = linked, out(linked, at=NOW + 10)
    y = system(tmp_path / "other", x, vault=x.b.vault)
    empty = tables(y)
    assert y("import", folder, code=4) == "REFERENCE_MISSING" and tables(y) == empty
    r = y("import", folder, "--drop-missing", at=NOW + 10)
    old = x.b.sql("SELECT DISTINCT change_id FROM reassessment WHERE change_id IS NOT NULL")
    assert (r["dropped_claims"], [(k,) for k in r["dropped_changes"]]) == ([], old)
    same = lambda rows: [tuple(v for v in r if (v,) not in old) for r in rows]
    a, b = tables(x), tables(y)
    assert same(a.pop("reassessment")) == [tuple(v for i, v in enumerate(r) if i != 3) for r in b.pop("reassessment")] and a == b
    y("due", at=NOW + 11)  # this looks at each check again
    assert checks(y) == checks(x) and {checks(y)[k][3] for k in (x.done, x.open)} == {"satisfied", "open"}


def test_without_the_vault_the_links_are_left_out(linked, tmp_path):
    x = linked
    w = x.b.w  # the wiki takes the claim away, so its recall question is not asked again
    w.begin()
    text = "\n".join(line for line in w.read("concepts/p0.md").split("\n") if not line.endswith(f"^{C}") and not line.startswith("[^3]:"))
    w.run("commit", "-m", "gone", w.edit("concepts/p0.md", text), w.log("gone"))
    folder = out(x, at=NOW + 10)
    assert "retired)" in (folder / "summary.md").read_text()
    y = system(tmp_path / "other", x)
    assert y("import", folder, code=4) == "REFERENCE_MISSING" and y.b.sql("SELECT count(*) FROM competency") == [(0,)]
    r = y("import", folder, "--drop-missing", at=NOW + 10)
    assert (r["dropped_claims"], len(r["dropped_changes"]), r["ended_questions"], r["schedules_changed"]) == (sorted([B, C]), 1, [x.old], 0)
    assert y.b.sql("SELECT count(*) FROM competency_claim") == y.b.sql("SELECT count(*) FROM claim") == [(0,)]  # no row is invented
    assert checks(y) == checks(x) and tables(y)["attempt"] == tables(x)["attempt"]
    items = lambda s: [(d["kind"], d["competency_id"], d["item_id"], d["due_at"]) for d in s("due", "--days", "365", at=NOW + 90)["due"]]
    assert items(y) == items(x) and x.old not in {d[2] for d in items(y)}
    text = y.person("import", folder)[1]
    assert "LEARNER_NOT_EMPTY" in text


def test_a_change_that_the_system_knows_keeps_its_link(linked, tmp_path):
    """The same database after somebody lost only the learning records."""
    x, folder = linked, out(linked, at=NOW + 10)
    before = tables(x)
    shutil.copytree(x.b.data, tmp_path / "copy")
    with (c := sqlite3.connect(x.b.data / "state.sqlite")):
        for name, sql in c.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger' AND name GLOB '*_d'").fetchall():
            c.execute(f"DROP TRIGGER {name}")
        for t in before:
            c.execute(f"DELETE FROM {t}")
    c.close()
    text = x.person("import", folder, at=NOW + 10)[1]
    assert "3 skills" in text and "imported" in text and "Left out" not in text
    x("due", at=NOW + 11)
    assert tables(x) == before
    assert probe(x, k=x.open, at=NOW + 20)["competencies"][0]["last_recheck"]["status"] == "satisfied"  # an answer still closes the open check
