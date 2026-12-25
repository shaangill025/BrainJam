"""Fetch stored pages again and compare their sections (E2E-14)."""
import json
import re
import sqlite3
import time

import jsonschema
import pytest
from conftest import codes
from test_claims import claims, sourced
from test_run import SCHEMA, Wiki

WAIT = "The client waits five seconds for the network and then it stops."
POOL = "A pool has one hundred connections in total by default."
DOC = {"Timeouts": WAIT, "Pools": POOL, "Notes": "Some friendly words about the history of this library."}


def md(parts):
    return "# Guide\n\n" + "\n\n".join(f"## {k}\n\n{v}" for k, v in parts.items()) + "\n"


def put(site, parts, path="/guide.md", **headers):
    return site.add(path, md(parts) if isinstance(parts, dict) else parts, "text/markdown", **headers)


def run(brain, *args, code=0):
    r = brain("refresh", *args, code=code)
    if "error" in r:
        return r["error"]["code"]
    jsonschema.validate(r, {"$ref": "#/$defs/RefreshResult", **SCHEMA})
    return r


def changes(brain, *args, code=0):
    r = brain("change", *args, code=code)
    if "error" in r:
        return r["error"]["code"]
    jsonschema.validate(r, {"$ref": "#/$defs/ChangeList", **SCHEMA})
    return r


def tiers(change):
    return {x["section"]: x["tier"] for x in change["sections"]}


def age(brain, days=2):
    with sqlite3.connect(brain.data / "state.sqlite") as c:
        c.execute("UPDATE document SET last_checked_at=strftime('%Y-%m-%dT%H:%M:%SZ', 'now', ?)", (f"-{days} days",))


@pytest.fixture
def cited(web, site):
    """One page that a claim in the wiki cites, and one that nothing cites."""
    w = Wiki(web)
    web.url, web.other = put(site, DOC), put(site, DOC, "/other.md")
    w.rev = web("ingest", web.url, "--subject", "pkg:pypi/httpx")["rev_id"]
    web("ingest", web.other)
    w.add(0, sourced(w, "clm-aaaaaaaa", WAIT) + "\n\n" + sourced(w, "clm-bbbbbbbb", POOL, 2), "ingest", "--source", w.rev)
    web.w, web.doc = w, w.rev[:-3]
    site.requests.clear()
    return web


def test_e2e_14_a_changed_page(cited, site):
    r = run(cited)  # both pages are only seconds old
    assert (r["checked"], r["left"], r["skipped"]) == (0, 0, {"checked_recently": 1, "not_from_the_web": 0, "not_cited": 1}) and site.paths() == []
    age(cited)
    first = (cited.vault / "raw/web" / f"{cited.w.rev}.md").read_bytes()
    assert (r := run(cited))["unchanged"] == 1 and r["changed"] == [] and "/other.md" not in site.paths()
    put(site, {"Timeouts": WAIT.replace("five", "nine"), "Pools": POOL, "Notes": DOC["Notes"].replace("friendly", "kind"), "Retries": "New text."})
    age(cited)
    r = run(cited)
    x = r["changed"][0]
    assert (r["checked"], r["unchanged"], r["cosmetic"], r["not_checked"], r["stopped_by"]) == (1, 0, 0, [], "done")
    assert tiers(x) == {"Timeouts": "prose", "Notes": "prose", "Retries": "added"} and not x["review_page"]
    assert (x["from_rev"], x["to_rev"]) == (cited.doc + ".r1", cited.doc + ".r2") and x["recheck"] == ["clm-aaaaaaaa"]
    assert (cited.vault / "raw/web" / f"{cited.w.rev}.md").read_bytes() == first
    assert set(claims(cited.w, "list", "--recheck")) == {"clm-aaaaaaaa"}
    assert cited.sql("SELECT triage, subject FROM document WHERE doc_id=?", cited.doc) == [("queued", "pkg:pypi/httpx")]  # its pages must be looked at again
    shown = changes(cited, "show", x["to_rev"])
    assert {t["section"]: (t["untrusted_old"], t["untrusted_new"]) for t in shown["texts"]}["Timeouts"] == (WAIT, WAIT.replace("five", "nine"))
    assert changes(cited, "list")["changes"] == shown["changes"] == changes(cited, "list", "--source", cited.url)["changes"]
    assert cited.git("status", "--porcelain") == "" and cited("doctor")["findings"] == []
    age(cited)
    assert run(cited, "--all")["checked"] == 2 and cited.sql("SELECT count(*) FROM revision") == [(3,)]
    assert run(cited, cited.url, cited.doc)["checked"] == 1  # a named page is always checked, once


