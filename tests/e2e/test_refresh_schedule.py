"""How often a source is checked, and which claims are monitored (E2E-14, E2E-44). The clock is moved for each command.
The database view `claim_monitoring` uses the real clock, so these tests put earlier commands into the past and look at the result today."""
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import jsonschema
import pytest
from conftest import codes
from test_claims import sourced
from test_learner import CLOCK, RUBRIC, SAID, Learner
from test_refresh import DOC, POOL, WAIT, put
from test_run import SCHEMA, Wiki, page

A, B, C = "clm-aaaaaaaa", "clm-bbbbbbbb", "clm-cccccccc"
HOUR = 1 / 24


def clock(days):
    """The environment of a command that runs this number of days after today."""
    start = datetime.now(UTC)
    hours = (start - datetime.fromisoformat("2027-01-01T09:00:00+00:00")).total_seconds() / 3600 + days * 24
    return {"PYTHONPATH": os.pathsep.join(filter(None, [CLOCK, os.environ.get("PYTHONPATH")])), "TEST_HOURS": str(hours), "TEST_START": start.isoformat()}


class Sources:
    """The steps of a user with a few pages."""

    def __init__(self, web, site):
        self.b, self.site = web, site

    def __call__(self, *args, at=0, code=0):
        r = self.b(*args, code=code, env=clock(at))
        if "error" in r:
            return r["error"]["code"].removeprefix("BRAIN_E_")
        jsonschema.validate(r, {"$ref": f"#/$defs/{r['contract'].split('/')[0]}", **SCHEMA})
        return r

    def page(self, name, at=0, policy=None):
        doc = self.b("ingest", put(self.site, DOC, f"/{name}"), env=clock(at))["doc_id"]
        if policy:
            self("schedule", "set", policy, doc, at=at)
        return doc

    def state(self, at=0, *args):
        return {Path(x["url"]).name: x["status"] for x in self("schedule", "list", *args, at=at)["sources"]}

    def due(self, at=0, *args, code=0):
        """(result, the pages that were requested, in their order)"""
        self.site.requests.clear()
        r = self("refresh", "--due", *args, at=at, code=code)
        return r, [p[1:] for p in self.site.paths() if p != "/robots.txt"]


@pytest.fixture
def x(web, site):
    return Sources(web, site)


def test_nothing_is_checked_unless_the_user_chose_it(x):
    doc = x.page("a")
    assert x.b.sql("SELECT refresh_policy FROM document") == [("never",)]
    r, asked = x.due(at=400)
    assert (r["ok"], r["checked"], r["left"], r["skipped"], asked) == (True, 0, 0, {"not_due": 0, "no_schedule": 1}, [])
    assert x("schedule", "list", at=400)["sources"] == []
    shown = x("schedule", "list", doc, at=400)["sources"][0]
    assert (shown["policy"], shown["status"], shown["due_at"]) == ("never", "no_schedule", None)
    r = x("schedule", "set", "on_demand", doc)["sources"][0]  # the choice is shown, but it is no schedule
    assert (r["policy"], r["status"]) == ("on_demand", "no_schedule") and x.state(400) == {"a": "no_schedule"} and x.due(at=400)[1] == []


