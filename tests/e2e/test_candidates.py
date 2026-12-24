"""Rules name the claims that a source change can affect. A person decides (E2E-15, first half)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest
from test_claims import claims
from test_refresh import DOC, POOL, WAIT, changes, put, run
from test_run import Wiki

A, B, C, D = "clm-aaaaaaaa", "clm-bbbbbbbb", "clm-cccccccc", "clm-dddddddd"
NOTE = "A slow server can need more time than this to answer."
PROXY = "Pass the `proxies` argument to send all requests to another server."
LOG = "# Changelog\n\n## 0.27.0 (21st February, 2024)\n\n### Fixed\n\n* The `retries` argument works again.\n\n## 0.14.0\n\n* Support for `limits` as a number.\n"
NEW = LOG.replace("## 0.27.0", """## 0.28.0 (28th November, 2024)

The 0.28 release is small.

* The deprecated `proxies` argument has now been removed.
* Users must verify their settings again.

## 0.27.0""", 1)


def claim(wiki, key, quote, note=1, applies="", text="A statement.", rev=None):
    return f"- {text}[^{note}] [class:: sourced] {f'[applies:: {applies}] ' if applies else ''}^{key}\n\n[^{note}]: [[{rev or wiki.rev}|S]] — \"{quote}\""


@pytest.fixture
def lib(web, site):
    """Documentation and a changelog of one package. The wiki cites only the documentation."""
    w = Wiki(web)
    web.url = put(site, {**DOC, "Timeouts": f"{WAIT} {NOTE}", "Proxies": PROXY})
    web.log = put(site, LOG, "/CHANGELOG.md")
    w.rev = web("ingest", web.url, "--subject", "pkg:pypi/httpx")["rev_id"]
    web.logdoc = web("ingest", web.log, "--subject", "pkg:pypi/httpx")["doc_id"]
    w.add(0, "\n\n".join([claim(w, A, WAIT), claim(w, B, POOL, 2), claim(w, C, PROXY, 3), claim(w, D, PROXY, 4, "pkg:pypi/httpx >=0.18,<0.28")]), "ingest", "--source", w.rev)
    web.w, web.doc = w, w.rev[:-3]
    return web


def reasons(brain, *args):
    return {k: [r.split(":")[0] for x in v["candidates"] for r in x["reasons"]] for k, v in claims(brain.w, "list", "--recheck", *args).items()}


def decide(brain, key, verdict, *args, code=0):
    r = brain("change", "decide", key, verdict, "--reason", "I read it", *args, code=code)
    return r["error"]["code"] if "error" in r else r["claims"][0]


def test_e2e_15_the_three_rules(lib, site):
    base = {**DOC, "Timeouts": f"{WAIT} {NOTE}", "Proxies": PROXY}
    assert reasons(lib) == {}
    # other words in the section of a quote: no candidate
    put(site, {**base, "Timeouts": f"{WAIT} {NOTE.replace('slow', 'busy')}"})
    assert run(lib, lib.doc)["changed"][0]["recheck"] == [] and reasons(lib) == {}
    # a new rule beside a quote that is still there
    put(site, {**base, "Timeouts": f"{WAIT} {NOTE.replace('can need', 'must not need')}"})
    x = run(lib, lib.doc)["changed"][0]
    assert x["recheck"] == [A] and reasons(lib) == {A: ["section_signal"]}
    # the changelog names an argument of a claim. The documentation still says the old thing, and the range of D ends before 0.28
    put(site, NEW, "/CHANGELOG.md")
    x = run(lib, lib.logdoc)["changed"][0]
    assert x["recheck"] == [C] and reasons(lib) == {A: ["section_signal"], C: ["changelog_term"]}
    one = claims(lib.w, "show", C)[C]["candidates"][0]
    assert one["effective_version"] == "0.28.0" and "proxies in 0.28.0" in one["reasons"][0] and "has now been removed" in one["reasons"][0]
    text = subprocess.run([Path(sys.executable).parent / "brain", "claim", "list", "--recheck"], capture_output=True, text=True, env=lib.env).stdout
    assert text.count("MAY BE AFFECTED") == 2 and "changelog_term: proxies in 0.28.0" in text
    # the words are gone
    put(site, {**base, "Pools": POOL.replace("one hundred", "ten")})
    run(lib, lib.doc)
    assert reasons(lib)[B] == ["quote_gone"]
    assert lib("doctor")["findings"] == []