def test_e2e_14_tiers(web, site):
    """Each section changes in one way. Rules must not call a changed value cosmetic."""
    cases = {
        "cosmetic": [("A **bold** Word, here.", "a bold word here"), ("Use foo now.", "Use `foo` now"), ("See [a](https://e.org/1).", "See [a](https://e.org/2)."), ("It’s fine.", "It's fine."), ("- one\n- two", "* one\n* two"), ("```\npip install x\n```", "```\n$ pip install x\n```"), ("|a|5|\n|---|---|", "| a | 5 |\n| --- | --- |")],
        "prose": [("A nice day.", "A good day.")],
        "signal": [("Waits 5 s now.", "Waits 5 ms now."), ("x is > 5", "x is < 5"), ("Version 0.28.0 here.", "Version 0.280 here."), ("It must stop.", "It may stop."), ("You can use it.", "You can't use it."), ("Limit -5 x.", "Limit 5 x."),
                   ("Costs $5 now.", "Costs €5 now."), ("Up to 10% more.", "Up to 10 more."), ("Set `a=1`.", "Set `a=2`."), ("Set `Foo`.", "Set `foo`."), ("```\nx = [1, 2]\n```", "```\nx = [1 2]\n```"), ("connect 5, read 9", "connect 9, read 5"), ("if a == b", "if a != b")]}
    old, new, want = {}, {}, {}
    for kind, pairs in cases.items():
        for i, (a, b) in enumerate(pairs):
            old[f"{kind} {i}"], new[f"{kind} {i}"] = a, b
            want[f"{kind} {i}"] = kind
    r = web("ingest", put(site, old))
    put(site, new)
    got = run(web, r["doc_id"])["changed"][0]
    assert tiers(got) == {k: v for k, v in want.items() if v != "cosmetic"} and got["cosmetic"] == len(cases["cosmetic"])


def test_e2e_14_moved_sections(web, site):
    text = "The pool keeps {} connections open and gives them to each request in turn."
    r = web("ingest", put(site, {"A": text.format(5), "B": "Bees make honey in the old garden.", "C": "Cats sleep on the warm red roof.", "Example": "First.", "D": "The last words of this small page."}))
    # A has a new name and a new value; B only a new name; an example with the same heading comes first
    put(site, {"Example": "Zero.", "Pool": text.format(9), "Bees": "Bees make honey in the old garden.", "C": "Cats sleep on the warm red roof."} | {"D": "The last words of this small page."})
    site.add("/guide.md", site.pages["/guide.md"][0] + b"\n## Example\n\nFirst.\n", "text/markdown")
    assert tiers(run(web, r["doc_id"])["changed"][0]) == {"Example": "added", "A → Pool": "signal", "B → Bees": "moved"}
    put(site, {"c": "Cats sleep on the warm red roof."} | {"Example": "First.", "Bees": "Bees make honey in the old garden.", "Pool": text.format(9), "D": "The last words of this small page."})
    assert tiers(run(web, r["doc_id"])["changed"][0]) == {"Example": "removed"}
    put(site, {"D": "The last words of this small page.", "Example": "First.", "Bees": "Bees make honey in the old garden.", "Pool": text.format(9), "C": "Cats sleep on the warm red roof."})
    assert tiers(run(web, r["doc_id"])["changed"][0]) == {None: "moved"}  # only the order


def test_e2e_14_cosmetic_changes_are_silent(cited, site):
    put(site, {**DOC, "Notes": "Some *friendly* words, about the history of this library"})
    r = run(cited, cited.doc)
    assert (r["checked"], r["unchanged"], r["cosmetic"], r["changed"]) == (1, 0, 1, []) and claims(cited.w, "list", "--recheck") == {}
    assert changes(cited, "list")["changes"] == [] and [x["cosmetic"] for x in changes(cited, "list", "--all")["changes"]] == [1]


