"""`brain dashboards`: the generated page dashboards/knowledge.md (E2E-33). Each test reads the page as a person or Obsidian would."""
import json
import re
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jsonschema
import pytest
from conftest import codes
from test_claims import line
from test_import import export, item, link, post
from test_refresh import DOC, POOL, WAIT, put
from test_run import SCHEMA, Wiki, page

A, B, C, D = "clm-aaaaaaaa", "clm-bbbbbbbb", "clm-cccccccc", "clm-dddddddd"
EVIL = "[[evil]] ![[x]] <img src=x onerror=a()> `= dv.x` `$= dv` #tag %%c%% $m$ ==hi== **b** _i_ | https://evil.example www.evil.example a@evil.example [k:: v] {{t}} <% t %> &lt;b&gt; ^clm-x \\ ~~s~~"


class Page:
    def __init__(self, brain):
        self.b, self.path = brain, brain.vault / "dashboards/knowledge.md"

    def __call__(self, *args):
        r = self.b("dashboards", *(args or ("knowledge",)))
        jsonschema.validate(r, {"$ref": "#/$defs/DashboardResult", **SCHEMA})
        self.result, self.one = r, r["pages"][0]
        self.text = self.path.read_text()
        return self.text

    def todo(self):
        return {x["what"]: (x["count"], x["command"]) for x in self.one["attention"]}

    def part(self, title):
        return re.search(rf"^## {title}\n(.*?)(?=^## |^<!-- )", self.text, re.S | re.M)[1]

    def rows(self, title):
        cells = [[x.strip() for x in row.strip("| ").split("|")] for row in self.part(title).split("\n") if row.startswith("| ")]
        return {r[0]: r[1:] for r in cells[1:]}

    def numbers(self, title):
        return {k: int(v[0]) for k, v in self.rows(title).items()}

    def targets(self):
        return re.findall(r"\[\[([^\]|]+)\|([^\]]*)\]\]", self.text)


@pytest.fixture
def dash(ready):
    return Page(ready)


def dump(brain):
    c = sqlite3.connect(brain.data / "state.sqlite")
    try:
        return list(c.iterdump())
    finally:
        c.close()


def files(brain):
    return {p.relative_to(brain.tmp).as_posix(): p.read_bytes() for root in (brain.vault, brain.data) for p in root.rglob("*")
            if p.is_file() and "/.git/" not in p.as_posix() and not p.name.startswith("state.sqlite") and p.parent.name != "dashboards"}


def set_(brain, sql, *args):
    with sqlite3.connect(brain.data / "state.sqlite") as c:
        c.execute(sql, args)


def ago(days):
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def untimed(text):
    return re.sub(r"Made by .*|<!-- brain:.*", "", text)


def cite(rev, quote, key, note=1, kind="sourced"):
    return f"- A statement.[^{note}] [class:: {kind}] [applies:: pkg:pypi/httpx >=0.18] ^{key}\n\n[^{note}]: [[{rev}|S]] — \"{quote}\"\n"


def test_a_new_vault(dash):
    text = dash()
    assert dash.one["path"] == "dashboards/knowledge.md" and dash.one["attention"] == [] and dash.result["findings"] == [] and dash.one["copy"] is None
    assert "Nothing in the stored data asks for work. This does not mean that everything was checked." in text
    assert set(dash.numbers("Sources by state").values()) == {0} and "There are no pages." in dash.part("Wiki pages") and "There are no tracked claims" in dash.part("Tracked claims")
    assert "No open findings" in dash.part("Open findings") and "There is no backup" in dash.part("Backup")
    assert dash.b.git("status", "--porcelain") == "" and dash("knowledge") and dash.b("dashboards", "other", code=1)["error"]["code"] == "BRAIN_E_USAGE"


