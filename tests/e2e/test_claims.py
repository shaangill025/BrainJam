"""The registry of tracked claims (E2E-33, 34)."""
import json
import sqlite3

import jsonschema
import pytest
from conftest import codes
from test_run import SCHEMA, Wiki, page

A, B, C, D = "clm-aaaaaaaa", "clm-bbbbbbbb", "clm-cccccccc", "clm-dddddddd"
OLD = "The client waits five seconds for the network and stops."
KEPT = "A pool has one hundred connections in total by default."


@pytest.fixture
def wiki(ready):
    w = Wiki(ready)
    w.url = "https://e.org/t"
    w.rev = ready("ingest", ready.file("s.md", f"# S\n\n{OLD}\n\n{KEPT}\n"), "--url", w.url)["rev_id"]
    return w


def claims(wiki, *args, code=0):
    r = wiki.b("claim", *args, code=code)
    if code == 0:
        jsonschema.validate(r, {"$ref": "#/$defs/ClaimList", **SCHEMA})
        return {x["claim_id"]: x for x in r["claims"]}
    return r["error"]["code"]


def states(wiki):
    return {k: v["state"] for k, v in claims(wiki, "list").items()}


def history(wiki, key):
    return [(h["old_state"], h["new_state"], h["by"]) for h in claims(wiki, "show", key)[key]["history"]]


def line(key, text="Use a timeout.", more="[class:: judgment]"):
    return f"- {text} {more} ^{key}"


def sourced(wiki, key, quote, note=1):
    return f"- It waits `verify=[[x]]` seconds.[^{note}] [class:: sourced] [applies:: pkg:pypi/httpx >=0.18,<0.28] ^{key}\n\n[^{note}]: [[{wiki.rev}|S]] — \"{quote}\""


def change(wiki, n, body, title="edit"):
    wiki.begin()
    return wiki.run("commit", "-m", title, wiki.edit(f"concepts/p{n}.md", page(n, body)), wiki.log(title))


def test_e2e_33_a_run_registers_its_claims(wiki):
    assert claims(wiki, "list") == {}
    r = wiki.add(0, sourced(wiki, A, OLD))
    assert r["claims"] == {"added": [A]}
    x = claims(wiki, "list")[A]
    assert (x["state"], x["class"], x["subject"], x["applies"]) == ("current", "sourced", "pkg:pypi/httpx", ">=0.18,<0.28")
    assert x["text"] == "It waits `verify=[[x]]` seconds." and x["page"] == "wiki/concepts/p0.md" and f"^{A}" in wiki.read("concepts/p0.md").split("\n")[x["line"] - 1]
    assert x["evidence"] == [{"rev_id": wiki.rev, "quote": OLD, "verified": True}] and not x["recheck"] and not x["missing"]
    assert wiki.b.sql("SELECT page_id, first_seen_commit FROM claim") == [("pg-aaaaaaaa", r["commit"])]
    assert wiki.b.sql("SELECT old_state, new_state, run_id, by FROM claim_state_event") == [(None, "current", r["run_id"], "agent")]
    # a new wording and a new place keep the claim, its state and its history
    wiki.begin()
    r = wiki.run("commit", "-m", "move", wiki.edit("concepts/p0.md", page(0, "Text.")), wiki.edit("concepts/p1.md", page(1, sourced(wiki, A, KEPT).replace("It waits", "It has"))), wiki.index("p1"), wiki.log("move"))
    assert r["claims"] == {"reworded": [A]} and len(history(wiki, A)) == 1
    x = claims(wiki, "list")[A]
    assert x["page"] == "wiki/concepts/p1.md" and [e["quote"] for e in x["evidence"]] == [KEPT]
    assert set(claims(wiki, "list", "--source", wiki.rev)) == set(claims(wiki, "list", "--source", wiki.rev[:-3])) == {A}
    assert claims(wiki, "list", "--state", "retired") == {} and claims(wiki, "list", "--source", "res_no", code=1) == "BRAIN_E_REVISION_UNKNOWN"
    assert wiki.b("doctor")["findings"] == []


def test_e2e_34_revert_returns_the_state_before(wiki):
    wiki.add(0, line(A))
    assert claims(wiki, "set", A, "under_review")[A]["recheck"] is True and set(claims(wiki, "list", "--recheck")) == {A}
    new = change(wiki, 0, line(A) + "\n" + line(B, "Set each limit.", f"[class:: judgment] [supersedes:: {A}]"))
    assert new["claims"] == {"added": [B], "superseded": [A]}
    x = claims(wiki, "show", A)[A]
    assert x["successor_id"] == B and x["recheck"] is False and claims(wiki, "set", A, "current", code=4) == "BRAIN_E_CLAIM_STATE"
    undone = wiki.run("revert", new["run_id"])
    assert undone["claims"] == {"retired": [B], "restored": [A]}
    assert states(wiki) == {A: "under_review", B: "retired"} and claims(wiki, "show", A)[A]["successor_id"] is None
    assert history(wiki, A) == [(None, "current", "agent"), ("current", "under_review", "command"), ("under_review", "superseded", "agent"), ("superseded", "under_review", "agent")]
    again = wiki.run("revert", undone["run_id"])  # undo the undo
    assert again["claims"] == {"restored": [B], "superseded": [A]} and states(wiki) == {A: "superseded", B: "current"}
    assert wiki.b("doctor")["findings"] == []


