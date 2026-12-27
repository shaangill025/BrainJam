"""Remove a source for ever (BL-15). A person confirms it in a real terminal; every other command is the installed program."""
import json
import os
import pty
import select
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import jsonschema
import pytest
from conftest import codes
from test_backup import tree
from test_candidates import A, B, C, GONE, PROXY, claim, lib, waiting  # noqa: F401
from test_claims import claims
from test_dashboards import Page
from test_learner import CLOCK
from test_recheck import NOW, RELEASE, decide, probe, rechecks, release, status, x  # noqa: F401
from test_refresh import POOL, WAIT, put, run
from test_run import SCHEMA, Wiki, page
from test_work import load

BRAIN = Path(sys.executable).parent / "brain"
LEARNER = ("competency", "competency_prereq", "competency_claim", "item", "item_claim", "session", "attempt", "grade_revision", "intervention", "mastery_event", "review_schedule", "misconception",
           "misconception_occurrence", "reassessment")
ONLY = "Quokkas sleep under the northern stairs of the old library."


def forget(brain, name, *args, code=0):
    r = brain("forget", name, *args, code=code)
    if "error" in r:
        return r["error"]["code"].removeprefix("BRAIN_E_")
    jsonschema.validate(r, {"$ref": "#/$defs/ForgetResult", **SCHEMA})
    return r


def person(brain, *args, typed="forget", meanwhile=None, env=None, stop=None):
    """Type one line at the question. `meanwhile` runs while the person reads. `stop` runs after the answer; then the program is killed."""
    main, side = pty.openpty()
    p = subprocess.Popen([BRAIN, *map(str, args)], stdin=side, stdout=side, stderr=side, env={**brain.env, **(env or {})}, start_new_session=True)
    os.close(side)
    limit = threading.Timer(60, p.kill)
    limit.start()
    out, asked = b"", False
    try:
        while True:
            select.select([main], [], [])
            part = os.read(main, 4096)
            if not part:
                break
            out += part
            if b"Enter: no change." in out and not asked:
                asked = True
                if meanwhile:
                    meanwhile()
                os.write(main, (typed(out.decode()) if callable(typed) else typed).encode() + b"\n")
                if stop is not None:
                    stop()
                    p.kill()
    except OSError:  # the program closed the terminal
        pass
    os.close(main)
    limit.cancel()
    code, end = p.wait(timeout=60), time.time() + 30
    while stop is not None and time.time() < end:  # a Git command that was started continues alone, in the group of the killed program
        try:
            os.killpg(p.pid, 0)
        except (ProcessLookupError, PermissionError):  # macOS: no permission for a group that has only ended processes
            break
        time.sleep(0.02)
    return code, out.decode().replace("\r\n", "\n")


def gone(brain, name, **more):
    code, out = person(brain, "forget", name, **more)
    assert code == 0 and "REMOVED:" in out, out
    return out


def where(root, *texts, skip=(".git",)):
    """Files that contain one of the texts, as bytes: this also finds rows that SQLite deleted but did not overwrite."""
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p.relative_to(root).parts[0] not in skip and any(t.encode() in p.read_bytes() for t in texts)}


def rows(brain, *tables):
    return {t: brain.sql(f"SELECT * FROM {t} ORDER BY rowid") for t in tables}


def files(brain):
    """Everything except the database, which each command may open, and Git's own files."""
    return tree(brain.vault, ".git"), {k: v for k, v in tree(brain.data).items() if not k.startswith("state.sqlite")}, brain.git("rev-parse", "HEAD")


def fails(brain, *args, code=4):
    return brain(*args, code=code)["error"]["code"].removeprefix("BRAIN_E_")


@pytest.fixture
def kb(ready):
    """One source that a page quotes, and one that nothing uses."""
    w = ready.w = Wiki(ready)
    w.rev = ready("ingest", ready.file("s.md", f"# Secret guide\n\n{WAIT}\n\n{ONLY}\n"), "--url", "https://e.org/guide")["rev_id"]
    ready.other = ready("ingest", ready.file("o.md", f"# Other\n\n{POOL}\n"))["rev_id"]
    w.add(0, claim(w, A, WAIT) + "\n\n" + claim(w, B, POOL, 2, rev=ready.other))
    ready.doc = w.rev[:-3]
    return ready


