"""Which claims can a source change affect? One rule for lost words, and answers of a model that the user decides about (E2E-15, first half)."""
import json
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from test_claims import claims
from test_refresh import DOC, POOL, WAIT, changes, put, run
from test_run import SCHEMA, Wiki

A, B, C, D, E = "clm-aaaaaaaa", "clm-bbbbbbbb", "clm-cccccccc", "clm-dddddddd", "clm-eeeeeeee"
PROXY = "Pass the `proxies` argument to send all requests to another server."
BASE = {**DOC, "Proxies": PROXY}
PKG = "pkg:pypi/httpx"
LOG = "# Changelog\n\n## 0.27.0\n\n* The `retries` argument works again.\n"
NEW = LOG.replace("## 0.27.0", "## 0.28.0\n\n* The deprecated `proxies` argument has now been removed.\n\n## 0.27.0")
GONE = "The deprecated `proxies` argument has now been removed."


def claim(wiki, key, quote, note=1, applies="", text="A statement.", rev=None):
    return f"- {text}[^{note}] [class:: sourced] {f'[applies:: {applies}] ' if applies else ''}^{key}\n\n[^{note}]: [[{rev or wiki.rev}|S]] — \"{quote}\""


@pytest.fixture
def lib(web, site):
    """Documentation and a changelog of one package. The wiki cites only the documentation. One claim is about another package."""
    w = Wiki(web)
    web.url, web.log = put(site, BASE), put(site, LOG, "/CHANGELOG.md")
    w.rev = web("ingest", web.url, "--subject", PKG)["rev_id"]
    web.logdoc = web("ingest", web.log, "--subject", PKG)["doc_id"]
    other = web("ingest", put(site, DOC, "/other.md"), "--subject", "pkg:pypi/other")["rev_id"]
    w.add(0, "\n\n".join([claim(w, A, WAIT), claim(w, B, POOL, 2), claim(w, C, PROXY, 3, f"{PKG} >=0.18,<0.28"), claim(w, D, POOL, 4, rev=other)]), "ingest", "--source", w.rev)
    web.w, web.doc = w, w.rev[:-3]
    return web


def compare(brain, *args):
    r = brain("change", "compare", *args)
    jsonschema.validate(r, {"$ref": "#/$defs/ComparisonTask", **SCHEMA})
    return r


def propose(brain, task, code=0, change=lambda v: v, **alarms):
    """`unaffected` for each claim that is not in `alarms`."""
    v = [{"claim_id": x["claim_id"], "verdict": "unaffected", "reason": "It is still so"} | alarms.get(x["claim_id"][4:], {}) for x in task["claims"]]
    data = {"contract": "ComparisonResult/1", "task": task["task"], "verdicts": change(v)}
    if not code:
        jsonschema.validate(data, {"$ref": "#/$defs/ComparisonResult", **SCHEMA})
    r = brain("change", "propose", brain.file("answers.json", json.dumps(data)), "--model", "some-model", code=code)
    if "error" in r:
        return r["error"]
    jsonschema.validate(r, {"$ref": "#/$defs/ProposalResult", **SCHEMA})
    return r


def waiting(brain, *args):
    return {k: [(x["reasons"] and x["reasons"][0].split(":")[0], x.get("opinion", {}).get("verdict")) for x in v["candidates"]] for k, v in claims(brain.w, "list", "--recheck", *args).items()}


def decide(brain, key, verdict, code=0):
    r = brain("change", "decide", key, verdict, "--reason", "I read it", code=code)
    return r["error"]["code"] if "error" in r else r["claims"][0]