def test_edits_of_the_user_before_an_undo(wiki):
    wiki.add(0, line(A))
    r = wiki.add(1, line(B))
    wiki.edit("concepts/p0.md", page(0, line(A) + "\n" + line(C)))
    undone = wiki.run("revert", r["run_id"])
    assert undone["human_files_saved"] == ["wiki/concepts/p0.md"] and undone["claims"] == {"retired": [B]}
    assert states(wiki) == {A: "current", B: "retired", C: "current"} and history(wiki, C) == [(None, "current", "human")]


def test_a_run_retires_and_a_person_is_asked(wiki):
    wiki.add(0, "\n".join([line(A), line(B), line(C)]))
    # the person removes B and rewords C by hand; a later run removes A. Each change keeps its author.
    wiki.human("wiki/concepts/p0.md", page(0, line(A) + "\n" + line(C, "My own words.")))
    r = change(wiki, 0, line(C, "My own words."))
    assert r["claims"] == {"retired": [A]} and states(wiki) == {A: "retired", B: "current", C: "current"}
    x = claims(wiki, "list")
    assert x[C]["text"] == "My own words." and x[B]["missing"] and x[B]["page"] is None and x[B]["text"] == "Use a timeout." and not x[A]["missing"]
    report = wiki.b("doctor")
    assert [(f["code"], f["target"]) for f in report["findings"]] == [("CLAIM_MISSING", B)] and report["ok"]
    assert claims(wiki, "set", C, "retired", code=4) == claims(wiki, "set", B, "under_review", code=4) == claims(wiki, "set", A, "current", code=4) == "BRAIN_E_CLAIM_STATE"
    assert claims(wiki, "set", "clm-zzzzzzzz", "retired", code=1) == claims(wiki, "show", "x", code=1) == "BRAIN_E_CLAIM_UNKNOWN"
    assert claims(wiki, "set", B, "retired")[B]["state"] == "retired" and wiki.b("doctor")["findings"] == []
    wiki.human("wiki/concepts/p0.md", page(0, line(B) + "\n" + line(C)))
    assert states(wiki) == {A: "retired", B: "current", C: "current"} and history(wiki, B)[-2:] == [("current", "retired", "command"), ("retired", "current", "human")]


def test_e2e_25_a_stop_before_the_database_step(wiki):
    wiki.add(0, "\n".join([line(A), line(B), line(C)]))
    wiki.human("wiki/concepts/p0.md", page(0, line(A) + "\n" + line(C)))
    before = wiki.b.file("before.sqlite", b"")
    wiki.edit("concepts/p0.md", page(0, "\n".join([line(A), line(C), line(D)])))
    assert wiki.begin()["human_files_saved"] == ["wiki/concepts/p0.md"]
    files = [wiki.edit("concepts/p0.md", page(0, line(C) + "\n" + line(D))), wiki.log("x")]
    with sqlite3.connect(wiki.b.data / "state.sqlite") as c, sqlite3.connect(before) as copy:
        c.backup(copy)
    done = wiki.run("commit", "-m", "x", *files)
    good = wiki.b.sql("SELECT claim_id, state FROM claim ORDER BY 1")

    def stop():  # the database as it was when the program stopped after the Git commit
        with sqlite3.connect(before) as copy, sqlite3.connect(wiki.b.data / "state.sqlite") as c:
            copy.backup(c)
    stop()
    assert codes(wiki.b("doctor", code=2)) >= {"RUN_NOT_RECORDED"}
    wiki.b("doctor", "--repair")
    assert wiki.b.sql("SELECT claim_id, state FROM claim ORDER BY 1") == good == [(A, "retired"), (B, "current"), (C, "current"), (D, "current")]
    assert history(wiki, D) == [(None, "current", "human")]  # the person wrote it before the run
    stop()
    assert claims(wiki, "show", A)[A]["history"][-1]["run_id"] == done["run_id"]  # the next command repairs it too
    assert codes(wiki.b("doctor")) == {"CLAIM_MISSING"}