# ---- only a person

def test_only_a_person_in_a_terminal_can_confirm(kb):
    kb("search", "quokkas")
    before, marks = files(kb), rows(kb, "document", "revision", "claim_evidence", "meta")
    r = forget(kb, kb.doc)
    assert (r["status"], r["title"], r["url"], r["private"]) == ("not_confirmed", "Secret guide", "https://e.org/guide", False)
    gives = r["removes"]
    assert (gives["revisions"], gives["raw"], gives["restricted"], len(gives["originals"])) == ([kb.w.rev], [f"raw/web/{kb.w.rev}.md"], [], 1)
    assert gives["quotes"] == [{"claim_id": A, "rev_id": kb.w.rev, "quote": WAIT}]
    assert r["claims"] == [{"claim_id": A, "state": "current", "other_sources": 0}]
    assert [(p["file"], p["quote"]) for p in r["pages"]] == [("wiki/concepts/p0.md", WAIT)] and kb.w.rev in (kb.vault / "wiki/concepts/p0.md").read_text().split("\n")[r["pages"][0]["line"] - 1]
    assert r["history"]["files"] == ["wiki/concepts/p0.md"] and r["history"]["quotes"] == [WAIT] and len(r["history"]["commits"]) == 2
    for typed in ("", "y", "yes", kb.doc):
        code, out = person(kb, "forget", kb.doc, typed=typed)
        assert code == 4 and "WOULD BE REMOVED" in out and "Nothing was changed" in out
    assert person(kb, "forget", kb.doc, "--json")[0] == 0  # a program that reads the output gets no question
    for word in ("forget\n", "y\n" * 9):
        p = subprocess.run([BRAIN, "forget", kb.doc], input=word, capture_output=True, text=True, env=kb.env)
        assert p.returncode == 0 and f"Only the user can confirm this, in a terminal: brain forget {kb.doc}" in p.stdout
    for flag in ("--yes", "--force", "--confirm"):
        assert fails(kb, "forget", kb.doc, flag, code=1) == "USAGE"
    assert (files(kb), rows(kb, "document", "revision", "claim_evidence", "meta")) == (before, marks)
    assert forget(kb, "res_aaaaaaaaaaaa", code=1) == forget(kb, "https://e.org/none", code=1) == "SOURCE_UNKNOWN"


def test_a_change_while_the_person_reads(kb):
    """The original gets a second user after the list was printed."""
    twin = []
    code, out = person(kb, "forget", kb.doc, meanwhile=lambda: twin.append(kb("ingest", kb.tmp / "s.md", "--url", "https://e.org/copy")["doc_id"]))
    assert code == 4 and "FORGET_CHANGED" in out and kb("doctor")["findings"] == []
    assert kb("read", kb.w.rev)["untrusted_text"]
    r = forget(kb, kb.doc)
    assert r["same_content"] == [{"doc_id": twin[0], "shares": "original"}] and r["removes"]["originals"] == []


# ---- what is removed, and what stays