def test_e2e_33_sources_by_state(web, site):
    dash, wiki = Page(web), Wiki(web)
    good, bad, later = put(site, DOC, "/good"), site.add("/bad", "x", status=404), put(site, DOC, "/later")
    web("import", export(web, [post(1, "Look https://t.co/a", **link(good)), post(2, "And https://t.co/a", **link(bad)), post(3, "Old", quoted_tweet={"tweet_id": "9", "full_text": "Q", "author": {"screen_name": "b"}})]))
    assert web("work")["failed"] == 1
    web("import", export(web, [post(4, "Later https://t.co/a", **link(later))], "y.json"))
    used = web("ingest", web.file("u.md", f"# Used\n\n{WAIT}\n"))["rev_id"]
    web("ingest", web.file("q.md", f"# Asked for\n\n{POOL}\n"))
    aside = web("ingest", web.file("s.md", "# Aside\n\nNothing useful is in this text.\n"))["doc_id"]
    set_(web, "UPDATE document SET triage='skipped' WHERE doc_id=?", aside)
    wiki.add(0, "Text.", "ingest", "--source", used)
    # an address that leads to another document is no source of its own
    set_(web, "INSERT INTO document(doc_id,origin,canonical_url,merged_into,captured_at) VALUES('res_000000000000','link','https://e.org/old',?,'2026-01-01T00:00:00Z')", aside)
    dash()
    assert dash.numbers("Sources by state") == {"captured": 2, "failed": 1, "indexed only": 5, "queued": 1, "synthesized": 1, "set aside": 1}
    part = dash.part("Sources by state")
    assert "|Asked for]]" in part and "HTTP 404" in part and "/bad" in part and "Used" not in part and "Aside" not in part
    assert dash.todo()["queued_sources"] == (1, "brain dashboards --json") and dash.todo()["downloads"] == (1, "brain work")
    assert [x["title"] for x in dash.one["details"]["queued"]] == ["Asked for"] and len(dash.one["details"]["failed"]) == 1
    assert dash.part("Open findings").strip() == "No open findings are recorded."  # the failed page is counted once
    web("work")
    dash()
    assert dash.numbers("Sources by state")["captured"] == 1 and "downloads" not in dash.todo()  # brain never fetches the quoted post


def test_long_lists_are_cut_and_json_has_all(dash):
    for i in range(12):
        dash.b("ingest", dash.b.file(f"{i}.md", f"# Title {i:02}\n\nA different text with the number {i}.\n"))
        set_(dash.b, "UPDATE document SET captured_at=? WHERE title=?", f"2026-01-{i + 1:02}T00:00:00Z", f"Title {i:02}")
    dash()
    assert re.findall(r"\|(Title \d\d)\]\]", dash.part("Sources by state")) == [f"Title {i:02}" for i in range(11, 1, -1)] and "… and 2 more" in dash.text
    assert len(dash.one["details"]["queued"]) == 12 and dash.todo()["queued_sources"][0] == 12


def test_e2e_33_wiki_pages_and_checks(dash):
    wiki = Wiki(dash.b)
    rev = dash.b("ingest", dash.b.file("s.md", f"# S\n\n{WAIT}\n"))["rev_id"]
    for i, body in enumerate(("Text.", "See [[p0]].", f"See [[p0]], [[p1]].\n\n{cite(rev, WAIT, A)}")):
        wiki.add(i, body)
    wiki.human("wiki/topics/t.md", page(3, "See [[p2]].", "Overview").replace("type: concept", "type: topic").replace("status: active", "status: draft"))
    wiki.edit("index.md", wiki.read("index.md") + "- [[t]]\n- [[p0]]\n")
    (wiki.w / "concepts/p1.md").write_text(page(1, "See [[p0]] and [[gone]]."))
    (wiki.w / "concepts/p2.md").write_text(page(2, f"See [[p1]].\n\n{cite(rev, WAIT.replace('five', 'nine'), A)}").replace("status: active", "status: strange"))
    dash()
    real = dash.b("wiki", "check", code=2)
    n = {s: sum(f["severity"] == s for f in real["findings"]) for s in ("error", "warn")}
    assert dash.rows("Wiki pages") == {"topic": ["1", "0", "0", "0", "0"], "concept": ["0", "2", "0", "0", "1"]}
    part = dash.part("Wiki pages")
    assert f"errors: {n['error']}, warnings: {n['warn']}, quotes that were found in their sources: {real['quotes_verified']}." in part and dash.todo()["page_errors"] == (n["error"], "brain wiki check")
    broken = next(i for i, x in enumerate(wiki.read("concepts/p1.md").split("\n"), 1) if "gone" in x)
    assert f"[[wiki/concepts/p1|Page 1]], line {broken}: error `LINK_BROKEN`" in part and "`QUOTE_NOT_FOUND`" in part and "`PAGE_ORPHAN`" in part
    assert any("five seconds" in f["detail"] for f in real["findings"]) and "seconds" not in dash.text  # the check quotes the source, the page does not
    assert "cannot say if a statement is correct" in part