def test_weekly_and_monthly(x):
    week, month = x.page("week", policy="weekly"), x.page("month", policy="monthly")
    r = x("schedule", "list", at=1)
    assert [(s["doc_id"], s["status"]) for s in r["sources"]] == [(week, "waiting"), (month, "waiting")] and r["next_due_at"] == r["sources"][0]["due_at"]
    days = lambda s: (datetime.fromisoformat(s["due_at"]) - datetime.fromisoformat(s["last_checked_at"])).total_seconds() / 86400
    assert [round(days(s) + 4 * HOUR, 6) for s in r["sources"]] == [7, 28]
    # one hour before and after each limit; a run on the same weekday a little earlier than last time finds the page
    for day, status in ((7 - 5 * HOUR, "waiting"), (7 - 3 * HOUR, "due"), (8 - HOUR, "due"), (8 + HOUR, "overdue")):
        assert x.state(day) == {"week": status, "month": "waiting"}, day
    for day, status in ((28 - 5 * HOUR, "waiting"), (28 - 3 * HOUR, "due"), (32 - HOUR, "due"), (32 + HOUR, "overdue")):
        assert x.state(day) == {"week": "overdue", "month": status}, day
    assert x.state(9, "--due") == {"week": "overdue"} and x("schedule", "list", at=9)["next_due_at"] == r["sources"][1]["due_at"]
    r, asked = x.due(at=9)
    assert (r["checked"], r["unchanged"], r["skipped"], asked) == (1, 1, {"not_due": 1, "no_schedule": 0}, ["week"])
    assert x.due(at=9)[1] == [] and x.state(9) == {"week": "waiting", "month": "waiting"}
    x("refresh", week, at=12)  # any real check counts
    assert x.state(17) == {"week": "waiting", "month": "waiting"}
    x("schedule", "set", "never", week)
    assert x.state(99) == {"month": "overdue"}


def test_the_longest_overdue_is_first_and_a_failure_is_no_check(x):
    x.page("late", at=-30, policy="weekly")   # due 23 days ago
    x.page("month", at=-33, policy="monthly")  # its last check is older, but it was due only 5 days ago
    x.page("gone", at=-20, policy="weekly")
    x.page("fresh", at=-2, policy="weekly")
    lost = x.page("lost", at=-1, policy="weekly")
    with sqlite3.connect(x.b.data / "state.sqlite") as c:  # `doctor --repair` cannot restore this date
        c.execute("UPDATE document SET last_checked_at=NULL WHERE doc_id=?", (lost,))
    assert list(x.state()) == ["lost", "late", "gone", "month", "fresh"]
    x.site.add("/gone", "x", status=404)
    put(x.site, {**DOC, "Pools": POOL.replace("one hundred", "20")}, "/month")
    before = x.b.sql("SELECT last_checked_at FROM document WHERE canonical_url LIKE '%/gone'")
    r, asked = x.due()
    assert asked == ["lost", "late", "gone", "month"] and (r["checked"], r["unchanged"], len(r["changed"]), [Path(n["url"]).name for n in r["not_checked"]]) == (3, 2, 1, ["gone"])
    assert x.b.sql("SELECT last_checked_at FROM document WHERE canonical_url LIKE '%/gone'") == before
    assert x.state() == {"gone": "overdue", "fresh": "waiting", "late": "waiting", "lost": "waiting", "month": "waiting"}
    r, asked = x.due(code=3)  # it stays due until it is really checked
    assert asked == ["gone"] and not r["ok"] and x.b.sql("SELECT count(*) FROM revision") == [(6,)]
    put(x.site, DOC, "/gone")
    assert x.due()[0]["checked"] == 1 and x.due()[1] == []


