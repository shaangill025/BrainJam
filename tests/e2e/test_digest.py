"""The weekly digest (E2E-44): urgency comes from the projects, and "nothing" never hides that nobody checked."""
import sqlite3
import subprocess
import sys
from pathlib import Path

import jsonschema
from test_candidates import B, C, LOG, compare, lib, propose  # noqa: F401
from test_dashboards import files
from test_project import cmd, project
from test_recheck import GONE, NOW, climb, decide, probe, release, x  # noqa: F401
from test_refresh import DOC, put, run
from test_run import SCHEMA


def digest(b, *args, env=None, code=0):
    r = b("digest", *args, env=env, code=code)
    if not code:
        jsonschema.validate(r, {"$ref": "#/$defs/Digest", **SCHEMA})
    return r


def text(b, *args, env=None):
    return subprocess.run([Path(sys.executable).parent / "brain", "digest", *args], capture_output=True, text=True, env={**b.env, **(env or {})}, check=True).stdout


def ids(r):
    return {g: [(i["kind"], i["id"]) for i in r[g]] for g in ("now", "before_upgrade", "when_relevant") if r[g]}


def work(r):
    return {w["what"]: w["count"] for w in r["work"]}


def test_e2e_44_the_projects_set_the_urgency(x, site):  # noqa: F811
    b = x.b
    r = digest(b, env=x.env(NOW))
    assert ids(r) == {} and r["changed"] == [] and r["checked"] == {"scheduled": 0, "in_period": 0, "late": 0, "no_schedule": 3, "claims": 4, "claims_monitored": 0}
    out = text(b, env=x.env(NOW))
    assert "NOW: nothing" in out and "It does not mean that nothing changed" in out and "0 of 4 claims are monitored" in out
    put(site, LOG.replace("## 0.27.0", f"## 0.28.0\n\n* {GONE}\n\n## 0.27.0"), "/CHANGELOG.md")
    x.log = run(b, b.logdoc)["changed"][0]["to_rev"]
    r = digest(b, env=x.env(NOW))
    assert ids(r) == {} and work(r)["compare"] == 3 and [(c["to_rev"], c["claims"], c["to_compare"]) for c in r["changed"]] == [(x.log, [], 3)]
    propose(b, compare(b), **{C[4:]: {"verdict": "affected", "rev": x.log, "quote": GONE}})
    # an alarm without a project does not interrupt
    r = digest(b, env=x.env(NOW))
    assert ids(r) == {"when_relevant": [("decide", C)]} and r["when_relevant"][0]["skills"] == ["Send requests through another server"] and "compare" not in work(r)
    project(b, "legacy", {"httpx": "0.27.2"})
    assert ids(digest(b, env=x.env(NOW))) == {"before_upgrade": [("decide", C)]}
    project(b, "service", {"httpx": "0.28.1"})
    r = digest(b, env=x.env(NOW))
    assert ids(r) == {"now": [("decide", C)]} and sorted(r["now"][0]["projects"]) == ["legacy (0.27.2)", "service (0.28.1)"]
    assert "NOW: 1\n   DECIDE: A statement. [" in text(b, env=x.env(NOW))
    # the verdict turns the question into something to learn
    decide(x, C)
    r = digest(b, env=x.env(NOW + 1))
    assert ids(r) == {"now": [("recheck", x.k)]} and r["now"][0]["why"].endswith("httpx@0.28.0") and r["decided"] == {"affected": 1, "unaffected": 0, "uncertain": 0}
    assert "LEARN THE NEW RULE: Send requests" in text(b, env=x.env(NOW + 1)) and "You decided: 1 affected" in text(b, env=x.env(NOW + 1))
    cmd(b, "remove", "service")
    assert ids(digest(b, env=x.env(NOW + 1))) == {"before_upgrade": [("recheck", x.k)]}
    probe(x)
    assert ids(digest(b, env=x.env(NOW + 3))) == {}


def test_open_work_stays_after_the_period(x, site):  # noqa: F811
    release(x, site, C)
    with sqlite3.connect(x.b.data / "state.sqlite") as c:
        c.execute("UPDATE change_event SET created_at='2020-01-01T00:00:00Z'")
    r = digest(x.b)
    assert r["changed"] == [] and ids(r) == {"when_relevant": [("decide", C)]}
    assert digest(x.b, "--days", "0", code=1)["error"]["code"] == digest(x.b, "--days", "91", code=1)["error"]["code"] == "BRAIN_E_USAGE"


def test_a_change_without_a_version_needs_the_user_after_the_verdict(x, site):  # noqa: F811
    put(site, {**DOC, "Pools": "The pool has no limit now.", "Proxies": "Use `proxy` to send all requests to another server."})
    run(x.b, x.b.doc)
    r = digest(x.b)
    assert ids(r) == {"when_relevant": [("decide", B), ("decide", C)]}
    before = files(x.b)
    propose(x.b, compare(x.b))  # a model says that both are still correct
    r = digest(x.b)
    assert ids(r) == {} and work(r)["short_look"] == 2 and "2 claims for a short look" in text(x.b)
    decide(x, C)
    decide(x, B, verdict="unaffected")
    r = digest(x.b, env=x.env(NOW + 1))
    assert ids(r) == {"now": [("recheck", x.k)]} and r["decided"] == {"affected": 1, "unaffected": 1, "uncertain": 0} and "short_look" not in work(r)
    assert files(x.b) == before  # no file of the vault changes


def test_what_was_checked(web, site):
    doc = web("ingest", put(site, DOC), "--title", "Pools and more")["doc_id"]
    hidden = web("ingest", put(site, DOC, "/h"), "--title", "Hidden", "--sensitivity", "private")["doc_id"]
    web("schedule", "set", "weekly", doc, hidden)
    assert digest(web)["checked"] | {"claims": 0} == {"scheduled": 2, "in_period": 2, "late": 0, "no_schedule": 0, "claims": 0, "claims_monitored": 0}
    for path in ([], ["/h"]):
        put(site, {**DOC, "Pools": "The pool has no limit now."}, *path)
    web("refresh", doc, hidden)
    r = digest(web)
    assert {(c["doc_id"], c["title"], c["private"]) for c in r["changed"]} == {(doc, "Pools and more", False), (hidden, None, True)} and r["untrusted_fields"] == ["title"]
    out = text(web)
    assert "│ Pools and more: 1 section, no open effect" in out and "Hidden" not in out and "│ Hidden" in text(web, "--private")
    with sqlite3.connect(web.data / "state.sqlite") as c:
        c.execute("UPDATE document SET last_checked_at='2020-01-01T00:00:00Z' WHERE doc_id=?", (doc,))
    site.requests.clear()
    r = digest(web)
    assert (r["checked"]["in_period"], r["checked"]["late"], work(r)["refresh"]) == (1, 1, 1) and "this digest can miss changes" in text(web)
    assert site.requests == []  # it fetches nothing


def test_due_questions_are_a_number(x):  # noqa: F811
    r = digest(x.b, env=x.env(24 * 30))
    assert ids(r) == {} and work(r)["learn"] == len(x("due", at=24 * 30)["due"]) > 0