def test_the_text_is_nowhere(kb):
    kb("search", "quokkas")
    kb.w.begin()
    kb.w.edit("concepts/p0.md", page(0, "A draft without the quote."))
    assert "Secret guide" in Page(kb)()  # now the source waits for the wiki, so the page names it
    kb.w.edit("concepts/p0.md", page(0, claim(kb.w, A, WAIT) + "\n\nA draft."))
    patch = Path(kb.w.run("abort", "--all")["patch"])
    (kb.vault / "dashboards/b.md").write_text("nothing about it")
    (kb.vault / "notes/mine.md").write_text(f"I liked this: {WAIT}\n")
    for left in (kb.data / "blobs/aa", kb.data / "restricted"):  # a stop in the middle of a write
        left.mkdir(exist_ok=True)
        (left / ".tmp-x").write_text(ONLY)
    kb.git("add", "notes/mine.md")
    before, others = rows(kb, "revision", "claim", "claim_state_event"), kb.sql("SELECT * FROM document WHERE doc_id<>?", kb.doc)
    out = gone(kb, kb.doc)
    assert where(kb.data, ONLY, WAIT, "Secret guide", "e.org/guide", "Quokka", "quokka") == set() and not patch.exists()
    assert where(kb.vault, ONLY, "Secret guide", "e.org/guide") == set()
    assert where(kb.vault, WAIT) == {"wiki/concepts/p0.md", "notes/mine.md"}  # the user's files are not changed, and both are in the list
    assert "wiki/concepts/p0.md:14" in out and "notes/mine.md:1" in out and [p.name for p in (kb.vault / "dashboards").iterdir()] == ["b.md"]
    assert kb.git("status", "--porcelain") == "A  notes/mine.md"  # staged by the user, and not in the commit
    assert kb.git("show", "--name-status", "--format=%an %s", "HEAD").split("\n") == [f"brain forget: {kb.doc}", "", f"D\traw/web/{kb.w.rev}.md"]
    assert rows(kb, "revision", "claim", "claim_state_event") == before and kb.sql("SELECT * FROM document WHERE doc_id<>?", kb.doc) == others
    assert kb.sql("SELECT kind, origin, canonical_url, title, author, published_at, refresh_policy, last_checked_at, etag FROM document WHERE doc_id=?", kb.doc) == [(None, "forgotten", None, None, None, None, "never", None, None)]
    assert kb.sql("SELECT claim_id FROM claim_evidence") == [(B,)]
    assert kb("quote", kb.other, POOL)["found"] and kb("read", kb.other)["untrusted_text"]
    assert forget(kb, kb.doc)["status"] == "already_forgotten"

    # every command agrees
    assert codes(kb("doctor")) == set()
    assert fails(kb, "read", kb.w.rev) == fails(kb, "quote", kb.w.rev, WAIT) == "SOURCE_FORGOTTEN"
    assert kb("search", "quokkas")["evidence"] == [] and kb("rebuild")["sources"] == 1 and kb("search", "quokkas")["words_not_found"] == ["quokkas"]
    found = claims(kb.w, "list")
    assert (found[A]["state"], found[A]["evidence"], len(found[B]["evidence"])) == ("current", [], 1)
    r = kb("wiki", "check", code=2)
    assert {f["code"] for f in r["findings"] if f["severity"] == "error"} == {"SOURCE_FORGOTTEN", "CLAIM_NO_EVIDENCE"}
    assert "wiki/concepts/p0.md:14" in {f["target"] for f in r["findings"] if f["code"] == "SOURCE_FORGOTTEN"}
    kb.git("commit", "-qm", "my note", "--no-verify")
    assert codes(kb("doctor", "--repair")) == set() and kb.sql("SELECT claim_id FROM claim_evidence") == [(B,)]

    # the user edits the page, and the last copy is gone
    kb.w.begin()
    kb.w.edit("concepts/p0.md", page(0, claim(kb.w, B, POOL, 2, rev=kb.other)))
    kb.w.log("less")
    r = kb.w.run("commit", "-m", "less", "wiki/concepts/p0.md", "wiki/log.md")
    assert r["ok"] and r["claims"] == {"retired": [A]} and kb("wiki", "check")["ok"]
    kb("rebuild")
    assert where(kb.vault, WAIT) == {"notes/mine.md"} and where(kb.data, WAIT) == set()

    # a new backup and its copy agree too
    store = kb.tmp / "store"
    kb("backup", store)
    v, d = kb.tmp / "r/v", kb.tmp / "r/d"
    assert kb("restore", store, "--vault", v, "--data-dir", d)["ok"]
    copy = {"BRAIN_DATA_DIR": str(d)}
    assert codes(kb("doctor", env=copy)) <= {"BACKUP_SAME_DISK"} and kb("ingest", kb.tmp / "s.md", "--url", "https://e.org/guide", env=copy, code=4)["error"]["code"].endswith("SOURCE_FORGOTTEN")