def test_a_person_decides_and_a_model_proposes(lib, site):
    assert decide(lib, A, "affected", code=4) == "BRAIN_E_NO_CANDIDATE" and decide(lib, "clm-zzzzzzzz", "affected", code=1) == "BRAIN_E_CLAIM_UNKNOWN"
    put(site, {**DOC, "Timeouts": "The client waits nine seconds.", "Pools": "Ten.", "Proxies": "Gone."})
    run(lib, lib.doc)
    assert set(reasons(lib)) == {A, B, C, D}
    x = decide(lib, A, "unaffected", "--model", "some-model")
    assert x["recheck"] and x["candidates"][0]["opinion"] == {"verdict": "unaffected", "by": "some-model", "rationale": "I read it"} and x["candidates"][0]["reasons"]
    assert decide(lib, A, "uncertain")["candidates"][0]["opinion"]["by"] == "user"  # nobody knows yet, so it stays
    x = decide(lib, A, "unaffected")
    assert not x["recheck"] and x["candidates"] == [] and x["state"] == "current"
    assert decide(lib, B, "affected", "--model", "some-model")["state"] == "current"  # a proposal changes no state
    x = decide(lib, B, "affected")
    assert x["recheck"] and x["candidates"] == [] and [h["new_state"] for h in x["history"]] == ["current", "under_review"]
    assert claims(lib.w, "set", B, "current")[B]["recheck"] is False
    assert set(reasons(lib)) == {C, D} and lib.sql("SELECT count(*) FROM claim_impact WHERE claim_id=?", A) == [(4,)]
    # new evidence from the new text closes a candidate without a verdict
    put(site, {**DOC, "Proxies": "Use the argument `proxy` to send all requests to another server."})
    w, new = lib.w, run(lib, lib.doc)["changed"][0]["to_rev"]
    w.begin()
    p = w.w / "concepts/p0.md"
    w.run("commit", "-m", "new", w.edit("concepts/p0.md", p.read_text().replace(f'[^3]: [[{w.rev}|S]] — "{PROXY}"', f'[^3]: [[{new}|S]] — "Use the argument `proxy` to send all requests to another server."')), w.log("new"))
    assert set(reasons(lib)) == {D}


def test_words_that_come_back_and_claims_that_come_later(lib, site):
    base = {**DOC, "Timeouts": f"{WAIT} {NOTE}", "Proxies": PROXY}
    put(site, "# Oops\n\nWe could not find what you wanted to see. Please go home.\n")
    run(lib, lib.doc)
    assert set(reasons(lib)) == {A, B, C, D}
    put(site, {**base, "Pools": "Ten."})
    run(lib, lib.doc)
    assert set(reasons(lib)) == {B}
    # an agent still quotes the first text
    lib.w.add(1, claim(lib.w, "clm-eeeeeeee", POOL))
    assert reasons(lib) == {B: ["quote_gone"], "clm-eeeeeeee": ["quote_gone"]}
    # a claim that was written after the release was known is not a candidate for it
    put(site, NEW, "/CHANGELOG.md")
    log = run(lib, lib.logdoc)["changed"][0]["to_rev"]
    lib.w.add(2, claim(lib.w, "clm-ffffffff", "The deprecated `proxies` argument has now been removed.", rev=log))
    assert set(reasons(lib)) == {B, C, "clm-eeeeeeee"}
    # nor is a claim from documentation that is newer than the entry
    put(site, {**base, "Pools": "Ten.", "Old": "Older versions had a `proxies` argument for this."})
    doc = run(lib, lib.doc)["changed"][0]["to_rev"]
    lib.w.add(3, claim(lib.w, "clm-gggggggg", "Older versions had a `proxies` argument for this.", rev=doc))
    assert set(reasons(lib)) == {B, C, "clm-eeeeeeee"}


def test_entries_and_other_packages(lib, site):
    put(site, NEW.replace("28th", "29th").replace("Users must", "The timeout option is gone.\n* Users must").replace("argument works again", "argument  works **again**").replace("as a number", "as a whole number"), "/CHANGELOG.md")  # new marks, or a correction in an old release, are not news
    lib.w.add(1, "\n\n".join([claim(lib.w, "clm-eeeeeeee", POOL, text="Set `retries=3` and `limits=5`."), claim(lib.w, "clm-ffffffff", POOL, 2, "pkg:pypi/other", "Set `proxies=x`."),
                              claim(lib.w, "clm-gggggggg", POOL, 3, text="Set `verify=False`."),
                              claim(lib.w, "clm-hhhhhhhh", POOL, 4, text="Set `timeout=5`.")]))
    run(lib, lib.logdoc)
    assert set(reasons(lib)) == {C, "clm-hhhhhhhh"}  # `verify` is an ordinary word in its entry, and `timeout` is a name


def test_private_reasons(web, site):
    w = Wiki(web)
    url = put(site, DOC)
    w.rev = web("ingest", url, "--sensitivity", "private")["rev_id"]
    web.w = w
    w.add(0, claim(w, B, POOL), "ingest", "--source", w.rev)
    put(site, {**DOC, "Pools": POOL + " Never use 77 of them."})
    run(web, w.rev[:-3])
    hidden = claims(w, "list", "--recheck")[B]["candidates"][0]
    assert (hidden["section"], hidden["reasons"]) == ("(hidden)", ["section_signal"]) and "Pools" not in json.dumps(hidden)
    assert "Pools" in claims(w, "list", "--recheck", "--private")[B]["candidates"][0]["reasons"][0]
