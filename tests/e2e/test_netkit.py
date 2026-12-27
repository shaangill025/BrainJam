"""The library `netkit` with known truth (FX-SYN, docs/20), and its change from 2.4 to 3.1 through the real program (E2E-14, 15, 17, 20)."""
import json
import re
import subprocess
import sys

import pytest
from conftest import ROOT
from test_candidates import claim, compare
from test_learner import RUBRIC, Learner
from test_project import cmd, state
from test_refresh import changes, put
from test_refresh_schedule import clock
from test_run import Wiki
from test_schedule import DAY

HERE = ROOT / "experiments/netkit"
TRUTH, ANSWERS = (json.loads((HERE / f"{n}.json").read_text()) for n in ("truth", "answers"))
OLD, NEW = TRUTH["versions"]
ITEMS, SKILLS, CLAIMS = TRUTH["items"], TRUTH["expected"], ANSWERS["claims"]
PAGES = ["client.md", "authentication.md", "pagination.md", "proxy.md"]
PKG = TRUTH["package"]
AFTER = 9 * DAY  # hours from today: the user decides


def page(version, name):
    return (HERE / version / ("" if name == "CHANGELOG.md" else "docs") / name).read_text()


def rows(title):
    """The rows of the tables in one part of docs/20."""
    part = (ROOT / "docs/20-architecture-4-validation-experiment.md").read_text().split(title, 1)[1].split("\n#", 1)[0]
    return [[c.strip() for c in line.strip("|").split("|")] for line in part.split("\n") if line.startswith("|")][2:]


# ---- the truth

