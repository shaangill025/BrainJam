"""`brain dashboards`: the generated page dashboards/competency.md (E2E-43, second part). The clock is moved for each command."""
import json
import re
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from conftest import codes
from test_dashboards import EVIL, dump, files, untimed
from test_learner import RUBRIC, SCHEMA, Learner
from test_misconceptions import IDEA, add, error
from test_onboard import LOOP, Tour
from test_run import Wiki

TABLES = ("Shown level", "Alone and with help", "How sure this is", "Later checks and changes")


class Page:
    def __init__(self, x):
        self.x, self.b, self.path = x, x.b, x.b.vault / "dashboards/competency.md"

    def __call__(self, at=0):
        r = self.b("dashboards", "competency", env=self.x.env(at))
        jsonschema.validate(r, {"$ref": "#/$defs/DashboardResult", **SCHEMA})
        self.result, self.one, self.text = r, r["pages"][0], self.path.read_text()
        return self.text

    def todo(self):
        return {x["what"]: (x["count"], x["command"]) for x in self.one["attention"]}

    def part(self, title):
        return re.search(rf"^## {title}\n(.*?)(?=^## |^<!-- )", self.text, re.S | re.M)[1]

    def row(self, title, skill="Set an HTTPX timeout"):
        cells = [[c.strip() for c in line.strip("| ").split("|")] for line in self.part(title).split("\n") if line.startswith("| ")]
        return next((dict(zip(cells[0][1:], r[1:])) for r in cells[1:] if r[0] == skill), None)


@pytest.fixture
def x(ready):
    return Learner(ready)


@pytest.fixture
def dash(x):
    return Page(x)


def test_e2e_43_not_assessed_is_not_level_0(dash, x):
    text = dash()
    assert "**Assessed:** 0 of 1 skills." in text and "- Set an HTTPX timeout: nobody asked yet" in dash.part("Not assessed") and "Nothing in the stored answers asks for work" in text
    assert all(dash.part(t).strip() == "Not assessed." for t in TABLES) and dash.one["details"]["skills"][0]["level"] is None
    other = x("competency", "add", "Close a client")["competency_id"]
    x.answer(x.item(), x.session(), "wrong")
    dash()
    assert dash.row("Shown level")["Level now"] == "0" and "**Assessed:** 1 of 2 skills." in dash.text
    assert dash.part("Not assessed").strip() == "- Close a client: nobody asked yet" and all(dash.row(t, "Close a client") is None for t in TABLES)
    # an answer that nobody could judge is no answer
    key = x.answer(x.item("explain", competency_id=other, criteria=RUBRIC), x.session(), "Hm.", criteria=[{"id": "a", "met": None}])["attempt"]["attempt_id"]
    dash()
    assert "- Close a client: an answer waits for your judgement" in dash.text and f"`brain learner grade {key}`" in dash.text and dash.todo()["ungraded"][0] == 1
    assert dash.one["details"]["ungraded"] == [{"attempt_id": key, "competency_id": other}]
    x.grade(key, "v", "a bad question", at=1)
    dash(2)
    assert "- Close a client: no valid answer" in dash.text and "ungraded" not in dash.todo()
    x("competency", "retire", other)
    assert "Close a client" not in dash() and "**Assessed:** 1 of 1 skills." in dash.text


