"""The check of the wiki by meaning, and the list of what waits for the user (E2E-08, and the finding of E2E-41). A test plays the model."""
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from test_dashboards import Page, files
from test_refresh import DOC, put
from test_run import SCHEMA, Wiki, page

FIVE = "The client stops after 5 seconds without data."
NONE = "The client has no time limit and waits for ever."
PKG = "pkg:pypi/httpx"


class Review:
    def __init__(self, wiki):
        self.w, self.b, self.n = wiki, wiki.b, 0

    def __call__(self, *args, code=0):
        r = self.b("review", *args, code=code)
        if code:
            return r["error"]["code"].removeprefix("BRAIN_E_"), r["error"]["message"]
        jsonschema.validate(r, {"$ref": f"#/$defs/{r['contract'].split('/')[0]}", **SCHEMA})
        return r

    def add(self, *findings, read=(), code=0):
        self.n += 1
        data = {"contract": "ReviewResult/1", "read": list(read), "findings": list(findings)}
        if not code:
            jsonschema.validate(data, {"$ref": "#/$defs/ReviewResult", **SCHEMA})
        return self("add", self.b.file(f"review{self.n}.json", json.dumps(data)), "--model", "some-model", code=code)

    def list(self, *args):
        return {f["finding_id"]: f for f in self("list", *args)["findings"]}

    def text(self, *args):
        return subprocess.run([Path(sys.executable).parent / "brain", "review", *args], capture_output=True, text=True, env=self.b.env, check=True).stdout


def clash(one=("wiki/concepts/p0.md", FIVE), two=("wiki/concepts/p1.md", NONE), rule="contradiction", **more):
    return {"rule": rule, "explanation": "Both cannot be true.", "places": [{"path": p, "quote": q} for p, q in (one, two)], **more}


@pytest.fixture
def two(ready):
    w = Wiki(ready)
    w.add(0, f"Text before.\n\n{FIVE} It then raises an error.\n\nMore text.")
    w.add(1, f"- {NONE}\n- Another point.")
    return Review(w)


def test_e2e_08_a_contradiction_until_it_is_corrected(two):
    r = two.add(clash(settle="Read the section Timeouts"))
    key, = r["added"]
    f = two.list()[key]
    assert [(p["path"], p["quote"]) for p in f["places"]] == [("wiki/concepts/p0.md", FIVE), ("wiki/concepts/p1.md", NONE)]
    assert (f["status"], f["severity"], f["found_by"], f["settle"], f["decision"]) == ("open", "warn", "some-model", "Read the section Timeouts", None)
    assert FIVE in two.w.read("concepts/p0.md").split("\n")[f["places"][0]["line"] - 1]
    # the same finding again, with other words for the reason, the other order and a shorter quote
    again = clash(("wiki/concepts/p1.md", "no time limit and waits"), ("wiki/concepts/p0.md", FIVE)) | {"explanation": "One says 5 seconds."}
    assert two.add(again) | {"read": 0} == {"contract": "ReviewStored/1", "ok": True, "added": [], "known": [{"finding_id": key, "status": "open"}], "read": 0, "read_again": []}
    f, = two("decide", key, "accepted", "--reason", "Page 1 is wrong")["findings"]
    assert (f["status"], f["decision"]["by"], f["decision"]["reason"]) == ("accepted", "user", "Page 1 is wrong")
    out = two.text("list")
    assert "TO CORRECT" in out and f"│ {NONE}" in out and "you said: Page 1 is wrong" in out
    # another paragraph changes nothing, the paragraph itself closes it
    w = two.w
    w.begin("lint")
    w.run("commit", "-m", "other", w.edit("concepts/p0.md", "\n\n".join([w.read("concepts/p0.md").replace("Text before.", "Other text.\n\nOne more."), ""])), w.log("other"))
    assert two.list()[key]["status"] == "accepted" and two.list()[key]["places"][0]["line"] == f["places"][0]["line"] + 2
    w.begin("lint")
    w.run("commit", "-m", "fix", w.edit("concepts/p1.md", w.read("concepts/p1.md").replace(NONE, "The client stops after 5 seconds.")), w.log("fix"))
    assert two.list() == {} and "No finding waits" in two.text("list")
    f = two.list("--all")[key]
    assert (f["status"], f["decision"]["by"], f["places"][1]["quote"]) == ("fixed", "brain", None)  # no copy of the old words is kept
    assert NONE not in str(two.b.sql("SELECT * FROM finding")) and two("decide", key, "dismissed", "--reason", "x", code=4)[0] == "FINDING_CLOSED"
    # somebody puts the wrong words back
    w.begin("lint")
    w.run("commit", "-m", "back", w.edit("concepts/p1.md", w.read("concepts/p1.md").replace("The client stops after 5 seconds.", NONE)), w.log("back"))
    assert two.list() == {} and two.add(clash())["added"] == [key] and two.list()[key]["status"] == "open"