@pytest.mark.parametrize("version", [OLD, NEW])
def test_the_code_behaves_as_the_truth_says(version):
    r = subprocess.run([sys.executable, "-I", HERE / "probe.py", version], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and not r.stderr, r.stderr
    assert json.loads(r.stdout) == {"version": version, **{k: i["code"][version] for k, i in ITEMS.items()}, **{k: v[version] for k, v in TRUTH["also"].items()}}


def test_the_documents_say_what_the_truth_says():
    """Also where they are wrong on purpose: the words are there, and they differ from the code."""
    for k, i in ITEMS.items():
        for v in (OLD, NEW):
            d = i["documentation"][v]
            assert d["words"] in page(v, d["page"]), (k, v)
            assert (d["says"] == i["code"][v]) is i["documentation_right"][v], (k, v)
        changed = i["code"][OLD] != i["code"][NEW]
        assert changed is (i["truth"] == "affected") is bool(i["changelog"]), k
        assert (i["truth"] == "documentation error") is (not changed and not all(i["documentation_right"].values())), k
        if i["changelog"]:
            assert i["changelog"] in page(NEW, "CHANGELOG.md") and i["changelog"] not in page(OLD, "CHANGELOG.md")
    assert [k for k, i in ITEMS.items() if not i["documentation_right"][NEW]] == ["session", "proxy"]
    section = lambda v: page(v, "client.md").split("## Sessions")[1].split("## Streaming")[0]
    assert section(OLD) == section(NEW)  # only the changelog knows that `session` is gone
    log = page(NEW, "CHANGELOG.md").split("## 3.1")[1].split("## 2.4")[0].lower()
    assert not [w for w in ("proxy", "token", "cursor", "pagination") if w in log]
    for e in TRUTH["cosmetic"]["edits"]:
        assert e["section"] in page(NEW, e["page"])
        if e["kind"] == "typing":
            assert e["old"] in page(OLD, e["page"]) and e["old"] not in page(NEW, e["page"]) and e["new"] in page(NEW, e["page"])


def test_the_truth_is_the_table_of_the_design():
    """Nobody can change an expected result here without a change of the design document."""
    assert rows("### FX-SYN") == [i["doc20"] for i in [*list(ITEMS.values())[:5], TRUTH["cosmetic"], ITEMS["proxy"]]]
    assert rows("## 6. Expected result") == [s["doc20"] for s in SKILLS.values()]
    for s in SKILLS.values():
        name, level, status, session = s["doc20"]
        assert (level == "not assessed" if s["level"] is None else level == str(s["level"])) and (session == "Yes") is s["session"] and s.get("assisted_only", False) is ("assisted only" in name)
        assert s["status"] in status.lower()
    assert all(a["verdict"] == {"affected": "affected", "unaffected": "unaffected", "documentation error": "uncertain"}[ITEMS[k]["truth"]] for k, a in CLAIMS.items() if k in ITEMS)


def test_the_projects_work_with_their_version(site):
    for path in ("/one", "/two"):
        site.add(path, "ok")

    def start(project, version):
        r = subprocess.run([sys.executable, HERE / "projects" / project / "app.py", f"http://{site.host}"], capture_output=True, text=True, timeout=60, env={"PYTHONPATH": str(HERE / version), "PYTHONDONTWRITEBYTECODE": "1"})
        return r.stdout.split() or r.stderr.strip().split("\n")[-1]
    assert start("alpha", OLD) == start("beta", NEW) == start("gamma", OLD) == ["200", "200"]
    assert "Session" in start("alpha", NEW)
    assert {p.name for p in (HERE / "projects").iterdir()} == set(TRUTH["projects"])
    for name, version in TRUTH["projects"].items():
        lock = (HERE / "projects" / name / "uv.lock").read_text()
        assert re.findall(r'name = "netkit"\nversion = "(.*)"', lock) == ([version] if version else [])


# ---- the change

def climb(x, k, skill):
    """The answers that give the level of the design."""
    n, claims = skill["level"], [CLAIMS[r]["claim"] for r in skill["requires"]]
    if skill.get("assisted_only"):
        return x.answer(x.item(competency_id=k, claims=claims, at=-30 * DAY), x.session(at=-30 * DAY), assistance="hinted", at=-30 * DAY)
    for day, form in list(zip((-40, -30, -20, -12), ("apply", "explain", "teach", "transfer")))[:{None: 0, 3: 1, 4: 2, 5: 4}[n]]:
        at = day * DAY
        if form in ("apply", "transfer"):
            x.answer(x.item(form, competency_id=k, claims=claims, at=at), x.session(at=at), at=at)
        else:
            x.judged(x.item(form, competency_id=k, claims=claims, criteria=RUBRIC, at=at), x.session(at=at), at=at)


def learn(web, site, sources, skills):
    """The wiki, the skills and the projects of a person who learned netkit 2.4. The sources are stored in this order."""
    w, docs = Wiki(web), {}
    for name in sources:
        docs[name] = web("ingest", put(site, page(OLD, name), f"/netkit/{name}"), "--subject", PKG)["doc_id"]
        web("schedule", "set", "weekly", docs[name])
    for n, name in enumerate(p for p in PAGES if p in docs):
        mine = [c for k, c in CLAIMS.items() if (ITEMS[k]["documentation"][OLD]["page"] if k in ITEMS else "client.md") == name]
        w.add(n, "\n\n".join(claim(w, c["claim"], c["quote"], i, f"{PKG} >=2.4", c["statement"], docs[name] + ".r1") for i, c in enumerate(mine, 1)), "ingest", "--source", docs[name] + ".r1")
    x = Learner(web)
    x.env = lambda hour: clock(hour / 24)
    x.w, x.docs = w, docs
    x.skills = {name: x("competency", "add", SKILLS[name]["doc20"][0].replace("`", ""), *(a for r in SKILLS[name]["requires"] for a in ("--requires", CLAIMS[r]["claim"])), at=-50 * DAY)["competency_id"] for name in skills}
    for name, k in x.skills.items():
        climb(x, k, SKILLS[name])
    for name in TRUTH["projects"]:
        cmd(web, "add", HERE / "projects" / name)
    return x


def upgrade(x, site):
    """The site shows 3.1. A week later the program looks, and the fixed answers take the place of a model."""
    for name in x.docs:
        put(site, page(NEW, name), f"/netkit/{name}")
    r = x.b("refresh", "--due", env=clock(8))
    assert (len(r["changed"]), r["not_checked"]) == (len(x.docs), [])
    t = compare(x.b)
    given = {c["claim_id"] for c in t["claims"]}
    rows = [{"claim_id": a["claim"], "verdict": a["verdict"], "reason": a["reason"], **({"rev": x.docs[a["page"]] + ".r2", "quote": a["words"]} if "page" in a else {})} for a in CLAIMS.values() if a["claim"] in given]
    x.b("change", "propose", x.b.file("answers.json", json.dumps({"contract": "ComparisonResult/1", "task": t["task"], "verdicts": rows})), "--model", ANSWERS["model"], env=clock(8))
    return r


def decide(x, name, verdict=None, at=9):
    return x.b("change", "decide", CLAIMS[name]["claim"], verdict or CLAIMS[name]["verdict"], "--reason", "I read it", env=clock(at))


def status(x, at=AFTER + 1):
    found = {c["competency_id"]: c for c in x("status", at=at)["competencies"]}
    return {name: found[k] for name, k in x.skills.items()}


def queue(x):
    """{claim: read first or later}"""
    names = {c["claim"]: k for k, c in CLAIMS.items()}
    return {names[c["claim_id"]]: c["read"] for c in x.b("claim", "list", "--recheck")["claims"]}


def sessions(x, at=AFTER + 1):
    """{skill: its open check}"""
    names = {k: name for name, k in x.skills.items()}
    return {names[r["competency"]["competency_id"]]: r for r in x("recheck", "list", at=at)["rechecks"]}


def test_e2e_14_the_change_from_2_4_to_3_1(web, site):
    before = {name: state(HERE / "projects" / name) for name in TRUTH["projects"]}
    x = learn(web, site, [*PAGES, "CHANGELOG.md"], SKILLS)
    assert {n: s["demonstrated_level"] for n, s in status(x, 0).items()} == {n: s["level"] for n, s in SKILLS.items()}
    first = {d: (web.vault / f"raw/web/{d}.r1.md").read_bytes() for d in x.docs.values()}
    answers = {name: x("show", k)["attempts"] for name, k in x.skills.items()}
    upgrade(x, site)
    assert {d: (web.vault / f"raw/web/{d}.r1.md").read_bytes() for d in first} == first and web.sql("SELECT count(*) FROM revision") == [(2 * len(first),)]
    # what the rules see
    tiers = {name: {s["section"]: s["tier"] for s in changes(web, "show", d + ".r2")["changes"][0]["sections"]} for name, d in x.docs.items()}
    assert tiers["client.md"] == {"Timeouts": "signal", "Retries": "signal", "Streaming": "signal"} and tiers["CHANGELOG.md"] == {NEW: "added"}  # "Sessions" is not there
    assert tiers["authentication.md"] == {"Where to keep the token": "prose", "Example": "added"}  # the changes of form are not shown
    # an alarm for each real change and for the error in the documentation. "Later" are lost words without a new behaviour.
    assert {k for k, read in queue(x).items() if read == "first"} == {k for k, i in ITEMS.items() if i["truth"] != "unaffected"}
    assert {k for k, read in queue(x).items() if read == "later"} == {"pagination", "stream"}  # differs from E2, see experiments/netkit/README.md
    assert sessions(x) == {} and {s["currency"] for n, s in status(x).items() if n != "stream"} == {"no_known_change"}  # nobody decided yet
    # the verdicts of the user
    for name in queue(x):
        decide(x, name)
    now, checks = status(x), sessions(x)
    assert {n: s["demonstrated_level"] for n, s in now.items()} == {n: s["level"] for n, s in SKILLS.items()}  # E4: no level changes
    assert set(checks) == {n for n, s in SKILLS.items() if s["session"]}
    for name, s in SKILLS.items():
        if s["status"] == "review queue":
            assert queue(x) == {**queue(x), "proxy": "first"} and now[name]["currency"] == "no_known_change"  # the queue has it, the status does not say so
        else:
            assert now[name]["currency"] == s["status"], name
    for r in checks.values():  # E3
        assert (r["target_version"], r["urgency"]) == (NEW, "now")
        assert {p["name"]: p["result"] for p in r["projects"]} == {"alpha": "affects_upgrade", "beta": "affects_now", "gamma": "not_relevant"}
    assert checks["session"]["claims"][0]["to_rev"] == x.docs["CHANGELOG.md"] + ".r2"  # found through the changelog
    # a person ran the code: the document is wrong. The opinion of the model stays in the history.
    decide(x, "proxy", "unaffected", at=9.1)
    assert "proxy" not in queue(x) and {v for v, in web.sql("SELECT verdict FROM claim_impact WHERE claim_id=?", CLAIMS["proxy"]["claim"])} == {"candidate", "uncertain", "unaffected"}
    # relearning: the old rule does not lower the level, and the right answer for 3.1 closes the check
    k, key = x.skills["timeouts"], CLAIMS["timeout"]["claim"]
    for at, met in ((AFTER + 4, False), (AFTER + 6, True)):
        item = x.item("explain", competency_id=k, claims=[key], criteria=RUBRIC, at=at)
        r = x.judged(item, x.session(at=at), met, at=at + 0.1, purpose="reassessment", subject_version=NEW)["competencies"][0]
        assert (r["demonstrated_level"], r["currency"]) == (4, "no_known_change" if met else "needs_recheck")
    assert set(sessions(x, AFTER + 8)) == set(checks) - {"timeouts"}
    web("learner", "export", web.tmp / "export", env=x.env(AFTER + 8))
    exported = "".join(p.read_text() for p in (web.tmp / "export").rglob("*") if p.is_file())
    assert all(a["attempt_id"] in exported for old in answers.values() for a in old) and f'"{NEW}"' in exported
    assert {name: state(HERE / "projects" / name) for name in TRUTH["projects"]} == before


# An error of brain, not of this set: see experiments/netkit/README.md. `strict` tells us when it is corrected.
LAST_ONE = pytest.mark.xfail(strict=True, raises=AssertionError, reason="`change decide` takes the release from the change that it saw last, and a page without a version has none")


@pytest.mark.parametrize("sources", [["client.md", "CHANGELOG.md"], pytest.param(["CHANGELOG.md", "client.md"], marks=LAST_ONE)], ids=["changelog last", "changelog first"])
def test_the_order_of_the_sources_does_not_matter(web, site, sources):
    x = learn(web, site, sources, ["timeouts"])
    upgrade(x, site)
    decide(x, "timeout")
    r = sessions(x)["timeouts"]
    assert (r["target_version"], {p["name"]: p["result"] for p in r["projects"]}) == (NEW, {"alpha": "affects_upgrade", "beta": "affects_now", "gamma": "not_relevant"})