def test_learning_records_stay(x, site):  # noqa: F811
    """The changelog opened a check. Its text goes; the check, its version and its verdicts stay, and an answer still closes it."""
    release(x, site, C)
    decide(x, C)
    level, open_ = status(x), rechecks(x)
    assert [r["release"] for r in open_] == [RELEASE]
    kept = rows(x.b, *LEARNER)
    verdicts = x.b.sql("SELECT change_id, claim_id, verdict, basis, decided_by, model, decided_at FROM claim_impact ORDER BY rowid")
    rules = x.b.sql("SELECT name, sql FROM sqlite_master ORDER BY name")
    assert where(x.b.data, GONE) and forget(x.b, x.b.logdoc)["learning"] == {"skills": 0, "questions": 0, "verdicts": 1}
    gone(x.b, x.b.logdoc)
    assert where(x.b.data, GONE, "has now been removed") == set() and where(x.b.vault, GONE) == set()
    assert rows(x.b, *LEARNER) == kept and x.b.sql("SELECT name, sql FROM sqlite_master ORDER BY name") == rules
    assert x.b.sql("SELECT change_id, claim_id, verdict, basis, decided_by, model, decided_at FROM claim_impact ORDER BY rowid") == verdicts
    assert x.b.sql("SELECT DISTINCT rationale FROM claim_impact WHERE basis='human'") == [("I read it",)]
    with sqlite3.connect(x.b.data / "state.sqlite") as c, pytest.raises(sqlite3.IntegrityError):
        c.execute("UPDATE claim_impact SET rationale=''")
    assert status(x) == level
    now, = rechecks(x)
    assert (now["release"], now["target_version"], now["claims"][0]["reason"], now["claims"][0]["section"]) == (RELEASE, "0.28.0", "I read it", None)
    assert x.b("change", "list")["changes"] == [] and x.b("change", "compare")["claims"] == [] and waiting(x.b).keys() == {C}
    # now the source of the claims
    r = forget(x.b, x.b.doc)
    assert r["learning"] == {"skills": 1, "questions": 2, "verdicts": 0} and {k["claim_id"] for k in r["claims"]} == {A, B, C}
    gone(x.b, x.b.doc)
    assert where(x.b.data, PROXY) == set() and rows(x.b, *LEARNER) == kept
    assert probe(x)["competencies"][0]["last_recheck"]["status"] == "satisfied" and rechecks(x) == []
    assert codes(x.b("doctor")) == set()


def test_candidates_of_a_removed_source_do_not_wait(lib, site):  # noqa: F811
    put(site, {"Timeouts": "Now it waits nine seconds.", "Pools": POOL, "Proxies": PROXY})
    run(lib, lib.doc)
    assert waiting(lib).keys() == {A} and lib("change", "list")["changes"]
    assert forget(lib, lib.doc)["removes"]["revisions"] == [f"{lib.doc}.r1", f"{lib.doc}.r2"]
    gone(lib, lib.doc)
    assert where(lib.data, "nine seconds") == set() and "state.sqlite" not in where(lib.data, WAIT)  # the reason of the rule had the lost words; another source has them too
    assert waiting(lib) == {} and lib("change", "list")["changes"] == [] and fails(lib, "change", "show", f"{lib.doc}.r2") == "SOURCE_FORGOTTEN"
    assert fails(lib, "schedule", "set", "weekly", lib.doc) == fails(lib, "refresh", lib.doc) == "SOURCE_FORGOTTEN" and lib("schedule", "list")["sources"] == []
    count = len(site.requests)
    assert run(lib, "--all")["skipped"]["not_from_the_web"] == 0 and "/guide.md" not in site.paths()[count:]
    assert codes(lib("doctor")) == set()


def test_shared_content_stays(kb):
    twin = kb("ingest", kb.tmp / "s.md", "--url", "https://e.org/copy")["rev_id"]
    same = kb("ingest", kb.file("t.txt", f"# Secret guide  \n\n{WAIT}\n\n{ONLY}\n"), "--url", "https://e.org/third")["doc_id"]
    assert forget(kb, kb.doc)["same_content"] == sorted([{"doc_id": twin[:-3], "shares": "original"}, {"doc_id": same, "shares": "text"}], key=lambda r: r["doc_id"])
    assert "has the same original and is not touched" in gone(kb, kb.doc)
    assert codes(kb("doctor")) == set() and ONLY in kb("read", twin)["untrusted_text"]
    assert kb.sql("SELECT count(*) FROM finding WHERE target=?1 OR detail LIKE '%'||?1", kb.doc) == [(0,)]
    gone(kb, twin)
    assert len([p for p in (kb.data / "blobs").rglob("*") if p.is_file()]) == 2  # now nobody needs the original
    assert codes(kb("doctor")) == set() and kb("ingest", kb.file("u.md", f"# Secret guide\n\n{WAIT}\n\n{ONLY}\n\n"), "--url", "https://e.org/4")["same_text_as"] == [{"doc_id": same, "url": "https://e.org/third"}]


