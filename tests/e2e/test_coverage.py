"""What nobody watches: packages of the projects, skills and claims (E2E-44, CUR-10). All projects here are invented."""
import json
import subprocess
import sys
from pathlib import Path

import jsonschema
from test_candidates import A, B, C, LOG, PKG, lib  # noqa: F401
from test_dashboards import set_
from test_project import folder, npm, project, uv
from test_refresh import DOC, put
from test_refresh_schedule import clock
from test_run import SCHEMA

OWN = 'version = 1\n\n[[package]]\nname = "shop"\nversion = "1.0"\nsource = {{ {how} = "." }}\ndependencies = [{{ name = "httpx" }}]\n\n[package.optional-dependencies]\nfast = [{{ name = "Orjson" }}]\n\n[package.dev-dependencies]\ndev = [{{ name = "pytest" }}]\n'


def coverage(brain, *args, at=0):
    r = brain("schedule", "coverage", *args, env=clock(at))
    jsonschema.validate(r, {"$ref": "#/$defs/CoverageReport", **SCHEMA})
    return r


def lock(how="editable", **versions):
    """A lock file of uv with the project itself. It names three packages; all others come with them."""
    return OWN.format(how=how) + uv({"httpx": "0.27.2", "orjson": "3.0.0", "pytest": "9.0.0", "anyio": "4.0.0", "idna": "3.0", **versions}).partition("\n\n")[2]


def packages(brain, *args, **more):
    return {x["package"][9:]: (x["watched"], x["why"], x["changelog"]) for x in coverage(brain, *args, **more)["packages"]}


def test_e2e_44_what_nobody_watches(lib, site):  # noqa: F811
    project(lib, "shop", **{"uv.lock": lock()})
    project(lib, "other", **{"uv.lock": lock("virtual", httpcore="1.0.0")})
    needs = lib("learner", "competency", "add", "Send requests through another server", "--requires", C)["competency_id"]
    free = lib("learner", "competency", "add", "Explain a pool")["competency_id"]
    r = coverage(lib)
    # only what a project names itself is a line. The project itself is not counted.
    assert {x["package"]: x["projects"] for x in r["packages"]} == {PKG: ["other", "shop"], "pkg:pypi/orjson": ["other", "shop"], "pkg:pypi/pytest": ["other", "shop"]} and r["other_packages"] == 3
    assert packages(lib) == {"httpx": (False, "no_schedule", False), "orjson": (False, "no_source", False), "pytest": (False, "no_source", False)}
    assert {x["competency_id"]: (x["watched"], x["why"], x["claims"]) for x in r["skills"]} == {needs: (False, "claims_not_monitored", [C]), free: (False, "no_claims", [])}
    assert r["claims"]["monitored"] == 0 and r["claims"] == lib("schedule", "list")["claims"]
    # a source that would help more than one gap is one line
    tips = {x["doc_id"]: (x["claims"], x["packages"]) for x in r["suggest"]}
    assert tips[lib.doc] == ([A, B, C], [PKG]) and tips[lib.logdoc] == ([], [PKG]) and len(tips) == 3
    lib("schedule", "set", "weekly", lib.doc)
    lib("refresh", lib.doc)
    assert packages(lib)["httpx"] == (True, None, False)  # the documentation only
    r = coverage(lib)
    assert {x["competency_id"]: x["watched"] for x in r["skills"]} == {needs: True, free: False} and lib.logdoc not in {x["doc_id"] for x in r["suggest"]}
    lib("schedule", "set", "weekly", lib.logdoc)
    assert packages(lib)["httpx"] == (True, None, True) and next(x for x in coverage(lib)["packages"] if x["package"] == PKG)["last_checked_at"]
    assert packages(lib, at=9)["httpx"] == (False, "overdue", False)  # a schedule that nobody follows watches nothing


def test_which_packages_a_project_names_itself(web):
    dev = {"": {"name": "shop", "dependencies": {"a": "^1", "short": "npm:@x/real@1"}, "devDependencies": {"b": "1"}}}
    project(web, "web", **{"package-lock.json": npm({**dev, "node_modules/a": {"version": "1.0.0"}, "node_modules/short": {"name": "@x/real", "version": "1.0.0"}, "node_modules/b": {"version": "1.0.0"}, "node_modules/c": {"version": "1.0.0"}})})
    r = coverage(web)
    assert ({x["package"] for x in r["packages"]}, r["other_packages"]) == ({"pkg:npm/a", "pkg:npm/@x/real", "pkg:npm/b"}, 1)
    old = {"lockfileVersion": 1, "dependencies": {"z": {"version": "1.0.0"}}}
    project(web, "old", **{"package-lock.json": json.dumps(old)})
    project(web, "none", **{"uv.lock": uv({"z": "1.0"})})
    r = coverage(web)
    assert (r["not_clear"], r["scan_again"], len(r["packages"])) == (["none", "old"], [], 3)  # not in the numbers, and it says so
    # a scan of an older version of brain has no such data
    set_(web, "UPDATE meta SET value=json_remove(value, '$.direct') WHERE key LIKE 'project:%'")
    r = coverage(web)
    assert (r["not_clear"], r["scan_again"], r["packages"]) == ([], ["none", "old", "web"], [])
    web("project", "scan")
    assert coverage(web)["scan_again"] == [] and len(coverage(web)["packages"]) == 3


def test_output_for_people_and_private_sources(web, site):
    assert coverage(web)["packages"] == [] and folder(web, "empty", {})
    project(web, "shop", **{"uv.lock": lock()})
    doc = web("ingest", put(site, LOG, "/CHANGELOG.md"), "--subject", PKG, "--sensitivity", "private", "--title", "Mine")["doc_id"]
    say = lambda *a: subprocess.run([Path(sys.executable).parent / "brain", "schedule", "coverage", *a], capture_output=True, text=True, env=web.env, check=True).stdout
    out = say()
    assert "0 of 3 packages that your projects name are watched" in out and "NOT WATCHED pkg:pypi/pytest (shop): no stored source is about it" in out and "2 more packages" in out
    assert f"A SCHEDULE WOULD HELP {PKG}: brain schedule set weekly {doc} (private)" in out and "Mine" not in out and "Mine" in say("--private")
    note = web("ingest", web.file("n.md", "# Notes\n\nSome words of my own about this.\n"), "--subject", "pkg:pypi/pytest")["doc_id"]
    assert packages(web)["pytest"] == (False, "no_web_source", False) and note not in say()
    page = web("ingest", put(site, DOC, "/guide"))["doc_id"]
    web("project", "map", page, "pkg:pypi/orjson")  # the user says what it is about
    assert packages(web)["orjson"] == (False, "no_schedule", False)