def test_e2e_43_the_dimensions_stay_separate(dash, x):
    x.answer(x.item(), x.session(), assistance="hinted")
    x.answer(x.item(), x.session(), assistance="ai_produced")
    x.answer(x.item())  # no session, so brain did not see it
    dash()
    assert dash.row("Alone and with help") == {"Alone": "0", "Practical tasks alone": "not shown", "With help": "1", "Made by an AI": "1", "Not observed": "1"}
    assert dash.row("How sure this is") == {"Answers without help": "0", "Of them correct": "0", "Days with a correct one": "0", "Judged by": "–"}
    assert dash.row("Later checks and changes")["Last correct answer alone"] == "none"
    x.answer(x.item(at=1), x.session(at=1), at=1)
    x.judged(x.item("explain", criteria=RUBRIC, at=30), x.session(at=30), at=30)
    x.answer(x.item("mcq", key=["b"], at=31), x.session(at=31), "b", at=31)
    dash(32)
    status = x("status", x.k, at=32)["competencies"][0]
    shown = dash.row("Shown level")
    assert (shown["Level now"], shown["Highest"], shown["Goal"]) == ("4", "4", "4") == tuple(str(status[k]) for k in ("demonstrated_level", "highest_level", "target_level"))
    assert shown["It rests on"] == "; ".join(status["because"]) and shown["The next level needs"] == "the goal is reached"
    assert dash.row("Alone and with help")["Alone"] == "2" and dash.row("Alone and with help")["Practical tasks alone"] == "apply"  # multiple choice is not here
    assert dash.row("How sure this is") == {"Answers without help": "3", "Of them correct": "3", "Days with a correct one": "2", "Judged by": "a key: 2, a model: 1"}
    later = dash.row("Later checks and changes")
    assert (later["Last correct answer alone"], later["Next check"], later["Its sources"], later["Wrong ideas"]) == ("2027-01-02", "2027-01-08", "nobody looks for changes", "0")
    # a later error lowers one dimension, and the others stay
    x.answer(x.item(at=200), x.session(at=200), "wrong", purpose="delayed", at=200)
    dash(201)
    assert (dash.row("Shown level")["Level now"], dash.row("Shown level")["Highest"]) == ("3", "4") and dash.row("Alone and with help")["Alone"] == "2"
    assert (dash.row("How sure this is")["Answers without help"], dash.row("How sure this is")["Of them correct"]) == ("4", "3")
    assert "not correct" in dash.row("Later checks and changes")["Next check"] and dash.todo()["failed_checks"] == (1, "brain learner due") and "due_checks" not in dash.todo()


def test_e2e_43_no_claim_from_time_or_sessions(dash, x):
    x.answer(x.item(), x.session(), assistance="guided")
    before = untimed(dash())
    for hour in range(2, 5):  # more sessions and more hours, and no new answer
        s = x("session", "start", "--mode", "study", "--minutes", "300", at=hour)["session_id"]
        x("session", "end", s, at=hour + 0.9)
    assert untimed(dash(8)) == before
    numbers = re.sub(r"## How to read this page.*", "", dash.text, flags=re.S)
    assert "%" not in dash.text and not re.search(r"(?i)percent|session|hour|minute|progress|improve|master|streak|score|total|average|learned", numbers.replace("at least 24 hours after teaching", ""))
    assert not re.search(r'"[^"]*(percent|score|total|session|minutes)[^"]*":', json.dumps(dash.one["details"]))


def test_e2e_43_answers_and_wrong_ideas_stay_out(dash, x):
    item = x.item("explain", prompt="Zebra prompt about a limit", criteria=[{"id": "a", "text": "Giraffe criterion"}])
    add(x, error(x, response="Walrus thinks five seconds in total.", item=item), "five seconds", **{k: f"Pelican {v}" for k, v in IDEA.items()})
    x("taught", x.k, "--method", "Heron method", "--reason", "Ostrich reason")
    x("session", "start", "--mode", "study", "--goal", "Lemur goal")
    dash()
    assert dash.row("Later checks and changes")["Wrong ideas"] == "1" and dash.todo()["wrong_ideas"] == (1, "brain learner misconception list")
    said = subprocess.run([Path(sys.executable).parent / "brain", "dashboards"], capture_output=True, text=True, env=x.b.env).stdout
    for word in ("Zebra", "Walrus", "Giraffe", "Pelican", "Heron", "Ostrich", "Lemur"):
        assert word not in dash.text + json.dumps(dash.result) + said, word
        found = x.b("search", word)
        assert found["wiki"] == found["evidence"] == [], word
    for name in ("dashboards/competency", "competency"):
        assert "error" in x.b("read", name, code=1)
    assert "Pelican" in json.dumps(x("misconception", "list"))