def test_e2e_14_not_checked_is_not_unchanged(cited, site):
    age(cited)
    stamp = cited.sql("SELECT last_checked_at FROM document ORDER BY 1")
    site.add("/guide.md", "x", status=500)
    site.add("/other.md", "x", status=404)
    r = run(cited, "--all", code=3)
    assert not r["ok"] and r["checked"] == r["unchanged"] == 0
    assert {x["url"][-9:]: x["reason"][:8] for x in r["not_checked"]} == {"/guide.md": "HTTP 500", "/other.md": "HTTP 404"}
    assert cited.sql("SELECT last_checked_at FROM document ORDER BY 1") == stamp and cited.sql("SELECT count(*) FROM revision") == [(2,)]
    put(site, DOC, "/other.md")
    r = run(cited, "--all")  # one of two works
    assert (r["checked"], r["unchanged"], len(r["not_checked"])) == (1, 1, 1) and cited.sql("SELECT status FROM finding WHERE rule='fetch'") == [("fixed",)]


def test_a_site_with_a_problem_is_left_alone(web, site):
    for i in range(5):
        web("ingest", put(site, DOC, f"/p{i}.md"))
    for i in range(5):
        site.add(f"/p{i}.md", "x", status=503)
    age(web)
    site.requests.clear()
    r = run(web, "--all", code=3)
    assert len(r["not_checked"]) == 5 and len([p for p in site.paths() if p != "/robots.txt"]) == 2
    site.requests.clear()
    r = run(web, "--all", "--max-minutes", "0")
    assert (r["left"], r["stopped_by"], site.paths()) == (5, "time", [])


def test_e2e_14_the_site_can_say_not_modified(web, site):
    asked = []

    def answer(h):
        asked.append(h.headers.get("If-None-Match") or h.headers.get("If-Modified-Since"))
        same = asked[-1] in ('"v1"', "Thu, 24 Dec 2026 00:00:00 GMT")
        body = b"" if same else md(DOC).encode()
        h.send_response(304 if same else 200)
        for k, v in {"Content-Type": "text/markdown", "Content-Length": len(body), site.kind: '"v1"' if site.kind == "ETag" else "Thu, 24 Dec 2026 00:00:00 GMT"}.items():
            h.send_header(k, str(v))
        h.end_headers()
        h.wfile.write(body)
    for site.kind in ("ETag", "Last-Modified"):
        site.pages[f"/{site.kind}"] = answer
        r = web("ingest", f"http://{site.host}/{site.kind}")
        age(web)
        asked.clear()
        assert run(web, r["doc_id"])["unchanged"] == 1 and len(asked) == 1 and asked[0]
        assert web.sql("SELECT last_checked_at > strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-1 hour') FROM document WHERE doc_id=?", r["doc_id"]) == [(1,)]
        assert web("ingest", f"http://{site.host}/{site.kind}")["status"] == "unchanged" and asked[-1] is None  # ingest always reads the page


def test_a_page_that_moved_or_was_replaced(cited, site):
    put(site, DOC, "/new.md")
    site.redirect("/guide.md", "/new.md")
    assert run(cited, cited.doc)["unchanged"] == 1
    put(site, {**DOC, "Pools": POOL.replace("one hundred", "ten")}, "/new.md")
    x = run(cited, cited.doc)["changed"][0]
    assert x["now_at"].endswith("/new.md") and x["url"].endswith("/guide.md") and x["recheck"] == ["clm-bbbbbbbb"]
    # the address now leads to another stored page: its text must not become a revision of this one, or of the other one
    site.redirect("/guide.md", "/other.md")
    r = run(cited, cited.doc, code=3)
    assert "another stored page" in r["not_checked"][0]["reason"] and cited.sql("SELECT count(*) FROM revision") == [(3,)]
    # an error page that looks like success
    put(site, "# Oops\n\nWe could not find what you wanted to see. Please go home.\n")
    x = run(cited, cited.doc)["changed"][0]
    assert x["review_page"] and x["recheck"] == ["clm-aaaaaaaa"]  # the other words were lost one change earlier
    assert set(claims(cited.w, "list", "--recheck")) == {"clm-aaaaaaaa", "clm-bbbbbbbb"}


def test_private_names_stay_hidden(web, site):
    url = put(site, DOC)
    r = web("ingest", url, "--sensitivity", "private", "--title", "Mine")
    put(site, {**DOC, "Pools": "Ten."})
    x = run(web, r["doc_id"])["changed"][0]
    assert x["private"] and x["sections"] == [{"section": "(hidden)", "tier": "signal"}]
    text = json.dumps(changes(web, "list")) + web.git("show", "HEAD")
    assert "Pools" not in text and "Ten." not in text
    assert changes(web, "show", x["to_rev"], code=4) == "BRAIN_E_PRIVATE_TEXT"
    assert changes(web, "show", x["to_rev"], "--private")["texts"][0]["section"] == "Pools"


