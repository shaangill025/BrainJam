"""What uses an affected claim: pages, study files, questions and skills (E2E-15, CUR-06). The list gets empty when the places are corrected."""
import subprocess
import sys
from pathlib import Path

import jsonschema
from test_candidates import A, B, C, E, GONE, claim, lib  # noqa: F401
from test_recheck import NOW, decide, release, x  # noqa: F401
from test_run import SCHEMA, page


def effect(x, *args, code=0, at=NOW + 1):  # noqa: F811
    r = x.b("change", "effect", *args, env=x.env(at), code=code)
    if code:
        return r["error"]["code"].removeprefix("BRAIN_E_")
    jsonschema.validate(r, {"$ref": "#/$defs/EffectReport", **SCHEMA})
    return {k["claim_id"]: k for k in r["claims"]}


def places(r):
    return [(p["path"], p["how"]) for p in r["places"]]


def save(x, files, title="more"):  # noqa: F811
    """A run that writes these files."""
    w = x.b.w
    w.begin()
    for name, text in files.items():
        (x.b.vault / name).write_text(text)
    new = [Path(f).stem for f in files if f.startswith("wiki/") and f"[[{Path(f).stem}" not in w.read("index.md")]
    for n in new:
        w.index(n)
    return w.run("commit", "-m", title, *files, *(["wiki/index.md"] if new else []), w.log(f"{title}: {C}"))


def test_e2e_15_everything_that_uses_the_claim(x, site):  # noqa: F811
    v = x.b.vault
    (v / "notes/mine.md").write_text(f"My own words about [[p0#^{C}]].\n")
    save(x, {"wiki/concepts/p1.md": page(1, f"A client can use another server, see [[p0#^{C}|this]]. And [[p0]]."),
             "learning/guide.md": f"# Guide\n\nFirst read [[p0]].\n\nThen learn [[concepts/p0#^{C}|the argument]].\n",
             "learning/plan.md": "# Plan\n\n- Day 1: [[p0|Page]]\n- Day 2: [[p00]] and p0\n", "learning/other.md": f"# Other\n\n[[p0#^{A}]]\n"})
    free = x.item("explain", competency_id=x.k, claims=[], at=61)  # nobody knows what it asks
    x.item("explain", competency_id=x("competency", "add", "Size a pool", "--requires", B)["competency_id"], claims=[B], at=61)
    uses = [("wiki/concepts/p0.md", "claim"), ("learning/guide.md", "link"), ("wiki/concepts/p1.md", "link"), ("learning/plan.md", "page")]
    # before a verdict, the user can look at one claim
    r = effect(x, C)[C]
    assert places(r) == uses and (r["state"], r["affected_since"]) == ("current", None) and effect(x) == {}
    assert {q["item_id"]: (q["names_the_claim"], q["state"]) for q in r["questions"]} == {**dict.fromkeys(x.old, (True, "in_use")), free: (False, "in_use")}
    release(x, site, C)
    assert effect(x) == {} and effect(x, C)[C]["affected_since"] is None  # a model said so, but nobody decided
    decide(x, C)
    x.item("explain", competency_id=x.k, claims=[C], at=NOW + 0.5)  # a question about the new rule is not in the list
    r = effect(x)[C]
    assert places(r) == uses and r["state"] == "under_review" and r["reason"] == "I read it" and r["affected_since"]
    line = r["places"][1]
    assert C in (v / line["path"]).read_text().split("\n")[line["line"] - 1]
    assert {q["item_id"]: q["state"] for q in r["questions"]} == {**dict.fromkeys(x.old, "old_versions"), free: "in_use"}
    assert [(s["competency_id"], s["required"], s["currency"]) for s in r["skills"]] == [(x.k, True, "needs_recheck")]
    out = subprocess.run([Path(sys.executable).parent / "brain", "change", "effect"], capture_output=True, text=True, env={**x.b.env, **x.env(NOW + 1)}, check=True).stdout
    assert f"learning/guide.md:{line['line']} CHECK this line" in out and f"question {free}: IN USE" in out and "needs a new check" in out and "mine.md" not in out
    assert effect(x, "clm-zzzzzzzz", code=1) == "CLAIM_UNKNOWN"


def test_a_corrected_place_leaves_the_list(x, site):  # noqa: F811
    v, p0 = x.b.vault, "wiki/concepts/p0.md"
    save(x, {"learning/guide.md": f"# Guide\n\n[[p0#^{C}]]\n"})
    release(x, site, C)
    decide(x, C)
    # the new claim replaces the old one, which stays in the page with its versions
    text = (v / p0).read_text().rstrip("\n")
    new = claim(x.b.w, E, GONE, 9, text="The argument is gone.", rev=x.log).replace("[class:: sourced]", f"[class:: sourced] [supersedes:: {C}]")
    save(x, {p0: text + "\n\n" + new + "\n"}, "refresh")
    r = effect(x)[C]
    assert (r["state"], r["successor_id"], places(r)) == ("superseded", E, [("learning/guide.md", "link")])
    save(x, {"learning/guide.md": f"# Guide\n\n[[p0#^{E}]]\n"}, "guide")
    assert effect(x) == {} and places(effect(x, C)[C]) == [] and effect(x, E)[E]["places"][1]["path"] == "learning/guide.md"


def test_the_same_claim_with_new_words(x, site):  # noqa: F811
    release(x, site, C)
    decide(x, C)
    assert set(effect(x)) == {C}
    x.b("claim", "set", C, "current", env=x.env(NOW + 2))  # the user corrected the page
    assert effect(x) == {}