@pytest.fixture
def claimed(web, site):
    """Four claims: a monitored one, one with a schedule that nobody followed, one without a schedule, and one from a file."""
    dash, wiki = Page(web), Wiki(web)
    dash.site, dash.wiki, dash.doc, revs = site, wiki, {}, []
    for name in ("fresh", "late", "free"):
        dash.doc[name] = web("ingest", put(site, {**DOC, "Name": f"The name of this page is {name}, as you can see."}, f"/{name}"))["doc_id"]
        revs.append(f"{dash.doc[name]}.r1")
    revs.append(web("ingest", web.file("own.md", f"# Own\n\n{POOL}\n"))["rev_id"])
    web("schedule", "set", "weekly", dash.doc["fresh"], dash.doc["late"])
    set_(web, "UPDATE document SET last_checked_at=? WHERE doc_id=?", ago(9), dash.doc["late"])
    wiki.add(0, "\n".join(cite(r, POOL, k, i) for i, (r, k) in enumerate(zip(revs, (A, B, C, D)), 1)))
    return dash


def test_claims_and_why_they_are_not_monitored(claimed):
    dash = claimed
    dash()
    part = dash.part("Tracked claims")
    assert dash.numbers("Tracked claims") == {"current": 4, "under review": 0, "superseded": 0, "retired": 0} and "**Monitored:** 1 of 4" in part
    why = {re.search(r"because (.*?) \(", x)[1]: re.findall(r"#\^(clm-\w+)\|", x) for x in part.split("Not monitored, ")[1:]}
    assert why == {"no source has a schedule": [C], "the last check of its source is too old": [B], "it has no source that `brain` can fetch": [D]}
    listed = dash.b("schedule", "list")["claims"]
    assert {x["claim_id"] for x in listed["not_monitored"]} == {B, C, D} and listed["monitored"] == 1
    # sources: one overdue, one waits, one without a schedule, one that cannot be fetched
    assert list(dash.numbers("Checks for new versions").values()) == [1, 0, 1, 1, 1] and dash.todo()["due_sources"] == (1, "brain schedule list --due")
    set_(dash.b, "UPDATE document SET last_checked_at=? WHERE doc_id=?", ago(7.5), dash.doc["fresh"])
    dash()
    assert list(dash.numbers("Checks for new versions").values()) == [1, 1, 0, 1, 1] and dash.todo()["due_sources"][0] == 2
    assert re.findall(r"\[\[raw/web/([^|]+)\|", dash.part("Checks for new versions")) == [f"{dash.doc['late']}.r1", f"{dash.doc['fresh']}.r1"]  # the longest overdue first
    dash.b("schedule", "set", "weekly", dash.doc["free"])
    set_(dash.b, "UPDATE document SET last_checked_at=? WHERE doc_id=?", ago(30), dash.doc["free"])
    dash()
    assert re.findall(r"\[\[raw/web/([^|.]+)", dash.part("Checks for new versions")) == [dash.doc[x] for x in ("free", "late", "fresh")]
    dash.b("claim", "set", A, "under_review")
    dash()
    assert dash.numbers("Tracked claims")["under review"] == 1 and dash.todo()["decide_claims"] == (1, "brain claim list --recheck")