def test_private_source(ready):
    rev = ready("ingest", ready.file("p.md", f"# Salary talk\n\n{ONLY}\n"), "--sensitivity", "private", "--url", "https://e.org/salary")["rev_id"]
    r = forget(ready, rev)
    assert (r["private"], r["title"], r["url"], r["removes"]["restricted"]) == (True, None, None, [f"restricted/{rev}.md"]) and "alary" not in json.dumps(r)
    assert forget(ready, rev, "--private")["title"] == "Salary talk"
    assert "Salary talk" in gone(ready, rev)
    assert where(ready.data, ONLY, "Salary talk") == where(ready.vault, ONLY, "Salary talk") == set() and codes(ready("doctor")) == set()


# ---- dashboards

def test_dashboards(lib, site):  # noqa: F811
    """Generated pages go, pages with the user's text stay. A removed source is not counted until it comes back."""
    dash, bad = Page(lib), site.add("/lost_page", "x", status=404)
    load(lib, [bad])
    lib("work")
    lost = lib.sql("SELECT doc_id FROM document WHERE canonical_url=?", bad)[0][0]
    put(site, {"Timeouts": "Now it waits nine seconds.", "Pools": POOL, "Proxies": PROXY})
    lib("ingest", lib.url)
    dash()
    states = dash.numbers("Sources by state")
    assert states["failed"] == 1 and dash.todo()["unread_versions"][0] == 1 and lib.doc in json.dumps(dash.result)
    assert "lost_page" in dash.text and bad not in dash.text  # the page writes an address in other characters
    r = forget(lib, bad)
    assert r["removes"]["dashboards"] == ["dashboards/knowledge.md"] and r["pages"] == []
    gone(lib, bad)
    assert not dash.path.exists()
    dash()
    assert dash.numbers("Sources by state") == states | {"failed": 0} and "lost_page" not in json.dumps(dash.result) + dash.text and lost not in json.dumps(dash.result)
    states["failed"] = 0

    # one page that the user changed, a copy of one, and a generated page
    mine = dash.text.replace("## Backup", f"I must read {lib.doc} again\n\n## Backup")
    dash.path.write_text(mine)
    copy = (dash(), dash.one["copy"])[1]
    old = lib.vault / "dashboards/knowledge.edited-20260101T000000Z.md"
    old.write_text(dash.text)  # the name says that it is a copy of the user, although its text is as generated
    r = forget(lib, lib.doc)
    assert r["removes"]["dashboards"] == ["dashboards/knowledge.md"]
    assert {p["file"] for p in r["pages"] if p["file"].startswith("dashboards/")} == {copy, "dashboards/" + old.name}
    line = mine.split("\n").index(f"I must read {lib.doc} again") + 1
    assert {"file": copy, "line": line, "quote": None} in r["pages"] and any("dashboards/" in s["step"] for s in r["next"])
    dash.path.write_text(mine)  # not a copy yet, but it has the user's text too
    r = forget(lib, lib.doc)
    assert r["removes"]["dashboards"] == [] and "dashboards/knowledge.md" in {p["file"] for p in r["pages"]}
    out = gone(lib, lib.doc)
    assert f"{copy}:{line}" in out and (lib.vault / copy).read_text() == dash.path.read_text() == mine and old.exists()
    assert forget(lib, lib.doc)["status"] == "already_forgotten"
    for p in (lib.vault / "dashboards").iterdir():
        p.unlink()

    dash()
    now = dash.numbers("Sources by state")
    assert sum(now.values()) == sum(states.values()) - 1 and "unread_versions" not in dash.todo()
    assert lib.doc not in dash.text + json.dumps(dash.result)
    assert "**Monitored:** 0 of 4 active claims" in dash.text and "old_claims" not in dash.todo() and "removed_claims" not in dash.todo()
    forget(lib, lib.doc, "--allow")
    dash()
    assert dash.numbers("Sources by state") == now  # permitted, but not stored
    assert lib("ingest", lib.url)["rev_id"] == f"{lib.doc}.r3"
    dash()
    assert sum(dash.numbers("Sources by state").values()) == sum(states.values()) and f"{lib.doc}.r3" in dash.text and "unread_versions" not in dash.todo()
    put(site, {"Timeouts": "Now it waits ten seconds.", "Pools": POOL, "Proxies": PROXY})
    lib("ingest", lib.url)
    dash()
    assert dash.todo()["unread_versions"][0] == 1