def test_e2e_15_a_model_compares_and_the_user_decides(lib, site):
    assert compare(lib) == {"contract": "ComparisonTask/1", "ok": True, "task": None, "about": None, "changes": [], "claims": [], "hidden": [], "other": [],
                            "untrusted_fields": ["title", "section", "url", "quote", "untrusted_old", "untrusted_new"]}
    put(site, NEW, "/CHANGELOG.md")
    x = run(lib, lib.logdoc)["changed"][0]
    log = x["to_rev"]
    # the quotes are still in the documentation, so the rule is silent. The program says that nobody compared the claims yet.
    assert (x["recheck"], x["to_compare"]) == ([], 3) and waiting(lib) == {} and lib("claim", "list", "--recheck")["to_compare"] == 3
    t = compare(lib)
    assert (t["about"], [c["claim_id"] for c in t["claims"]], t["hidden"], t["other"]) == (PKG, [A, B, C], [], [])
    assert [(s["section"], s["tier"]) for s in t["changes"][0]["sections"]] == [("0.28.0", "added")] and GONE in t["changes"][0]["sections"][0]["untrusted_new"]
    assert (t["claims"][2]["applies"], t["claims"][2]["quotes"]) == (">=0.18,<0.28", [{"rev_id": lib.w.rev, "quote": PROXY}])
    assert compare(lib, PKG) == compare(lib, lib.logdoc) == t
    r = propose(lib, t, cccccccc={"verdict": "affected", "rev": log, "quote": GONE, "reason": "It is removed"}, aaaaaaaa={"verdict": "uncertain", "rev": log})
    assert (r["affected"], r["uncertain"], r["unaffected"], r["left"]) == ([C], [A], 1, 0)
    assert waiting(lib) == {A: [([], "uncertain")], C: [([], "affected")]} and lib("claim", "list")["to_compare"] == 0
    one = claims(lib.w, "show", C)[C]
    assert one["state"] == "current" and one["candidates"][0]["section"] == "0.28.0" and one["candidates"][0]["opinion"] == {"verdict": "affected", "by": "some-model", "rationale": f'It is removed "{GONE}"'}
    assert changes(lib, "list")["changes"][0]["recheck"] == [A, C]
    assert compare(lib)["task"] is None and propose(lib, t, code=4)["code"] == "BRAIN_E_TASK_CHANGED"
    # only the user changes the state
    assert decide(lib, B, "affected", code=4) == "BRAIN_E_NO_CANDIDATE" and decide(lib, "clm-zzzzzzzz", "affected", code=1) == "BRAIN_E_CLAIM_UNKNOWN"
    assert decide(lib, A, "uncertain")["candidates"][0]["opinion"]["by"] == "user"  # nobody knows yet, so it stays
    assert decide(lib, A, "unaffected")["recheck"] is False
    x = decide(lib, C, "affected")
    assert x["recheck"] and x["candidates"] == [] and [h["new_state"] for h in x["history"]] == ["current", "under_review"]
    assert claims(lib.w, "set", C, "current")[C]["recheck"] is False and waiting(lib) == {}
    assert lib("doctor")["findings"] == []


def test_answers_that_are_not_usable(lib, site):
    put(site, NEW, "/CHANGELOG.md")
    log, t = run(lib, lib.logdoc)["changed"][0]["to_rev"], compare(lib)
    alarm = {"verdict": "affected", "rev": log, "quote": GONE}
    for text, args in {f"{B}: no answer": {"change": lambda v: [x for x in v if x["claim_id"] != B]}, "two answers": {"change": lambda v: v + v[:1]}, "not in the task": {"change": lambda v: v + [{**v[0], "claim_id": D}]},
                       "needs a verdict": {"cccccccc": {"verdict": "maybe"}}, "and a reason": {"cccccccc": {"reason": " "}}, "`rev` must be": {"cccccccc": {**alarm, "rev": lib.w.rev}},
                       "`quote` must be": {"cccccccc": {**alarm, "quote": GONE.replace("now ", "")}}, "at least 25": {"cccccccc": {**alarm, "quote": "has now been"}}}.items():
        e = propose(lib, t, code=1, **args)
        assert e["code"] == "BRAIN_E_ANSWER_INVALID" and text in e["message"], (text, e)
    assert lib("change", "propose", lib.file("x.json", "[]"), "--model", "m", code=1)["error"]["code"] == "BRAIN_E_ANSWER_INVALID"
    assert lib.sql("SELECT count(*) FROM claim_impact") == [(0,)] and compare(lib) == t
    lib.w.add(1, claim(lib.w, E, POOL))  # one more claim: the old task is not complete any more
    assert propose(lib, t, code=4)["code"] == "BRAIN_E_TASK_CHANGED" and len(compare(lib)["claims"]) == 4


def test_lost_words_wait_for_the_user(lib, site):
    put(site, {**BASE, "Pools": "Ten.", "Notes": "Some kind words about the history of this library."})
    new = run(lib, lib.doc)["changed"][0]["to_rev"]
    assert waiting(lib) == {B: [("quote_gone", None)]}  # other words in another section are nothing for a rule
    t = compare(lib)
    assert {s["section"]: s["tier"] for s in t["changes"][0]["sections"]} == {"Pools": "signal", "Notes": "prose"}
    propose(lib, t)
    assert waiting(lib) == {B: [("quote_gone", "unaffected")]}  # a model cannot close it
    text = subprocess.run([Path(sys.executable).parent / "brain", "claim", "list", "--recheck"], capture_output=True, text=True, env=lib.env).stdout
    assert "MAY BE AFFECTED" in text and "some-model says unaffected" in text
    # an error page comes and goes
    put(site, "# Oops\n\nWe could not find what you wanted to see. Please go home.\n")
    run(lib, lib.doc)
    assert set(waiting(lib)) == {A, B, C}
    put(site, BASE)
    run(lib, lib.doc)
    assert waiting(lib) == {}  # all words are back, also those that a model had an opinion about
    put(site, {**BASE, "Timeouts": "Nine."})
    last = run(lib, lib.doc)["changed"][0]["to_rev"]
    assert set(waiting(lib)) == {A} and new != last