def test_e2e_41_a_dismissed_finding_does_not_return(two):
    key, = two.add(clash())["added"]
    two("decide", key, "dismissed", "--reason", "One is about uploads")
    assert two.list() == {} and two.add(clash())["known"] == [{"finding_id": key, "status": "dismissed"}] and two.list() == {}
    assert two.list("--all")[key]["decision"]["reason"] == "One is about uploads"
    data = {"contract": "ReviewResult/1", "read": [{"path": "wiki/concepts/p0.md", "mark": "old"}], "findings": [clash()]}
    out = two.text("add", two.b.file("t.json", json.dumps(data)), "--model", "m")
    assert "0 new findings, 1 known, 0 pages read" in out and "1 pages changed while they were read: wiki/concepts/p0.md" in out and "dismissed. These statements" in two.text("list", "--all")
    w = two.w  # with new words it is a new question
    w.begin("lint")
    w.run("commit", "-m", "new", w.edit("concepts/p1.md", w.read("concepts/p1.md").replace("waits for ever", "never stops")), w.log("new"))
    assert two.add(clash(two=("wiki/concepts/p1.md", "The client has no time limit")))["added"] != [key]


@pytest.mark.parametrize("one, two_, both", [(">=0.18,<0.28", ">=0.28", False), ("<0.28", "==0.28.0", False), (">0.28", "<=0.28", False), ("<=0.28", ">=0.28", True), (">=0.18", ">=0.28", True), (">=0.18,<0.29", ">=0.28", True)])
def test_e2e_08_claims_about_different_versions_do_not_contradict(ready, one, two_, both):
    w = Wiki(ready)
    line = lambda text, applies, key: f"- {text} [class:: judgment] [applies:: {PKG} {applies}] ^clm-{key * 8}"
    w.add(0, line(FIVE, one, "a"))
    w.add(1, line(NONE, two_, "b"))
    r = Review(w)
    if both:
        assert len(r.add(clash())["added"]) == 1
    else:
        code, message = r.add(clash(), code=1)
        assert code == "FINDING_INVALID" and "different versions" in message and r.list() == {}


def test_findings_that_cannot_be_stored(two):
    v = two.b.vault
    (v / "notes/secret.md").write_text("My own words about a private thing.\n")
    (v / "learning/link.md").symlink_to(v / "notes/secret.md")
    bad = {"these words are not in one paragraph": clash(one=("wiki/concepts/p0.md", "Text before. The client stops")), "at least 15": clash(one=("wiki/concepts/p0.md", "Text before.")),
           "different paragraphs": clash(two=("wiki/concepts/p0.md", "It then raises an error.")), "`rule` must be": clash(rule="style"), "is about a file in learning/": clash(rule="outdated_material"),
           "needs an `explanation`": clash() | {"explanation": " "}, "unknown field": clash() | {"status": "dismissed"}, "cannot be read": clash(one=("learning/link.md", "My own words about a private")),
           "is not a page": clash(one=("notes/secret.md", "My own words about a private")), "wiki/../notes/secret.md is not a page": clash(one=("wiki/../notes/secret.md", "My own words about a private"))}
    for text, finding in bad.items():
        code, message = two.add(clash(), finding, code=1)
        assert code == "FINDING_INVALID" and text in message and "finding 2" in message and "private thing" not in message, text
    assert two.b.sql("SELECT count(*) FROM finding") == [(0,)]  # all or nothing
    assert two("add", two.b.file("x.json", "[]"), "--model", "m", code=1)[0] == "FINDING_INVALID" and two("decide", "fnd-x", "accepted", "--reason", "y", code=1)[0] == "FINDING_UNKNOWN"