def test_a_source_that_a_page_quotes_does_not_wait(claimed):
    """No run named these sources with --source."""
    dash = claimed
    waits = lambda: (dash(), [dash.numbers("Sources by state")[k] for k in ("queued", "synthesized")], dash.todo().get("queued_sources", (0,))[0], [x["rev_id"] for x in dash.one["details"]["queued"]])[1:]
    assert waits() == ([0, 4], 0, [])
    put(dash.site, {**DOC, "Pools": f"{POOL} And one new sentence."}, "/free")
    new = dash.b("ingest", f"http://{dash.site.host}/free")["rev_id"]
    assert new.endswith(".r2") and waits() == ([1, 3], 1, [new])  # the page quotes only the older text
    dash.wiki.human("wiki/concepts/p1.md", page(1, cite(new, POOL.replace("one hundred", "two hundred"), "clm-eeeeeeee")))
    assert "QUOTE_NOT_FOUND" in codes(dash.b("wiki", "check", code=2)) and waits() == ([1, 3], 1, [new])
    dash.wiki.human("wiki/concepts/p1.md", page(1, cite(new, POOL, "clm-eeeeeeee")))
    assert waits() == ([0, 4], 0, [])


def test_a_changed_source_is_not_checked_until_a_command_compares_it(claimed):
    dash, b = claimed, claimed.b
    b("claim", "list")
    put(dash.site, {**DOC, "Pools": "The pool is twenty."}, "/free")
    b("ingest", f"http://{dash.site.host}/free")
    dash()
    assert dash.todo()["unread_versions"] == (1, "brain change list") and "decide_claims" not in dash.todo()
    b("change", "list")
    dash()
    waits = {x["claim_id"] for x in b("claim", "list", "--recheck")["claims"]}
    assert waits == {C} and "unread_versions" not in dash.todo() and dash.todo()["decide_claims"][0] == 1 and "a source change can affect it" in dash.part("Tracked claims")
    assert dash.todo()["compare_claims"] == (len(b("change", "compare")["claims"]), "brain change compare")
    b("change", "decide", C, "unaffected", "--reason", "read it")
    dash()
    assert "decide_claims" not in dash.todo()


def test_claims_that_are_older_than_the_pages(claimed):
    dash = claimed
    dash.wiki.human("wiki/concepts/p0.md", page(0, line(D)))
    dash()
    assert dash.todo()["old_claims"] == (1, "brain claim list") and "**Not checked:** the pages changed" in dash.text and "removed_claims" not in dash.todo()
    dash.b("claim", "list")
    dash()
    assert "old_claims" not in dash.todo() and dash.todo()["removed_claims"] == (3, "brain doctor")
    # a commit that does not touch the wiki changes nothing about claims
    dash.b("ingest", dash.b.file("n.md", "# N\n\nAnother text for the evidence folder.\n"))
    dash()
    assert "old_claims" not in dash.todo()


def test_it_changes_nothing_else_and_repeats_itself(claimed):
    dash, b = claimed, claimed.b
    put(dash.site, {**DOC, "Pools": "The pool is twenty."}, "/free")
    b("ingest", f"http://{dash.site.host}/free")
    dash.wiki.human("wiki/concepts/p0.md", page(0, line(A)))
    dash.site.requests.clear()
    before = dump(b), files(b), b.git("rev-parse", "HEAD"), b.git("status", "--porcelain")
    first = dash()
    set_(b, "PRAGMA user_version=0")
    assert dash() and untimed(dash.text) == untimed(first) and dash.one["copy"] is None
    assert (dump(b), files(b), b.git("rev-parse", "HEAD"), b.git("status", "--porcelain")) == before and dash.site.requests == []
    assert [p.name for p in (b.vault / "dashboards").iterdir()] == ["knowledge.md"]


def test_every_link_leads_to_a_file(claimed):
    dash = claimed
    dash.wiki.human("wiki/topics/Strange #1 [x].md", page(1, "Text.", "Strange"))
    dash()
    assert dash.targets()
    for target, _ in dash.targets():
        path, block, key = target.partition("#^")
        found = dash.b.vault / f"{path}.md"
        assert found.is_file() and (not block or f" ^{key}\n" in found.read_text()), target
    assert "[[wiki/topics/Strange" not in dash.text and "Strange" in dash.text  # no link can hold this name