def test_what_cannot_be_refreshed(web, site):
    mine = web("ingest", web.file("a.md", md(DOC)), "--url", "https://e.org/a")["doc_id"]
    post = {"contract": "SourceItem/1", "origin": "x", "platform_id": "12", "url": "https://x.com/i/status/12", "captured_at": "2026-12-20T00:00:00Z", "text": "Hi"}
    web("import", web.file("i.jsonl", json.dumps(post)))
    for name in (mine, "https://x.com/a/status/12"):
        assert run(web, name, code=1) == "BRAIN_E_NOT_REFRESHABLE"
    assert run(web, "res_000000000000", code=1) == run(web, "https://e.org/none", code=1) == "BRAIN_E_SOURCE_UNKNOWN"
    age(web)
    r = run(web, "--all")
    assert r["checked"] == 0 and r["skipped"]["not_from_the_web"] == 2 and site.paths() == []
    assert run(web, mine, "--all", code=1) == "BRAIN_E_USAGE"


def test_a_file_that_was_ingested_again_is_compared(ready):
    one = ready("ingest", ready.file("a.md", md(DOC)), "--url", "https://e.org/a")["rev_id"]
    two = ready("ingest", ready.file("b.md", md({**DOC, "Pools": POOL.replace("one hundred", "20")})), "--url", "https://e.org/a")["rev_id"]
    assert [(x["to_rev"], tiers(x)) for x in changes(ready, "list")["changes"]] == [(two, {"Pools": "signal"})]
    assert ready.sql("SELECT from_rev, to_rev, section, tier, release_key FROM change_event") == [(one, two, "Pools", "signal", two)]
    assert changes(ready, "show", one, code=1) == "BRAIN_E_NO_CHANGE" and changes(ready, "show", "x", code=1) == "BRAIN_E_REVISION_UNKNOWN"
    assert codes(ready("doctor")) == set()


def test_a_better_extractor_is_not_a_change_of_the_source(web, site):
    r = web("ingest", put(site, DOC))
    with sqlite3.connect(web.data / "state.sqlite") as c:  # as if an older version of brain had stored it
        rule = c.execute("SELECT sql FROM sqlite_master WHERE name='revision_immutable'").fetchone()[0]
        c.execute("DROP TRIGGER revision_immutable")
        c.execute("UPDATE revision SET extractor='old@1'")
        c.execute(rule)
    again = run(web, r["doc_id"])
    assert (again["checked"], again["reextracted"], again["unchanged"], again["cosmetic"], again["changed"]) == (1, 1, 0, 0, [])
    assert web.sql("SELECT cause FROM revision ORDER BY seq")[1] == ("reextracted",) and changes(web, "list", "--all")["changes"] == []


def test_hostile_text_is_compared_fast(ready):
    parts = ["=" * 60000, "1," * 30000, ">" * 60000, "\n" * 30000 + "x", "a'" * 30000, "[" * 30000, "`" * 30001, "## H\n\nw w w\n" * 3000, "$ " * 30000]
    for n in (1, 2):
        ready("ingest", ready.file("h.md", "# T\n\n" + "\n\n## S\n\n".join(p + f" {n}" for p in parts)), "--url", "https://e.org/h")
    start = time.time()
    assert changes(ready, "list")["changes"] and time.time() - start < 5


def test_output_for_people(cited, site):
    import subprocess
    import sys
    from pathlib import Path
    put(site, {**DOC, "Pools": POOL.replace("one hundred", "20")})
    brain = Path(sys.executable).parent / "brain"
    out = subprocess.run([brain, "refresh", cited.doc], capture_output=True, text=True, env=cited.env)
    assert "signal: │ Pools" in out.stdout and "RECHECK CLAIMS: clm-bbbbbbbb" in out.stdout and "1 checked: 1 changed" in out.stdout and "new revision: " in out.stderr
    shown = subprocess.run([brain, "change", "show", re.search(r"-> (\S+)", out.stdout)[1]], capture_output=True, text=True, env=cited.env).stdout
    assert f"- │ {POOL}\n+ │ {POOL.replace('one hundred', '20')}" in shown