def test_a_page_is_read_once_until_it_changes(two):
    w = two.w
    w.begin()
    w.run("commit", "-m", "p2", w.edit("concepts/p2.md", page(2, "Text about disks.").replace("domain: net", "domain: disks")), w.index("p2"), w.log("p2"))
    r = two("pages")
    assert (r["domain"], [p["path"] for p in r["pages"]], r["left"], r["other_domains"]) == ("net", ["wiki/concepts/p0.md", "wiki/concepts/p1.md"], 0, {"disks": 1})
    assert "wiki/concepts/p1.md │ Page 1 (never checked)" in two.text("pages") and "Other domains: disks 1" in two.text("pages")
    marks = [{"path": p["path"], "mark": p["mark"]} for p in r["pages"]]
    w.begin()
    w.run("commit", "-m", "later", w.edit("concepts/p1.md", w.read("concepts/p1.md") + "\nMore.\n"), w.log("later"))
    r = two.add(read=marks)  # one page changed while the model was reading
    assert (r["read"], r["read_again"]) == (1, ["wiki/concepts/p1.md"])
    assert [p["path"] for p in two("pages", "net")["pages"]] == ["wiki/concepts/p1.md"] and len(two("pages", "net", "--all")["pages"]) == 2
    two.add(read=[{"path": p["path"], "mark": p["mark"]} for d in ("net", "disks") for p in two("pages", d)["pages"]])
    assert two("pages") == {"contract": "ReviewPages/1", "ok": True, "domain": None, "pages": [], "left": 0, "other_domains": {}, "untrusted_fields": ["title"]}
    assert "No page changed" in two.text("pages")
    (two.b.vault / "learning/http.md").write_text("# Notes\n\nThe client has no limit.\n")  # study files are a group of their own
    (two.b.vault / "learning/link.md").symlink_to(two.b.vault / "wiki/concepts/p0.md")
    r = two("pages")
    assert (r["domain"], [p["path"] for p in r["pages"]]) == ("learning", ["learning/http.md"])
    old = {"rule": "outdated_material", "explanation": "x", "places": [{"path": "learning/http.md", "quote": "The client has no limit."}]}
    assert len(two.add(old, read=[{"path": "learning/http.md", "mark": r["pages"][0]["mark"]}])["added"]) == 1 and two("pages")["pages"] == []
    assert two("pages", "music", code=1)[0] == "DOMAIN_UNKNOWN"


def test_the_dashboard_shows_what_waits(two):
    dash = Page(two.b)
    one, other = two.add(clash(), {"rule": "missing_link", "explanation": "x", "places": [{"path": "wiki/concepts/p1.md", "quote": "- Another point."}]})["added"]
    two("decide", other, "accepted", "--reason", "yes")
    dash()
    assert dash.todo()["review_findings"] == (1, "brain review list") and dash.todo()["accepted_findings"][0] == 1
    part = dash.part("Open findings")
    assert "- contradiction: [[wiki/concepts/p0|Page 0]], [[wiki/concepts/p1|Page 1]]" in part and "- missing link, to correct: [[wiki/concepts/p1|Page 1]]" in part
    p = two.b.vault / "wiki/concepts/p1.md"  # the page changed, and no command closed the findings yet
    p.write_text(p.read_text().replace(NONE, "It stops.").replace("Another point.", "A point."))
    before = files(two.b)
    dash()
    assert "review_findings" not in dash.todo() and "No open findings" in dash.part("Open findings") and files(two.b) == before


def test_findings_of_brain_itself_can_be_closed(web, site):
    r = Review(Wiki(web))
    for name in ("one", "two"):
        web("ingest", put(site, DOC, f"/{name}"), "--title", f"Copy {name}")
    (key, f), = r.list().items()
    assert (f["rule"], [s["title"] for s in f["sources"]], f["found_by"]) == ("possible_duplicate", ["Copy two", "Copy one"], "brain")
    assert r("decide", key, "accepted", "--reason", "x", code=1)[0] == "USAGE" and r("decide", key, "dismissed", "--reason", "Keep both")["findings"][0]["status"] == "dismissed"
    web("refresh", "--all")
    assert r.list() == {}
    web("ingest", put(site, DOC, "/three"), "--title", "Hidden", "--sensitivity", "private")
    f, = r.list().values()
    assert {"doc_id": None, "title": None} in f["sources"] and "Hidden" not in r.text("list")


def test_pages_that_could_not_be_read_are_a_number(two):
    """An old collection of bookmarks has hundreds of dead links. They must not hide a finding."""
    with sqlite3.connect(two.b.data / "state.sqlite") as c:
        c.executemany("INSERT INTO finding(finding_id,rule,target,severity,basis,detail,created_at) VALUES(?,'fetch',?,'warn','deterministic','http_error: HTTP 404','2026-01-01T00:00:00Z')", [(f"fnd-{i}", f"https://e.org/{i}") for i in range(30)])
    assert two("list")["findings"] == [] and two("list")["not_read"] == 30 and "No finding waits" in two.text("list") and "30 pages could not be read" in two.text("list")
    key, = two.add(clash())["added"]
    assert list(two.list()) == [key] and len(two.list("--all")) == 31
    assert "review" not in {w["what"] for w in two.b("digest")["work"] if w["count"] != 1}