def test_text_from_sources_adds_nothing_to_the_page(web, site):
    dash = Page(web)
    title = EVIL.replace("\\", "\\\\")
    web("ingest", web.file("e.md", f"Text of a page that is long enough.\n"), "--title", EVIL + "\n# Big\n- x\u202e\u200b")
    Wiki(web).human("wiki/concepts/e.md", page(0, "Text.", "x").replace("title: x", f"title: {title}"))
    dash()
    shown = [text for _, text in dash.targets()]
    assert len(shown) >= 2 and all("evil" in x for x in shown)
    for x in shown:
        assert not re.search(r"[\[\]|<>#^%$`*~\\{}@\u202e\u200b\n]|==|::|:/|www\.|&\w+;|\b_i_\b", x), x
    # outside the links, the page has only its own marks
    rest = re.sub(r"\[\[[^\]]*\]\]", "", dash.text)
    assert "evil" not in rest and "<" not in rest.replace("<!-- brain:", "") and [x for x in dash.text.split("\n") if x.startswith("#")] == [
        "# Knowledge", "## Needs attention", "## Sources by state", "## Checks for new versions", "## Wiki pages", "## Tracked claims", "## Open findings", "## Backup"]


def test_private_sources_stay_hidden(web, site):
    dash = Page(web)
    words = "The secret plan has five steps and one hidden name."
    url = put(site, {"Secret heading": words}, "/hidden-page")
    doc = web("ingest", url, "--sensitivity", "private", "--title", "Secret title")["doc_id"]
    web("ingest", put(site, {"Secret heading": words}, "/open-page"), "--title", "Open title")  # equal text would tell what the private one says
    web("schedule", "set", "weekly", doc)
    set_(web, "UPDATE document SET last_checked_at=? WHERE doc_id=?", ago(20), doc)
    lost = site.add("/hidden-lost", "x", status=404)
    web("import", web.file("p.jsonl", json.dumps(item(url=lost)) + "\n" + json.dumps(item(origin="x", platform_id="7770001112223", text="Secret post", url="https://x.com/a/status/7770001112223"))), "--sensitivity", "private")  # longer than the random part of an ID, which can have 777 by chance
    web("work")
    web("ingest", site.add("/hidden-refused", "x", status=404), "--sensitivity", "private", code=3)
    set_(web, "UPDATE document SET triage='queued' WHERE doc_id='x_7770001112223'")
    dash()
    text = subprocess.run([Path(sys.executable).parent / "brain", "dashboards"], capture_output=True, text=True, env=web.env).stdout
    everything = dash.text + json.dumps(dash.result) + text
    assert not re.search(r"(?i)secret|hidden-|7770001112223", everything) and "Open title" in dash.text and doc not in dash.text
    assert dash.text.count("(private source)") == 4 and "at least one of them private" in dash.text and "(address not shown" in dash.text
    assert dash.numbers("Sources by state") == {"captured": 0, "failed": 1, "indexed only": 0, "queued": 3, "synthesized": 0, "set aside": 0} and "3 of them are private" in dash.text


def test_open_findings_of_public_sources(web, site):
    dash = Page(web)
    for name in ("one", "two"):
        web("ingest", put(site, DOC, f"/{name}"), "--title", f"Copy {name}")
    site.pages.pop("/two")
    web("refresh", "--all", code=0)  # checked a moment ago, so nothing is asked
    web("refresh", web.sql("SELECT doc_id FROM document WHERE title='Copy two'")[0][0], code=3)
    dash()
    part = dash.part("Open findings")
    assert re.search(r"\|Copy two\]\] and \[\[[^|]+\|Copy one\]\]", part) and "|Copy two]]: " in part and "404" in part and "brain review decide" in part
    assert dash.numbers("Sources by state")["queued"] == 2 and len(dash.one["details"]["same_text"]) == 1