def test_skills_about_private_text_have_only_an_id(ready):
    x = Tour(ready)
    dash, wiki = Page(x), Wiki(ready)
    words = "The hidden plan has five steps and one name."
    rev = ready("ingest", ready.file("p.md", f"# Hidden\n\n{words}\n"), "--sensitivity", "private")["rev_id"]
    wiki.add(0, f"- A statement.[^1] [class:: sourced] [applies:: pkg:pypi/httpx >=0.18] ^clm-aaaaaaaa\n\n[^1]: [[{rev}|S]] — \"{words}\"\n")
    ready("claim", "list")
    private = x("competency", "add", "Name the five hidden steps", "--requires", "clm-aaaaaaaa")["competency_id"]
    s = x.begin()["session_id"]
    early = x("competency", "add", "Follow a parcel to the printer", "--session", s)["competency_id"]  # nobody asked about it yet
    coded = x("competency", "add", "Say what the parcel queue holds")["competency_id"]
    x.say(x.new(s, LOOP, competency_id=coded, form="debug", key=["held"]), response="held")
    dash()
    assert not re.search(r"(?i)hidden|parcel|printer|src/app|" + x.commit[:12], dash.text + json.dumps(dash.result)) and "Set an HTTPX timeout" in dash.text
    assert dash.row("Shown level", f"(private) `{coded}`")["Level now"] == "3" and dash.row("Later checks and changes", f"(private) `{coded}`")["Asks about code of"] == "1 project"
    assert all(f"- (private) `{k}`: nobody asked yet" in dash.text for k in (private, early)) and "3 of them are about a private source or the code of a project" in dash.text
    assert {k["competency_id"]: k["statement"] for k in dash.one["details"]["skills"]} == {private: None, early: None, coded: None, x.k: "Set an HTTPX timeout"}


def test_what_is_due(dash, x):
    x.answer(x.item("recall", key=["5"]), x.session(), "5")
    dash()
    assert dash.todo() == {}
    x.answer(x.item(at=1), x.session(at=1), at=1)
    dash(24 * 60)
    assert dash.todo() == {"due_checks": (2, "brain learner due")} and len(x("due", at=24 * 60)["due"]) == 2


def test_text_adds_nothing_and_long_lists_are_cut(dash, x):
    evil = x("competency", "add", EVIL)["competency_id"]
    for i in range(12):
        x("competency", "add", f"Skill {i:02}")
    dash()
    assert "… and 4 more" in dash.part("Not assessed") and len(dash.one["details"]["skills"]) == 14
    x.answer(x.item(competency_id=evil), x.session())
    dash()
    line = next(row for row in dash.part("Shown level").split("\n") if "evil" in row)
    assert line.count("|") == 7 and not re.search(r"\[\[|<img|`=|%%|\]\(|#tag|https:/", dash.text)


def test_it_only_writes_its_page_and_keeps_changes_by_hand(dash, x):
    b = dash.b
    x.answer(x.item(), x.session())
    look = lambda: (dump(b), files(b), b.git("rev-parse", "HEAD"), b.git("status", "--porcelain"))
    before, first = look(), dash()
    assert untimed(dash()) == untimed(first) and look() == before
    assert [p.name for p in (b.vault / "dashboards").iterdir()] == ["competency.md"]
    dash.path.write_text(first.replace("## Coverage", "My note\n\n## Coverage"))
    dash()
    copy = dash.one["copy"]
    assert re.fullmatch(r"dashboards/competency\.edited-\d{8}T\d{6}Z\.md", copy) and "My note" in (b.vault / copy).read_text() and copy in dash.text and codes(dash.result) == {"DASHBOARD_EDITED"}
    assert [p["path"] for p in b("dashboards")["pages"]] == ["dashboards/knowledge.md", "dashboards/competency.md", "dashboards/coverage.md"] and b.git("status", "--porcelain") == ""
    b.git("add", "-f", "dashboards/competency.md")
    dash()
    assert codes(dash.result) == {"DASHBOARD_IN_GIT"}