def test_a_run_that_was_stopped_continues(x):
    names = [f"p{i}" for i in range(6)]
    for i, name in enumerate(names):
        x.page(name, at=-30 + i, policy="weekly")
    r, asked = x.due(0, "--max-minutes", "0")
    assert (r["left"], r["stopped_by"], asked) == (6, "time", [])
    brain, seen = Path(sys.executable).parent / "brain", []
    for how, code, slow in ((signal.SIGINT, 0, "/p1"), (signal.SIGKILL, -signal.SIGKILL, "/p3")):
        body, asked, go = x.site.pages[slow][0], threading.Event(), threading.Event()

        def held(h):
            """The signal comes while this page is in progress, on a fast and on a slow computer."""
            asked.set()
            go.wait(20)
            h.send_response(200)
            for k, v in {"Content-Type": "text/markdown", "Content-Length": len(body)}.items():
                h.send_header(k, str(v))
            h.end_headers()
            h.wfile.write(body)
        x.site.pages[slow] = held
        x.site.requests.clear()
        run = subprocess.Popen([brain, "refresh", "--due", "--json"], env={**x.b.env, **clock(0)}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert asked.wait(20)
        run.send_signal(how)
        time.sleep(0.5)  # `brain` notices the signal
        go.set()
        out = run.communicate(timeout=20)[0]
        assert run.returncode == code, out
        assert how == signal.SIGKILL or b'"stopped_by": "interrupted"' in out
        seen.append([p[1:] for p in x.site.paths() if p != "/robots.txt"])
        put(x.site, DOC, slow)
    # Ctrl-C finishes the page in progress; a kill loses it, and only it
    assert seen == [names[:2], names[2:4]] and [n for n, s in x.state().items() if s == "overdue"] == names[3:]
    assert x.due()[1] == names[3:]
    assert set(x.state().values()) == {"waiting"} and codes(x.b("doctor")) <= {"BACKUP_OLD"}


def test_a_site_with_many_pages_does_not_hold_up_the_others(x):
    """Four sites run at the same time. The longest overdue page of a fifth site must not wait until one of them is finished."""
    port = x.site.host.split(":")[1]
    hosts = ["127.0.0.1", "127.1", "127.0.1", "2130706433", "0x7f.1"]  # five names of this computer
    settings = x.b.data / "brain.toml"
    settings.write_text(settings.read_text().replace(f'["{x.site.host}"]', str([f"{h}:{port}" for h in hosts])))
    busy = {}

    def slow(h):
        busy[h.headers["Host"]] = busy.get(h.headers["Host"], 0) + 1
        most.append(busy[h.headers["Host"]])
        time.sleep(0.3)
        body = f"# Page\n\n{WAIT}\n".encode()
        busy[h.headers["Host"]] -= 1
        h.send_response(200)
        for k, v in {"Content-Type": "text/markdown", "Content-Length": len(body)}.items():
            h.send_header(k, str(v))
        h.end_headers()
        h.wfile.write(body)
    most, docs = [], []
    for n in range(4):
        for i, host in enumerate(hosts):
            if n and i == 4:
                continue  # the fifth site has one page
            x.site.pages[f"/{i}-{n}"] = slow
            docs.append(x.b("ingest", f"http://{host}:{port}/{i}-{n}", env=clock(-60 + 5 * n + i / 10))["doc_id"])
    x("schedule", "set", "weekly", *docs)
    most.clear()
    r, asked = x.due()
    assert r["checked"] == 17 and max(most) == 1  # one request at a time for each site
    assert asked.index("4-0") < min(asked.index(f"{i}-2") for i in range(4)), asked


def test_e2e_44_a_claim_is_monitored_only_if_its_source_is_really_checked(x):
    w = Wiki(x.b)
    w.rev = x.b("ingest", put(x.site, DOC, "/a"), env=clock(-20))["rev_id"]
    doc, mine = w.rev[:-3], x.b("ingest", x.b.file("m.md", "# Mine\n\nMy own notes say that ten workers are enough here.\n"))["rev_id"]
    other = f'- Ten workers.[^3] [class:: sourced] ^{C}\n\n[^3]: [[{mine}|M]] — "My own notes say that ten workers are enough here."'
    w.add(0, "\n\n".join([sourced(w, A, WAIT), sourced(w, B, POOL, 2), other]), "ingest")
    tutor = Learner(x.b)
    skill = x.b("learner", "competency", "add", "Set the pool size", "--requires", A)["competency_id"]
    question = x.b("learner", "item", "add", tutor.file("Item/1", competency_id=skill, form="apply", prompt="Set a pool.", criteria=RUBRIC))["item_id"]
    x.b("learner", "attempt", "add", tutor.file("Attempt/1", item_id=question, response=SAID, assistance="independent", purpose="check", criteria=[{"id": "a", "met": True, "learner_quote": SAID}]))
    currency = lambda: x.b("learner", "status", skill)["competencies"][0]["currency"]

    def claims():
        r = x("schedule", "list")["claims"]
        return r["tracked"], r["monitored"], {m["claim_id"]: (m["why"], m["sources"]) for m in r["not_monitored"]}
    none = {C: ("no_web_source", [])}
    assert claims() == (3, 0, {A: ("no_schedule", [doc]), B: ("no_schedule", [doc]), **none}) and currency() == "not_monitored"
    r = x("schedule", "set", "weekly", doc)
    assert r["sources"][0]["claims"] == [A, B] and r["claims"]["monitored"] == 0  # a schedule alone monitors nothing
    assert claims() == (3, 0, {A: ("overdue", [doc]), B: ("overdue", [doc]), **none}) and currency() == "not_monitored"
    x.site.add("/a", "x", status=500)
    x.due(code=3)
    assert claims()[1] == 0 and currency() == "not_monitored"  # a failed check does not help
    put(x.site, DOC, "/a")
    x.due()
    assert claims() == (3, 2, none) and currency() == "no_known_change"
    x("schedule", "set", "on_demand", doc)  # checked a moment ago, but nobody plans the next check
    assert claims()[1] == 0 and currency() == "not_monitored"
    x("schedule", "set", "weekly", doc)
    w.begin()  # a claim that is gone from the wiki is not counted
    w.run("commit", "-m", "less", w.edit("concepts/p0.md", page(0, sourced(w, A, WAIT))), w.log("less"))
    assert claims() == (1, 1, {})


def test_what_cannot_have_a_schedule(x):
    page_, file = x.page("a"), x.b("ingest", x.b.file("m.md", "# M\n\nSome words of my own.\n"))["doc_id"]
    for policy in ("weekly", "monthly", "on_demand"):
        assert x("schedule", "set", policy, page_, file, code=1) == "NOT_REFRESHABLE"
    assert x("schedule", "set", "weekly", page_, "res_000000000000", code=1) == "SOURCE_UNKNOWN"
    assert x.b.sql("SELECT DISTINCT refresh_policy FROM document") == [("never",)]  # all of the named sources, or none
    assert x("schedule", "set", "never", file)["sources"][0]["policy"] == "never"
    assert x("schedule", "set", "daily", page_, code=1) == x("schedule", "set", "weekly", code=1) == "USAGE"
    assert x("refresh", page_, "--due", code=1) == x("refresh", "--all", "--due", code=1) == "USAGE"
    # a web address and a revision name the same source
    r = x("schedule", "set", "weekly", f"http://{x.site.host}/a", page_ + ".r1")
    assert [s["doc_id"] for s in r["sources"]] == [page_]


def test_a_new_revision_keeps_the_schedule(x):
    doc = x.page("a", at=-9, policy="weekly")
    put(x.site, {**DOC, "Pools": "Ten."}, "/a")
    assert x.due()[0]["changed"][0]["to_rev"] == doc + ".r2" and x.state() == {"a": "waiting"}


def test_private_names_and_output_for_people(x):
    x.page("a", at=-9, policy="weekly")
    x.page("b", policy="monthly")
    secret = x.b("ingest", put(x.site, DOC, "/secret"), "--sensitivity", "private", "--title", "Mine", env=clock(-1))["doc_id"]
    x("schedule", "set", "weekly", secret)
    hidden = next(s for s in x("schedule", "list")["sources"] if s["doc_id"] == secret)
    assert (hidden["private"], hidden["title"], hidden["url"]) == (True, None, None)
    assert next(s for s in x("schedule", "list", "--private")["sources"] if s["doc_id"] == secret)["title"] == "Mine"
    brain = Path(sys.executable).parent / "brain"
    say = lambda *a: subprocess.run([brain, *a], capture_output=True, text=True, env={**x.b.env, **clock(0)}, check=True).stdout
    out = say("schedule", "list")
    assert "OVERDUE since " in out and "next check " in out and "1 to check now. Start it with: brain refresh --due" in out and "0 of 0 tracked claims are monitored" in out and "Mine" not in out
    assert "2 not due yet" in say("refresh", "--due")