# ---- it does not come back

def test_it_is_not_stored_again_until_the_user_wants_it(web, site):
    url = site.add("/a.md", f"# Zoo\n\n{ONLY}\n", "text/markdown")
    short, waits = site.redirect("/short", "/a.md"), site.add("/waits.md", "# W\n\nNever read by brain so far.\n", "text/markdown")
    load(web, [short, waits, site.redirect("/later", "/a.md")])
    doc = web("ingest", short)["doc_id"]
    never = web.sql("SELECT doc_id FROM document WHERE canonical_url=?", waits)[0][0]
    gone(web, short)
    gone(web, waits)  # a page that waits for its first download
    assert {f for f in where(web.data, "/a.md", "/waits.md", "Zoo") if not f.startswith("blobs/")} == set()  # the posts keep their own text, with the addresses
    count = len(site.requests)
    for again in (url, short, waits, url + "?utm_source=x"):
        assert fails(web, "ingest", again) == "SOURCE_FORGOTTEN"
    assert len(site.requests) == count  # the site was not asked
    assert fails(web, "ingest", web.file("f.md", "# Other words\n\nBut the same address.\n"), "--url", url) == "SOURCE_FORGOTTEN"
    load(web, [url, waits])
    r = web("import", web.file("i.jsonl", json.dumps({"contract": "SourceItem/1", "origin": "demo", "url": url, "text": ONLY, "captured_at": "2026-12-20T00:00:00Z"})))
    assert r["skipped"] == {"removed by the user with brain forget": 1} and r["new_document"] == 0
    assert web("import", web.tmp / "i.jsonl", "--dry-run")["skipped"] == r["skipped"]
    r = web("work", "--retry-failed")
    assert (r["stored"], r["failed"]) == (0, 1) and "/waits.md" not in site.paths()  # /later leads to it; brain learns this only from the site
    assert run(web, "--all")["checked"] == 0
    assert where(web.data, ONLY) == where(web.vault, ONLY) == set() and codes(web("doctor")) == set()
    assert forget(web, never)["status"] == "already_forgotten"

    assert fails(web, "forget", web.sql("SELECT doc_id FROM document WHERE origin='demo' LIMIT 1")[0][0], "--allow") == "NOT_FORGOTTEN"
    assert forget(web, url, "--allow")["status"] == "allowed" and web.sql("SELECT count(*) FROM revision WHERE doc_id=?", doc) == [(1,)]
    r = web("ingest", url)
    assert (r["doc_id"], r["rev_id"], r["status"]) == (doc, f"{doc}.r2", "new_document") and ONLY in web("read", r["rev_id"])["untrusted_text"]
    assert fails(web, "read", f"{doc}.r1") == "SOURCE_FORGOTTEN" and codes(web("doctor")) == set()
    assert web("ingest", url)["status"] == "unchanged" and [h["owner_id"] for h in web("search", "quokkas")["evidence"]] == [f"{doc}.r2"]
    site.add("/a.md", f"# Zoo\n\n{ONLY}\n\nMore words are here now.\n", "text/markdown")
    assert run(web, doc)["changed"][0]["from_rev"] == f"{doc}.r2"
    gone(web, doc)
    assert where(web.data, ONLY) == where(web.vault, ONLY) == set() and fails(web, "ingest", url) == "SOURCE_FORGOTTEN" and codes(web("doctor")) == set()