def test_words_that_left_the_source(wiki):
    wiki.add(0, sourced(wiki, A, OLD) + "\n\n" + sourced(wiki, B, KEPT, 2))
    r = wiki.b("ingest", wiki.b.file("s2.md", f"# S\n\nThe client waits nine seconds for the network and stops.\n\n{KEPT}\n"), "--url", wiki.url)
    assert r["rev_id"].endswith(".r2")
    x = claims(wiki, "list")
    assert [(x[k]["evidence"][0]["newest_rev"], x[k]["evidence"][0]["in_newest"], x[k]["recheck"]) for k in (A, B)] == [(r["rev_id"], False, True), (r["rev_id"], True, False)]
    assert set(claims(wiki, "list", "--recheck")) == {A} and states(wiki) == {A: "current", B: "current"}  # only a person or an agent decides


def test_a_private_text_that_is_not_here(wiki):
    wiki.rev = wiki.b("ingest", wiki.b.file("p.md", f"# P\n\n{OLD}\n"), "--url", "https://e.org/p", "--sensitivity", "private")["rev_id"]
    wiki.begin()
    files = wiki.edit("concepts/p0.md", page(0, sourced(wiki, A, OLD))), wiki.index("p0"), wiki.log("p0")
    r = wiki.run("commit", "-m", "p0", *files, code=2)
    assert {q["about"] for q in r["questions"]} == {"private_text"} and wiki.run("commit", "-m", "p0", *files, "--approve", r["approval"])["claims"] == {"added": [A]}
    new = wiki.b("ingest", wiki.b.file("p2.md", f"# P\n\n{OLD} More.\n"), "--url", "https://e.org/p", "--sensitivity", "private")["rev_id"]
    assert claims(wiki, "list", "--recheck") == {}
    (wiki.b.data / "restricted" / f"{new}.md").unlink()
    assert claims(wiki, "list", "--recheck")[A]["evidence"][0]["in_newest"] is None  # nobody knows, so it must be looked at


def test_registry_can_be_made_again(wiki):
    wiki.add(0, sourced(wiki, A, OLD) + "\n" + line(B))
    want = claims(wiki, "list")
    with sqlite3.connect(wiki.b.data / "state.sqlite") as c:
        c.execute("UPDATE claim SET text_sha256='x', applies='>=9' WHERE claim_id=?", (A,))
        c.execute("DELETE FROM claim_evidence")
    assert codes(wiki.b("doctor")) == {"CLAIMS_DIFFER"}
    assert wiki.b("doctor", "--repair")["repaired"] == ["claim registry"] and wiki.b("doctor", "--repair")["repaired"] == []
    assert claims(wiki, "list") == want and len(history(wiki, A)) == 1
    # a database from before the registry: the first command fills it
    with sqlite3.connect(wiki.b.data / "state.sqlite") as c:
        for table in ("claim_state_event", "claim_evidence", "claim"):
            c.execute(f"DELETE FROM {table}")
        c.execute("DELETE FROM meta WHERE key='claims_commit'")
    assert wiki.b("doctor")["findings"] == [] and claims(wiki, "list") == want


def test_bad_claims(wiki):
    wiki.add(0, line(A) + "\n" + line(B))
    wiki.begin()
    name = wiki.edit("concepts/p0.md", page(0, line(A, more=f"[class:: judgment] [supersedes:: {B}]") + "\n" + line(B, more=f"[class:: judgment] [supersedes:: {A}]")))
    r = wiki.run("commit", "-m", "loop", name, wiki.log("loop"), code=2)
    assert [f["code"] for f in r["findings"] if f["severity"] == "error"] == ["CLAIM_LOOP"] * 2
    wiki.run("abort", "--all")
    # a person can commit anything; the registry takes what is valid and does not stop
    wiki.human("wiki/concepts/p0.md", page(0, "\n".join([line(A), line(A, "Twice."), line(B, more="[class:: nonsense]"), line("clm-BAD"), line(C, more=f"[class:: judgment] [supersedes:: {C}] [supersedes:: clm-zzzzzzzz]")])))
    assert states(wiki) == {A: "current", B: "current", C: "current"} and claims(wiki, "list")[A]["text"] == "Use a timeout."
    assert {"ID_DUPLICATE", "CLAIM_CLASS", "ID_INVALID", "CLAIM_LOOP", "CLAIM_UNKNOWN"} <= codes(wiki.b("wiki", "check", code=2))


def test_claims_as_text(wiki):
    wiki.add(0, sourced(wiki, A, OLD))
    import subprocess, sys
    from pathlib import Path
    out = subprocess.run([Path(sys.executable).parent / "brain", "claim", "show", A], capture_output=True, text=True, env=wiki.b.env).stdout
    assert f"\n{A} current, sourced: It waits" in out and "wiki/concepts/p0.md:" in out and f'│ "{OLD}"' in out and "new -> current" in out
