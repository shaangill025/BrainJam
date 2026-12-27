"""The page of each registered project, and the decisions of the user that need a new look (E2E-19, BL-65). All projects here are invented."""
import json
import re
import sqlite3
from datetime import date, datetime, timedelta

import jsonschema
import pytest
from conftest import codes, table_rows
from test_candidates import A, B, C, D, E, GONE, NEW, PKG, claim, compare, lib, propose  # noqa: F401
from test_coverage import lock
from test_dashboards import EVIL, dump, set_
from test_learner import Learner
from test_project import cmd, folder, new_log, npm, project, state, text, uv
from test_recheck import climb, decide, release
from test_refresh import POOL, changes, put, run
from test_run import SCHEMA, page

BEFORE = "2026-01-05"  # a decision from before each verdict of these tests
AGAIN = "Decisions to examine again"


class Pages:
    def __init__(self, brain):
        self.b = brain

    def __call__(self, name=None):
        self.result = self.b("dashboards", "projects")
        jsonschema.validate(self.result, {"$ref": "#/$defs/DashboardResult", **SCHEMA})
        self.all = {p["details"]["name"]: p for p in self.result["pages"]}
        self.one = self.all[name] if name else next(iter(self.all.values()), None)
        for x in self.result["pages"]:
            table_rows((self.b.vault / x["path"]).read_text())
        self.text = (self.b.vault / self.one["path"]).read_text() if self.one else ""
        return self.text

    def part(self, title):
        found = re.search(rf"^## {title}\n(.*?)(?=^## |^<!-- )", self.text, re.S | re.M)
        return found[1] if found else None

    def rows(self, title):
        return {re.sub(r"\[\[[^\]|]*\\\|([^\]]*)\]\]", r"\1", r[0]): r[1:] for r in table_rows(self.part(title))}

    def decisions(self):
        return {d["text"]: ([(k["claim_id"], k["result"]) for k in d["examine_again"]], d["notes"]) for d in self.one["details"]["decisions"]}

    def todo(self):
        return {x["what"]: x["count"] for x in self.one["attention"]}


def write(brain, *lines, name="service", title="Service", where="wiki/projects"):
    """What the user writes with an editor."""
    p = brain.vault / where / f"{name}.md"
    p.parent.mkdir(exist_ok=True)
    p.write_text(page(20, "## Decisions\n\n" + "\n".join(lines), title).replace("type: concept", "type: project"))
    return p


@pytest.fixture
def p(lib):  # noqa: F811
    return Pages(lib)


def test_e2e_19_a_project_with_its_packages_changes_claims_skills_and_decisions(p, site):
    lib = p.b  # noqa: F811
    x = Learner(lib)
    x.k = x("competency", "add", "Send requests through another server", "--requires", C)["competency_id"]
    climb(x, x.k, [C])
    root = project(lib, "service", **{"uv.lock": lock(httpx="0.28.1"), "poetry.lock": "damaged ["})
    old = project(lib, "legacy", **{"uv.lock": lock()})
    kept = write(lib, f"- We send all requests through one server. It needs [[p0#^{C}]]. [decision:: {BEFORE}]", f"- The pool stays small, see [[p0#^{B}|the limit]]. [decision:: {BEFORE}]", "- We use Python. [decision:: 2026-01-05]", "- This line is no decision.")
    write(lib, f"- We wait with the upgrade: [[p0#^{C}]] [decision:: {BEFORE}]", name="legacy", title="Old service")
    before, words, folders = dump(lib), kept.read_bytes(), [state(root), state(old)]
    p("service")
    assert p.part(AGAIN).strip() == "None." and p.part("Other decisions").count("\n- ") == 3 and "names no claim" in p.part("Other decisions")
    rows = p.rows("Packages")
    assert rows["`pypi/httpx`"] == ["`0.28.1`", "**no**: its sources have no schedule"] and rows["`pypi/orjson`"] == ["`3.0.0`", "**no**: no stored source is about it"] and "`pypi/anyio`" not in rows and "3 more packages come with these" in p.part("Packages")
    assert "`poetry.lock`: damaged" in p.part("Not known") and "packages are not watched" in p.part("Not known") and p.todo() == {"not_read": 1}
    assert p.rows("Claims and skills")["A statement."][0] == "current" and "Send requests through another server" in p.part("Claims and skills")
    assert dump(lib) == before
    release(x, site, C)
    p("service")
    assert p.decisions()[f"We send all requests through one server. It needs {C}."] == ([], [f"a source change waits for your verdict on {C}"])  # a model said so, and nobody decided
    assert "waits for your verdict" in p.part("Open changes") and p.todo()["to_decide"] == 1 and "decisions" not in p.todo()
    # the user confirms the change
    decide(x, C)
    p("service")
    again = p.part(AGAIN)
    assert p.decisions() == {f"We send all requests through one server. It needs {C}.": ([(C, "affects_now")], []), "The pool stays small, see the limit.": ([], []), "We use Python.": ([], ["it names no claim, so `brain` cannot see a change"])}
    assert "**Examine again:** We send all requests through one server" in again and "Your reason: I read it" in again and "pkg:pypi/httpx＠0.28.0" in again and "This project: affected now" in again and "does not say that a decision is wrong" in again
    assert "**This project has the change now** (1):" in p.part("Open changes") and "you confirmed it for" in p.part("Open changes") and "a source changed, check again" in p.part("Claims and skills")
    assert p.todo() == {"decisions": 1, "changes_now": 1, "skills": 1, "not_read": 1} and "1 decision is to examine again" in text(lib, "dashboards", "projects")
    p("legacy")
    assert "with a later upgrade" in p.part(AGAIN) and "**Before you upgrade** (1):" in p.part("Open changes") and p.part("Other decisions") is None
    fits = {k["claim_id"]: k["fits"] for k in p.one["details"]["claims"]}
    assert fits[C] is True and p.all["service"]["details"]["claims"][[k["claim_id"] for k in p.all["service"]["details"]["claims"]].index(C)]["fits"] is False
    # brain changed no word of the user and nothing in the folders
    assert kept.read_bytes() == words and [state(root), state(old)] == folders and "wrong" not in p.text.replace("does not say that a decision is wrong", "")