@pytest.mark.parametrize("change", ["add", "after", "line", "windows", "own"])
def test_a_change_by_hand_is_never_lost(dash, change):
    dash()
    old = dash.path.read_bytes()
    new = {"add": old.replace(b"## Backup", b"My note\n\n## Backup"), "after": old + b"My note\n", "line": old.replace(b"No open findings", b"Some open findings"),
           "windows": old.replace(b"\n", b"\r\n"), "own": b"\xff my own file"}[change]
    dash.path.write_bytes(new)
    dash()
    copy = dash.one["copy"]
    assert re.fullmatch(r"dashboards/knowledge\.edited-\d{8}T\d{6}Z\.md", copy) and (dash.b.vault / copy).read_bytes() == new and codes(dash.result) == {"DASHBOARD_EDITED"}
    assert "My note" not in dash.text and f"[[{copy[:-3]}|{copy}]]" in dash.text  # a person who reads only the page sees it too
    dash.path.write_bytes(new)
    second = (dash(), dash.one["copy"])[1]
    assert second != copy and (dash.b.vault / copy).read_bytes() == (dash.b.vault / second).read_bytes() == new
    dash()
    assert dash.one["copy"] is None and dash.result["findings"] == [] and second in dash.text
    for p in (copy, second):
        (dash.b.vault / p).unlink()
    assert "by hand" not in dash()


def test_a_link_is_never_followed(dash):
    target = dash.b.vault / "wiki/index.md"
    before = target.read_bytes()
    dash.path.symlink_to(target)
    assert dash.b("dashboards", code=4)["error"]["code"] == "BRAIN_E_DASHBOARD_LINK"
    dash.path.unlink()
    (dash.b.vault / "dashboards").rmdir()
    (dash.b.vault / "dashboards").symlink_to(dash.b.tmp)
    assert dash.b("dashboards", code=1)["error"]["code"] == "BRAIN_E_PATH_OUTSIDE_ROOT"
    assert target.read_bytes() == before and not (dash.b.tmp / "knowledge.md").exists()
    (dash.b.vault / "dashboards").unlink()
    assert dash() and dash.path.is_file()  # a missing folder is made again


def test_other_commands_ignore_the_page(claimed):
    dash, b = claimed, claimed.b
    dash()
    dash.path.write_text("Zebrafish [[nowhere]]")
    dash()
    assert b("search", "Zebrafish")["wiki"] == [] and b("search", "Needs attention")["wiki"] == []
    assert not any("dashboards" in f["target"] for f in b("wiki", "check")["findings"]) and b("doctor")["ok"]
    assert b.git("status", "--porcelain") == "" and b("wiki", "begin", "--op", "lint")["human_files_saved"] == [] and b("wiki", "status")["changed"] == []
    b("wiki", "abort")
    b.git("commit", "--allow-empty", "-qm", "the hook runs")
    b.git("add", "-f", "dashboards/knowledge.md")
    dash()
    assert codes(dash.result) == {"DASHBOARD_IN_GIT"}


def test_the_age_of_the_backup(dash):
    b = dash.b
    b("ingest", b.file("s.md", "# S\n\nA text that has no copy.\n"))
    dash()
    assert "backup" not in dash.todo()  # doctor also says nothing about a new vault
    b("backup", b.tmp / "copy")
    dash()
    assert "0 days ago, on the same disk" in dash.part("Backup") and "backup" not in dash.todo() and "did not check the copy" in dash.text
    set_(b, "UPDATE meta SET value=json_set(value,'$.at',?,'$.same_disk',json('false')) WHERE key='last_backup'", ago(9.5))
    dash()
    assert "9 days ago, on another disk" in dash.part("Backup") and dash.todo()["backup"] == (1, "brain backup") and "BACKUP_OLD" in codes(b("doctor"))
    assert str(b.tmp) not in dash.text
    set_(b, "DELETE FROM meta WHERE key='last_backup'")
    set_(b, "DROP TRIGGER revision_immutable")
    set_(b, "UPDATE revision SET observed_at=?", ago(9))
    dash()
    assert dash.todo()["backup"] == (1, "brain backup") and "There is no backup." in dash.text