def test_alarms_are_sorted_and_none_is_hidden(lib, site):
    read = lambda: [(x["claim_id"], x["read"]) for x in lib("claim", "list", "--recheck")["claims"]]
    lines = lambda: subprocess.run([Path(sys.executable).parent / "brain", "claim", "list", "--recheck"], capture_output=True, text=True, env=lib.env).stdout
    todo = lambda: {x["what"]: x["count"] for x in lib("dashboards")["pages"][0]["attention"]}
    put(site, {"Timeouts": "Nine.", "Pools": "Ten.", "Proxies": "Other words."})
    new = run(lib, lib.doc)["changed"][0]["to_rev"]
    assert read() == [(A, "first"), (B, "first"), (C, "first")] and "READ LATER" not in lines()  # no model has read the change
    propose(lib, compare(lib), bbbbbbbb={"verdict": "uncertain", "rev": new})
    assert read() == [(B, "first"), (A, "later"), (C, "later")]
    text = lines()
    assert text.index(B) < text.index("READ LATER, 2") < text.index(A) < text.index(C) and "2 of 29" in text
    assert (todo()["decide_claims"], todo()["later_claims"]) == (1, 2)
    page = (lib.vault / "dashboards/knowledge.md").read_text()
    assert "**Read later.**" in page and page.index("Your decision is needed") < page.index(B) < page.index("Read later") < page.index(A)
    assert claims(lib.w, "show", A)[A]["read"] == "later" and claims(lib.w, "show", D)[D]["read"] is None
    assert claims(lib.w, "set", A, "under_review")[A]["read"] == "first" and (todo()["decide_claims"], todo()["later_claims"]) == (2, 1)  # the user looks at it already
    assert claims(lib.w, "set", A, "current")[A]["read"] == "later"
    # a newer change that no model has read moves them back
    put(site, NEW, "/CHANGELOG.md")
    log = run(lib, lib.logdoc)["changed"][0]["to_rev"]
    assert {r for _, r in read()} == {"first"} and "later_claims" not in todo()
    propose(lib, compare(lib), cccccccc={"verdict": "affected", "rev": log, "quote": GONE})
    assert read() == [(B, "first"), (C, "first"), (A, "later")]  # one alarm of a model is sufficient
    # the user decides about each of them in the same way
    assert decide(lib, A, "affected")["read"] == "first" and decide(lib, B, "unaffected")["read"] is None and read() == [(A, "first"), (C, "first")]


def test_a_task_leaves_out_long_equal_parts(lib, site):
    rows = [f"- Setting number {n} has its own words." for n in range(40)]
    long = lambda **new: "\n".join(new.get(f"r{n}", r) for n, r in enumerate(rows))
    page = lambda text, few="- One.\n- Two.\n- Three.": {**DOC, "Settings": text, "Few": few}
    doc = lib("ingest", put(site, page(long()), "/long.md"), "--subject", PKG)["doc_id"]
    lib.w.add(1, claim(lib.w, E, rows[30][2:], rev=doc + ".r1"))
    put(site, page(long(r10="- Setting ten is removed.", r12="", r39="- The last one needs a password now."), "- One.\n- Two.\n- Four."), "/long.md")
    new = run(lib, doc)["changed"][0]["to_rev"]
    parts = {s["section"]: s for c in compare(lib)["changes"] for s in c["sections"]}
    old, now = (parts["Settings"][k].split("\n") for k in ("untrusted_old", "untrusted_new"))
    assert parts["Settings"]["cut"] and not parts["Few"]["cut"] and "- One." in parts["Few"]["untrusted_new"]
    assert {rows[10], rows[12], rows[39]} <= set(old) and {"- Setting ten is removed.", "- The last one needs a password now."} <= set(now)  # each change is there
    assert {rows[n] for n in (7, 8, 9, 11, 13, 14, 15, 36, 37, 38)} <= set(old) & set(now) and not {rows[n] for n in (6, 16, 30, 35)} & set(old + now)
    gaps = [int(x.split()[0][1:]) for x in now if x.endswith("without a change are not shown]")]
    assert len(gaps) == 2 and gaps[-1] == 20 and [x for x in old if x.startswith("[")] == [x for x in now if x.startswith("[")]
    # an answer can quote what is shown
    r = propose(lib, compare(lib), eeeeeeee={"verdict": "affected", "rev": new, "quote": "The last one needs a password now."})
    assert r["affected"] == [E]