def test_a_file_and_a_post(ready):
    f = ready.file("n.md", f"# N\n\n{ONLY}\n")
    gone(ready, ready("ingest", f)["doc_id"])
    assert fails(ready, "ingest", f) == "SOURCE_FORGOTTEN"
    load(ready, ["https://e.org/linked"])
    post = ready.sql("SELECT doc_id FROM document WHERE origin='demo'")[0][0]
    assert forget(ready, post)["removes"]["links"] == 1
    gone(ready, post)
    assert ready.sql("SELECT count(*) FROM document_link") == [(0,)] and ready.sql("SELECT count(*) FROM document WHERE canonical_url='https://e.org/linked'") == [(1,)]
    assert load(ready, ["https://e.org/linked"])["skipped"] == {"removed by the user with brain forget": 1}


def test_the_file_returns_from_git(kb):
    gone(kb, kb.doc)
    kb.git("revert", "--no-edit", "HEAD")
    assert where(kb.vault, ONLY)
    for option in ((), ("--repair",)):
        assert codes(kb("doctor", *option, code=2)) == {"RAW_FORGOTTEN"}
    assert kb("search", "quokkas")["evidence"] == [] and "SOURCE_FORGOTTEN" in codes(kb("wiki", "check", code=2))
    assert forget(kb, kb.doc)["removes"]["raw"] == [f"raw/web/{kb.w.rev}.md"]
    gone(kb, kb.doc)
    assert where(kb.vault, ONLY) == set() and codes(kb("doctor")) == set()


def test_an_older_backup_with_the_newer_vault(kb):
    store = kb.tmp / "store"
    kb("backup", store)
    assert str(store) in gone(kb, kb.doc)
    assert where(store, ONLY, skip=()) and kb("backup", store, "--verify")["ok"]  # the old copy still has it, and the command says so
    kb.data.rename(kb.tmp / "lost")
    r = kb("restore", store, "--keep-vault", code=2)
    assert codes(r) - {"BACKUP_SAME_DISK"} == {"FORGOTTEN_IN_GIT"}
    assert codes(kb("doctor", "--repair", code=2)) - {"BACKUP_SAME_DISK"} == {"FORGOTTEN_IN_GIT"} and where(kb.data, ONLY)  # a line in Git is not a person
    gone(kb, kb.doc)
    assert where(kb.data, ONLY) == set() and codes(kb("doctor")) - {"BACKUP_SAME_DISK"} == set()


# ---- a stop at any moment

@pytest.mark.parametrize("part", range(4))
def test_a_stop_is_completed(kb, part):
    """SIGKILL at 20 moments after the confirmation, five in each part. Each one starts from a copy of the same vault.
    The first stop of each part is certainly in the middle; the others are shares of a measured time and can also be before or after it."""
    kb("search", "quokkas")
    clean = kb.tmp / "clean"
    shutil.copytree(kb.vault, clean / "vault")
    shutil.copytree(kb.data, clean / "data")
    answered = []
    gone(kb, kb.doc, meanwhile=lambda: answered.append(time.time()))
    whole, seen = time.time() - answered[0], []
    state = "SELECT json_extract(value, '$.state') FROM meta WHERE key GLOB 'forgotten:*'"

    def in_the_middle():
        """Wait for the mark, then a little more. The open read keeps the program from its last step, so it cannot end before the kill."""
        end = time.time() + 40
        while kb.sql(state) != [("open",)]:
            assert time.time() < end, "the confirmation was not recorded"
            time.sleep(0.002)
        time.sleep(whole * part / 4)

    for i in (None, *range(part, 16, 4)):
        shutil.rmtree(kb.vault)
        shutil.rmtree(kb.data)
        shutil.copytree(clean / "vault", kb.vault)
        shutil.copytree(clean / "data", kb.data)
        if i is None:
            reader = sqlite3.connect(f"file:{kb.data / 'state.sqlite'}?mode=ro", uri=True, isolation_level=None)
            reader.execute("BEGIN")
            assert reader.execute(state).fetchall() == []
            person(kb, "forget", kb.doc, stop=in_the_middle)
            reader.close()
        else:
            person(kb, "forget", kb.doc, stop=lambda: time.sleep(whole * i / 16))
        mark = kb.sql(state)
        seen.append((mark[0][0] if mark else None, kb.git("log", "-1", "--format=%s").startswith("forget"), bool(where(kb.vault, ONLY)), bool(where(kb.data / "blobs", ONLY))))
        assert i is not None or mark == [("open",)], (whole, seen)
        if not mark:  # before the confirmation was recorded: nothing happened
            assert codes(kb("doctor")) == set() and ONLY in kb("read", kb.w.rev)["untrusted_text"]
            continue
        if mark == [("open",)]:
            assert "FORGET_UNFINISHED" in codes(kb("doctor", code=2)) and fails(kb, "ingest", kb.tmp / "s.md", "--url", "https://e.org/guide") == "FORGET_UNFINISHED"
            assert fails(kb, "forget", kb.doc, "--allow") == "FORGET_UNFINISHED"
            if part % 2 if i is None else i % 8 < 4:
                assert codes(kb("doctor", "--repair")) == set()
            else:
                gone(kb, kb.doc)
        assert codes(kb("doctor")) == set(), i
        assert where(kb.data, ONLY, WAIT, "Secret guide") == set() and where(kb.vault, ONLY) == set() and kb.git("status", "--porcelain") == "", i
        assert forget(kb, kb.doc)["status"] == "already_forgotten" and kb("quote", kb.other, POOL)["found"]
    print(whole, *seen, sep="\n")  # state, commit made, raw file there, original there