def confirmed(p, site, since=None):
    lib = p.b  # noqa: F811
    put(site, NEW, "/CHANGELOG.md")
    log = run(lib, lib.logdoc)["changed"][0]["to_rev"]
    propose(lib, compare(lib), cccccccc={"verdict": "affected", "rev": log, "quote": GONE})
    lib("change", "decide", C, "affected", "--reason", "The argument is gone", *(["--since", since] if since else []))


def test_the_date_in_the_line_closes_it(p, site):
    project(p.b, "service", {"httpx": "0.28.1"})
    confirmed(p, site)
    ask = lambda when: (write(p.b, f"- We use one server. [[p0#^{C}]] [decision:: {when}]"), p("service"))[1] and next(iter(p.decisions().values()))
    today, minute = date.today(), datetime.now() + timedelta(minutes=1)
    assert ask(BEFORE)[0] and ask(today)[0]  # a day starts at midnight, so the verdict came later
    assert ask((datetime.now() - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M"))[0]
    while datetime.now() < minute.replace(second=0):  # the next full minute
        __import__("time").sleep(0.5)
    assert ask(minute.strftime("%Y-%m-%dT%H:%M")) == ([], [])
    # a date that cannot be right hides nothing
    for wrong in ("", "soon", "2026-13-40", today + timedelta(days=2), "9999-12-31", "0001-01-01", "20260105"):
        again, notes = ask(wrong)
        assert again and (len(notes) == 1 or wrong == "0001-01-01"), wrong


def test_a_newer_claim_a_removed_one_and_one_that_never_was(p, site):
    lib = p.b  # noqa: F811
    project(lib, "service", {"httpx": "0.28.1"})
    write(lib, f"- One. [[p0#^{C}]] [decision:: {BEFORE}]", f"- Two. [[p0#^clm-zzzzzzzz]] [decision:: {BEFORE}]", f"- Three. [[p1#^{E}]] [decision:: {BEFORE}]", f"- Four. [[p0#^{A}]] [[p0#^{C}]] [decision:: {BEFORE}]")
    lib.git("add", "-A"), lib.git("commit", "-qm", "mine", "--no-verify")
    lib.w.add(1, claim(lib.w, E, POOL, text="The new rule.").replace(f" ^{E}", f" [supersedes:: {C}] ^{E}"))
    p("service")
    one = p.decisions()
    assert one["One."] == ([], [f"{C} is superseded"]) and one["Two."] == ([], ["clm-zzzzzzzz is not in the list of claims"]) and one["Three."] == ([], [])
    # the source changes, and the user confirms it for the newer form: it counts for the decision about the old one too
    put(site, NEW, "/CHANGELOG.md")
    log = run(lib, lib.logdoc)["changed"][0]["to_rev"]
    propose(lib, compare(lib), eeeeeeee={"verdict": "affected", "rev": log, "quote": GONE})
    lib("change", "decide", E, "affected", "--reason", "Yes")
    p("service")
    assert {k: [c for c, _ in v[0]] for k, v in p.decisions().items()} == {"One.": [C], "Two.": [], "Three.": [E], "Four.": [C]}
    lib("claim", "set", E, "current")  # the state of the claim is not the answer about the decision
    p("service")
    assert p.decisions()["Three."][0]


def test_a_verdict_that_is_not_affected_changes_nothing(p, site):
    lib = p.b  # noqa: F811
    project(lib, "service", {"httpx": "0.28.1"})
    write(lib, f"- One. [[p0#^{C}]] [decision:: {BEFORE}]")
    put(site, NEW, "/CHANGELOG.md")
    log = run(lib, lib.logdoc)["changed"][0]["to_rev"]
    propose(lib, compare(lib), cccccccc={"verdict": "affected", "rev": log, "quote": GONE})
    for verdict in ("uncertain", "unaffected"):
        lib("change", "decide", C, verdict, "--reason", "I read it")
        p("service")
        assert p.decisions()["One."][0] == [] and p.part(AGAIN).strip() == "None."
    assert "2 more changed sections" not in p.text and "more changed section" in p.part("Open changes")  # nobody waits for it now


def test_where_a_decision_is_read(p):
    lib = p.b  # noqa: F811
    cmd(lib, "add", folder(lib, "x", {"uv.lock": uv({"httpx": "0.28.1"})}), "--name", "My/Service")
    line = lambda n: f"- Number {n}. [[p0#^{A}]] [decision:: {BEFORE}]"
    write(lib, line(1), "```", line(2), "```", f"`{line(3)}`", name="any", title="my/service")
    write(lib, line(4), name="other", title="Another one")
    write(lib, line(5), name="service", title="My/Service", where="wiki/concepts")  # not a page of a project
    outside = lib.file("outside.md", page(9, line(6), "My/Service"))
    (lib.vault / "wiki/projects/link.md").symlink_to(outside)
    p("My/Service")
    assert list(p.decisions()) == ["Number 1."] and [(f["code"], f["target"]) for f in p.result["findings"]] == [("PROJECT_PAGE_UNKNOWN", "wiki/projects/other.md")]
    assert re.fullmatch(r"dashboards/project-my-service-[a-z2-7]{8}\.md", p.one["path"])


def test_the_check_of_the_wiki_accepts_a_decision(p):
    lib = p.b  # noqa: F811
    w = lib.w
    w.begin()
    one = write(lib, f"- We use one server for everything here. [decision:: {BEFORE}] [[p0#^{C}]]", f"- We keep the old version until the summer. [[p0#^{A}]] [decision:: {BEFORE}]")
    w.index("service")
    r = w.run("commit", "-m", "decisions", "wiki/projects/service.md", "wiki/index.md", w.log("decisions"))
    assert r["ok"] and not [f for f in r["findings"] if "projects" in f["target"] and f["code"] != "PAGE_ORPHAN"], r["findings"]
    one.write_text(one.read_text() + "\nThe library has a limit that nobody explained in a source.\n")
    assert "NO_SOURCE" in codes(lib("wiki", "check"))  # a statement still needs one
    places = lib("change", "effect", C)["claims"][0]["places"]
    assert ("wiki/projects/service.md", "link") in {(x["path"], x["how"]) for x in places}


def test_no_private_text_no_path_no_secret_and_no_active_text(web, site):
    p = Pages(web)
    key = "ghp_" + "a" * 36
    root = folder(web, "hidden-folder", {"uv.lock": uv({"httpx": "0.27.0"}), "app.py": "PASSWORD = 'code-of-the-project'"})
    cmd(web, "add", root, "--name", "Evil [[x]] #tag | `= 1`")
    rev = new_log(web, site, "0.28.0 " + EVIL.replace("\\", ""))
    put(site, "# Secret plan\n\n## 0.27.0\n\n* An old private line of text.\n", "/p.md")
    doc = web("ingest", f"http://{site.host}/p.md" if "://" not in site.host else site.host, "--subject", PKG, "--sensitivity", "private", "--kind", "changelog")["doc_id"]
    put(site, "# Secret plan\n\n## 0.28.0 hidden heading\n\n* A new private line of text.\n\n## 0.27.0\n\n* An old private line of text.\n", "/p.md")
    run(web, doc)
    write(web, f"- {EVIL} [decision:: {BEFORE}]", f"- The key is {key}. [decision:: {BEFORE}]", f"- Bad date. [decision:: {EVIL.split(']]')[0]}]", name="e", title='"Evil [[x]] #tag | `= 1`"')
    page_text = p()
    everything = page_text + json.dumps(p.result)
    for x in ("Secret plan", "hidden heading", "private line", "hidden-folder", str(web.tmp), "code-of-the-project", key):
        assert x not in everything, x
    assert "(private source)" in page_text and changes(web, "show", rev)
    links = re.findall(r"\[\[([^\]|]+)\|", page_text)
    assert links and all(x.startswith(("wiki/projects/e", "raw/")) for x in links)
    rest = re.sub(r"\[\[[^\]]*\]\]|`[^`\n]*`|<!-- brain:\w+ -->|\*\*", "", page_text)
    assert not re.search(r"[<>`$]|%%|::|==|\[\[|(?<!^)(?<![# ])#\w|\]\(|https?://", rest.replace("[[page#^clm-…]]", "")), re.search(r"[<>`$]|%%|::|==|\[\[|https?://", rest)
    assert "\x1b" not in text(web, "dashboards")


def test_the_page_is_generated_safely(p, site):
    lib = p.b  # noqa: F811
    assert lib("dashboards", "projects")["pages"] == []
    project(lib, "service", {"httpx": "0.27.0"}), project(lib, "日本", {"httpx": "0.27.0"})
    p("service")
    assert len(p.all) == 2 and re.fullmatch(r"dashboards/project-[a-z2-7]{8}\.md", p.all["日本"]["path"]) and len(lib("dashboards")["pages"]) == 4
    assert lib.git("status", "--porcelain") == "" and "DASHBOARD_IN_GIT" not in codes(p.result)
    path = lib.vault / p.one["path"]
    path.write_text(p.text + "my words")
    p("service")
    assert "DASHBOARD_EDITED" in codes(p.result) and "my words" in (lib.vault / p.one["copy"]).read_text() and "changed this page by hand" in p.text
    r = cmd(lib, "remove", "service")
    assert r["pages_left"] == [p.one["copy"]] and not path.exists() and (lib.vault / p.all["日本"]["path"]).exists()  # only its own page goes
    path.symlink_to(lib.vault / "wiki/index.md")
    index = (lib.vault / "wiki/index.md").read_bytes()
    cmd(lib, "remove", "日本")
    assert (lib.vault / "wiki/index.md").read_bytes() == index and not (lib.vault / p.all["日本"]["path"]).exists()


def test_what_an_upgrade_brings_and_which_package_is_watched(web, site):
    p = Pages(web)
    project(web, "shop", **{"package-lock.json": npm({"": {"name": "shop", "dependencies": {"vite": "^5"}}, "node_modules/vite": {"version": "5.0.0"}, "node_modules/other": {"version": "1.0.0"}})})
    new_log(web, site, "6.0.0", "pkg:npm/vite")
    new_log(web, site, "4.0.0", "pkg:npm/vite", path="/y/CHANGELOG.md")
    doc = web.sql("SELECT doc_id FROM document WHERE canonical_url LIKE '%/x/%'")[0][0]
    p()
    x = p.one["details"]["changes"]
    assert [(c["version"], c["sections"]) for c in x["affects_upgrade"]] == [("6.0.0", 1)] and x["affects_now"] == [] and x["without_claim"] == {"affects_now": 1, "unknown": 0}
    assert "`npm/vite` 6.0.0" in p.part("Open changes") and "1 more changed section is" in p.part("Open changes") and p.rows("Packages")["`npm/vite`"][1].startswith("**no**")
    web("schedule", "set", "weekly", doc)
    web("refresh", doc)
    p()
    assert p.rows("Packages")["`npm/vite`"][1] == "yes" and "1 of 2 packages are not watched" in p.part("Not known")
    # after the upgrade the change is not open any more
    (web.tmp / "code/shop/package-lock.json").write_text(npm({"node_modules/vite": {"version": "6.0.0"}}))
    p()
    assert p.one["details"]["changes"]["affects_upgrade"]  # nothing changes before the user asks for a scan
    cmd(web, "scan")
    p()
    assert p.one["details"]["changes"]["affects_upgrade"] == [] and "None is known." in p.part("Open changes")


def test_a_project_without_a_lock_file_and_very_many_packages(ready):
    p = Pages(ready)
    root = folder(ready, "empty", {})
    cmd(ready, "add", root)
    assert "no lock file that `brain` can read" in p() and "No package is known." in p.text and "no lock file that brain can read" in text(ready, "project", "list")
    (root / "yarn.lock").write_text("# yarn lockfile v1\n\n" + "".join(f'p{i:04}@1:\n  version "1.0.0"\n' for i in range(3000)))
    cmd(ready, "scan")
    p()
    assert len(p.one["details"]["packages"]) == 3000 and len(p.rows("Packages")) == 101 and "… and 2900 more" in p.text and "does not say which packages" in p.text
    root.rename(ready.tmp / "away")
    cmd(ready, "scan")
    assert "The folder was not read: missing" in p()