def test_a_new_form_of_a_quote_is_no_alarm(lib, site):
    """Found with a real release: `_merged_` became `*merged*`, and another section of the page changed. The claim was shown first, without a reason."""
    quote = next(e["quote"] for e in claims(lib.w, "show", B)[B]["evidence"])
    word = quote.split()[1]
    pools = BASE["Pools"].replace(quote, quote.replace(word, f"_{word}_", 1))
    assert pools != BASE["Pools"]
    put(site, {**BASE, "Pools": pools, "Timeouts": "Nine."})
    new = run(lib, lib.doc)["changed"][0]["to_rev"]
    assert set(waiting(lib)) == {A} == set(claims(lib.w, "list", "--recheck"))
    assert {c["claim_id"] for c in compare(lib)["claims"]} >= {A, B}  # a model still sees it, and its answer counts
    propose(lib, compare(lib), bbbbbbbb={"verdict": "uncertain", "rev": new})
    assert claims(lib.w, "show", B)[B]["read"] == "first"
    put(site, {**BASE, "Pools": "Ten.", "Timeouts": "Nine."})  # later the words are really gone
    run(lib, lib.doc)
    assert B in waiting(lib)


def test_several_sources_and_newer_claims(lib, site):
    put(site, {**BASE, "Proxies": "Use `proxy` to send all requests to another server.", "Old": "Older versions had a `proxies` argument for this."})
    doc = run(lib, lib.doc)["changed"][0]["to_rev"]
    put(site, NEW, "/CHANGELOG.md")
    log = run(lib, lib.logdoc)["changed"][0]["to_rev"]
    put(site, {**DOC, "Pools": "Ten."}, "/other.md")
    run(lib, "http://" + site.host + "/other.md")
    # these claims were written with the new texts in view
    lib.w.add(1, claim(lib.w, E, GONE, rev=log))
    t = compare(lib)
    assert (t["about"], [x["to_rev"] for x in t["changes"]], [x["claim_id"] for x in t["claims"]], t["other"]) == (PKG, [doc, log], [A, B, C], ["pkg:pypi/other"])
    assert [x["claim_id"] for x in compare(lib, "pkg:pypi/other")["claims"]] == [D]
    r = propose(lib, t, cccccccc={"verdict": "affected", "rev": log, "quote": GONE})
    assert r["left"] == 1 and compare(lib)["about"] == "pkg:pypi/other"
    c = claims(lib.w, "show", C)[C]["candidates"]
    assert [(x["to_rev"], x["reasons"] != [], x["opinion"]["verdict"], x["opinion"]["rationale"].split(" ")[0]) for x in c] == [(doc, True, "unaffected", "see"), (log, False, "affected", "It")]
    # new evidence closes what came before it
    w = lib.w
    w.begin()
    p = w.w / "concepts/p0.md"
    w.run("commit", "-m", "new", w.edit("concepts/p0.md", p.read_text().replace(f'[^3]: [[{w.rev}|S]] — "{PROXY}"', f'[^3]: [[{log}|S]] — "{GONE}"')), w.log("new"))
    assert C not in waiting(lib)


def test_private_texts_are_not_given_to_a_model(web, site):
    w = web.w = Wiki(web)
    url = put(site, DOC)
    w.rev = web("ingest", url, "--sensitivity", "private")["rev_id"]
    w.add(0, claim(w, B, POOL), "ingest", "--source", w.rev)
    put(site, {**DOC, "Pools": "Never use 77 of them in one go."})
    new = run(web, w.rev[:-3])["changed"][0]["to_rev"]
    t = compare(web)
    assert (t["task"], t["claims"], t["changes"], t["hidden"]) == (None, [], [], [new]) and "77 of them" not in json.dumps(t)
    hidden = claims(w, "list", "--recheck")[B]["candidates"][0]
    assert (hidden["section"], hidden["reasons"]) == ("(hidden)", ["quote_gone"]) and web("claim", "list")["to_compare"] == 1
    t = compare(web, "--private")
    propose(web, t, bbbbbbbb={"verdict": "affected", "rev": new, "quote": "Never use 77 of them in one go."})
    assert "77 of them" not in json.dumps(claims(w, "list", "--recheck")) and "77 of them" in json.dumps(claims(w, "list", "--recheck", "--private"))