# ---- Git

def test_the_printed_steps_remove_the_text_from_history(kb):
    kb.w.begin()
    kb.w.edit("concepts/p0.md", page(0, claim(kb.w, B, POOL, 2, rev=kb.other)))
    kb.w.log("less")
    kb.w.run("commit", "-m", "less", "wiki/concepts/p0.md", "wiki/log.md")
    kb.git("tag", "old", "HEAD~1")
    r = forget(kb, kb.doc)
    assert r["pages"] == [] and r["history"]["quotes"] == [WAIT]
    gone(kb, kb.doc)
    past = lambda: kb.git("log", "--all", "-p", "--format=%B") + "".join(kb.git("cat-file", "-p", o) for o in kb.git("cat-file", "--batch-all-objects", "--batch-check=%(objecttype) %(objectname)").split("\n") if o[:4] == "blob" for o in [o[5:]])
    assert ONLY in past() and "Secret guide" in past()
    steps = [s["command"] for s in r["next"] if s["command"] and not s["command"].startswith("brain backup")]
    assert len(steps) == 3
    for command in steps:
        if command.startswith("brain "):
            command = f"{BRAIN.parent}/{command}"
        p = subprocess.run(["/bin/sh", "-c", command], capture_output=True, text=True, env=kb.env, cwd=kb.tmp)
        assert p.returncode == 0, (command, p.stdout, p.stderr)
    assert not any(t in past() for t in (ONLY, WAIT, "Secret guide")) and POOL in past()
    assert codes(kb("doctor")) == set() and kb("wiki", "check")["ok"] and claims(kb.w, "list")[B]["evidence"]
    assert fails(kb, "ingest", kb.tmp / "s.md", "--url", "https://e.org/guide") == "SOURCE_FORGOTTEN"
    assert kb.w.add(1, "Work goes on.")["ok"]


def test_nothing_happens_during_a_merge(kb):
    kb.git("checkout", "-qb", "side")
    kb.w.human("notes/a.md", "one")
    kb.git("checkout", "-q", "main")
    kb.w.human("notes/a.md", "two")
    subprocess.run(["git", "-C", kb.vault, "-c", "user.name=Test", "-c", "user.email=test@example.org", "merge", "side"], capture_output=True, env=kb.env)
    assert (kb.vault / ".git/MERGE_HEAD").exists()  # the conflict waits for the user
    code, out = person(kb, "forget", kb.doc)
    assert code == 4 and "GIT_BUSY" in out and kb.sql("SELECT count(*) FROM meta WHERE key GLOB 'forgotten:*'") == [(0,)] and ONLY in kb("read", kb.w.rev)["untrusted_text"]
