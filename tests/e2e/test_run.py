import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import jsonschema
import pytest
from conftest import ROOT, codes

SCHEMA = json.loads((ROOT / "docs/schemas/contracts.schema.json").read_text())
LETTERS = "abcdefghijklmnopqrstuvwxyz"


def page(n, body, title=None):
    return f"---\nid: pg-aaaaaaa{LETTERS[n]}\ntype: concept\ntitle: {title or f'Page {n}'}\nsummary: One line\ndomain: net\nstatus: active\nupdated: 2026-12-24\n---\n# {title or f'Page {n}'}\n\n{body}\n"


class Wiki:
    """The steps of an agent."""

    def __init__(self, brain):
        self.b, self.w = brain, brain.vault / "wiki"

    def run(self, *args, code=0):
        r = self.b("wiki", *args, code=code)
        if "error" not in r:
            jsonschema.validate(r, {"$ref": "#/$defs/WikiRun", **SCHEMA})
        return r

    def fails(self, name, *args, code=4):
        assert self.run(*args, code=code)["error"]["code"] == f"BRAIN_E_{name}"

    def begin(self, op="change"):
        return self.run("begin", "--op", op)

    def edit(self, name, text):
        (self.w / name).write_text(text)
        return f"wiki/{name}"

    def index(self, add="", drop=None):
        p = self.w / "index.md"
        lines = [x for x in p.read_text().split("\n") if x and (not drop or f"[[{drop}" not in x)]
        p.write_text("\n".join(lines + ([f"- [[{add}|{add}]] — One line (concept, 2026-12-24)"] if add else [])) + "\n")
        return "wiki/index.md"

    def log(self, title):
        with (self.w / "log.md").open("a") as f:
            f.write(f"\n## [2026-12-24] change | {title}\nText.\n")
        return "wiki/log.md"

    def add(self, n, body="Text.", op="change", *args):
        self.begin(op)
        name = self.edit(f"concepts/p{n}.md", page(n, body))
        return self.run("commit", "-m", f"add p{n}", name, self.index(f"p{n}"), self.log(f"p{n}"), *args)

    def agreed(self, n, body, *args):
        """A page with new words of a private source, which the user must approve."""
        self.begin("ingest")
        files = self.edit(f"concepts/p{n}.md", page(n, body)), self.index(f"p{n}"), self.log(f"p{n}")
        r = self.run("commit", "-m", f"add p{n}", *files, *args, code=2)
        assert r["stopped_by"] == "approval" and {q["about"] for q in r["questions"]} == {"private_text"}
        return self.run("commit", "-m", f"add p{n}", *files, *args, "--approve", r["approval"])

    def human(self, name, text):
        (self.b.vault / name).write_text(text)
        self.b.git("add", "-A")
        self.b.git("commit", "-qm", "my edit", "--no-verify")

    def read(self, name):
        return (self.w / name).read_text()


@pytest.fixture
def wiki(ready):
    return Wiki(ready)


def test_e2e_33_a_run_makes_one_checked_commit(wiki):
    rev = wiki.b("ingest", wiki.b.file("s.md", "# S\n\nThe client waits five seconds for the network and stops.\n"))["rev_id"]
    r = wiki.begin("ingest")
    assert r["status"] == "open" and r["changed"] == [] and r["human_files_saved"] == []
    name = wiki.edit("concepts/p0.md", page(0, f'Waits.[^1]\n\n[^1]: [[{rev}|S]] — "waits nine seconds for the network"'))
    files = [name, wiki.index("p0")]
    head = wiki.b.git("rev-parse", "HEAD")
    bad = wiki.run("commit", "-m", "ingest: S", *files, code=2)
    assert bad["stopped_by"] == "check" and {f["code"] for f in bad["findings"] if f["severity"] == "error"} == {"QUOTE_NOT_FOUND", "LOG_CHANGED"} - {"LOG_CHANGED"} | {"LOG_ENTRY"}
    assert wiki.b.git("rev-parse", "HEAD") == head and bad["changed"] == sorted(files)
    wiki.edit("concepts/p0.md", wiki.read("concepts/p0.md").replace("nine", "five"))
    done = wiki.run("commit", "-m", "ingest: S", "--source", rev, *files, wiki.log("S"))
    assert done["status"] == "committed" and done["commit"] == wiki.b.git("rev-parse", "HEAD") and wiki.b.git("status", "--porcelain") == ""
    text = wiki.b.git("log", "-1", "--format=%an%n%B")
    assert text.startswith("brain\ningest: S") and f"Brain-Run: {done['run_id']}" in text and "Brain-Actor: agent" in text and f"Brain-Source: {rev}" in text
    assert wiki.b.sql("SELECT triage FROM document") == [("synthesized",)] and wiki.b.git("rev-parse", "HEAD^") == head
    wiki.fails("NO_RUN", "commit", "-m", "x", name)
    assert wiki.b("doctor")["findings"] == []


def test_e2e_37_one_run_and_the_users_text_is_saved_first(wiki):
    (wiki.b.vault / "notes/idée 1.md").write_text("mine")
    (wiki.w / "concepts/draft.md").write_text("half a sentence")
    (wiki.b.vault / "SCHEMA.md").write_text("changed by me")
    r = wiki.begin()
    assert r["human_files_saved"] == ["notes/idée 1.md", "wiki/concepts/draft.md"] and r["base"] == wiki.b.git("rev-parse", "HEAD")
    assert wiki.b.git("log", "-1", "--format=%an %s") == "human human: save edits" and "Brain-Run" not in wiki.b.git("log", "-1", "--format=%B")
    assert wiki.b.git("status", "--porcelain").split() == ["M", "SCHEMA.md"]
    wiki.fails("WIKI_LOCKED", "begin", "--op", "change")
    wiki.run("abort")
    (wiki.b.vault / "notes/key.md").write_text("AKIA" + "ABCD" * 4)
    head = wiki.b.git("rev-parse", "HEAD")
    wiki.fails("SECRET", "begin", "--op", "change", code=2)
    assert wiki.b.git("rev-parse", "HEAD") == head and wiki.run("status")["run_id"] is None
    (wiki.b.vault / "notes/key.md").unlink()
    with ThreadPoolExecutor(4) as pool:
        codes_ = list(pool.map(lambda _: subprocess.run([Path(sys.executable).parent / "brain", "wiki", "begin", "--op", "change"], capture_output=True, env=wiki.b.env).returncode, range(4)))
    assert sorted(codes_) == [0, 4, 4, 4]


def test_e2e_24_a_human_line_needs_approval(wiki):
    wiki.add(0, "Agent line one.\n\nAgent line two.")
    wiki.human("wiki/concepts/p0.md", wiki.read("concepts/p0.md").replace("Agent line two.", "Agent line two.\n\nMy own example is important.\n\nMy second line."))
    wiki.begin()
    text = wiki.read("concepts/p0.md")
    files = ["wiki/concepts/p0.md", wiki.log("edit")]
    wiki.edit("concepts/p0.md", text.replace("Agent line one.", "Better.").replace("My own example is important.", "An example."))
    head = wiki.b.git("rev-parse", "HEAD")
    r = wiki.run("commit", "-m", "edit", *files, code=2)
    assert r["stopped_by"] == "approval" and [q["text"] for q in r["questions"]] == ["My own example is important."] and r["questions"][0]["file"] == files[0]
    assert wiki.b.git("rev-parse", "HEAD") == head
    assert wiki.run("commit", "-m", "edit", *files, "--approve", "yes", code=2)["stopped_by"] == "approval"
    wiki.edit("concepts/p0.md", text.replace("My own example is important.", "An example.").replace("My second line.", ""))  # more than the user agreed to
    again = wiki.run("commit", "-m", "edit", *files, "--approve", r["approval"], code=2)
    assert len(again["questions"]) == 2
    assert wiki.run("commit", "-m", "edit", *files, "--approve", again["approval"])["status"] == "committed"
    assert "Brain-Approved: yes" in wiki.b.git("log", "-1", "--format=%B")


def test_e2e_24_moved_and_reformatted_lines_are_not_lost(wiki):
    wiki.add(0, "Agent text.")
    wiki.add(1, "Other text.")
    mine = "My own example is long enough to be followed when it moves."
    wiki.human("wiki/concepts/p0.md", wiki.read("concepts/p0.md") + f"\n{mine}\n")
    wiki.begin()
    a = wiki.edit("concepts/p0.md", wiki.read("concepts/p0.md").replace(f"\n{mine}\n", "").replace("updated: 2026-12-24", "updated: 2026-12-25"))
    b = wiki.edit("concepts/p1.md", wiki.read("concepts/p1.md") + f"\n  {mine}\n")
    assert wiki.run("commit", "-m", "move", a, b, wiki.log("move"))["status"] == "committed"
    wiki.begin()
    b = wiki.edit("concepts/p1.md", page(1, "Other text."))
    r = wiki.run("commit", "-m", "remove", b, wiki.log("remove"), code=2)
    assert [q["text"] for q in r["questions"]] == [mine]  # the agent moved it, but a person wrote it


def test_e2e_24_a_deleted_page_and_old_agent_commits(wiki):
    (wiki.w / "concepts/old.md").write_text(page(5, "Written by an agent, saved as a person."))
    wiki.index("old")
    wiki.human("notes/n.md", "x")
    wiki.begin()
    (wiki.w / "concepts/old.md").unlink()
    files = ["wiki/concepts/old.md", wiki.index(drop="old"), wiki.log("delete")]
    assert len(wiki.run("commit", "-m", "delete", *files, code=2)["questions"]) > 5
    wiki.fails("RUN_UNKNOWN", "mark-agent", "nothing", code=1)
    wiki.run("mark-agent", "HEAD")
    assert wiki.run("commit", "-m", "delete", *files)["status"] == "committed"


def test_the_users_edits_during_a_run(wiki):
    wiki.add(0)
    wiki.begin()
    a = wiki.edit("concepts/p1.md", page(1, "Agent."))
    files = [a, wiki.index("p1"), wiki.log("p1")]
    wiki.edit("concepts/p0.md", wiki.read("concepts/p0.md") + "\nTyped by me now.\n")
    (wiki.b.vault / "notes/now.md").write_text("typed now")
    wiki.b.git("add", "notes/now.md")
    e = wiki.run("commit", "-m", "p1", *files, code=4)["error"]
    assert e["code"] == "BRAIN_E_WIKI_OTHER_CHANGES" and "p0.md" in e["message"]
    r = wiki.run("commit", "-m", "p1", *files, "--leave-others")
    assert r["left"] == ["wiki/concepts/p0.md"] and "typed" not in wiki.b.git("show", "HEAD").lower()
    assert "Typed by me now." in wiki.read("concepts/p0.md") and wiki.b.git("diff", "--cached", "--name-only") == "notes/now.md"
    assert wiki.begin()["human_files_saved"] == ["notes/now.md", "wiki/concepts/p0.md"]
    a = wiki.edit("concepts/p1.md", page(1, "Agent again."))
    wiki.b.git("commit", "-qm", "a plugin saved everything", "--no-verify", "--", a)
    wiki.edit("concepts/p1.md", page(1, "More."))
    wiki.fails("WIKI_CHANGED_OUTSIDE", "commit", "-m", "x", a, wiki.log("x"))


def test_a_source_can_arrive_during_a_run(wiki):
    wiki.begin()
    a = wiki.edit("concepts/p0.md", page(0, "x"))
    wiki.b("ingest", wiki.b.file("s.md", "# S\n\nText.\n"))
    assert wiki.run("commit", "-m", "p0", a, wiki.index("p0"), wiki.log("p0"))["status"] == "committed"
    assert len(list(wiki.b.vault.glob("raw/*/*.md"))) == 1 and wiki.b.git("status", "--porcelain") == ""


def test_only_wiki_and_learning(wiki):
    wiki.begin()
    a = wiki.edit("concepts/p0.md", page(0, "x"))
    (wiki.b.vault / "notes/x.md").write_text("x")
    for name in ("notes/x.md", "SCHEMA.md", "/etc/hosts", "../data/brain.toml", "wiki/../notes/x.md"):
        wiki.fails("WIKI_PATH", "commit", "-m", "x", name, code=1)
    wiki.fails("WIKI_NOT_CHANGED", "commit", "-m", "x", "wiki/index.md", code=1)
    wiki.fails("WIKI_NAME_FILES", "commit", "-m", "x")
    (wiki.b.vault / "learning/card.md").write_text("Question")
    r = wiki.run("commit", "-m", "x", str(wiki.b.vault / a), "learning/card.md", wiki.index("p0"), wiki.log("x"))
    assert wiki.b.git("show", "--name-only", "--format=", r["commit"]).split() == ["learning/card.md", "wiki/concepts/p0.md", "wiki/index.md", "wiki/log.md"]
    wiki.begin()
    (wiki.w / "concepts/link.md").symlink_to("/etc/hosts")
    assert "SYMBOLIC_LINK" in codes(wiki.run("commit", "-m", "x", "wiki/concepts/link.md", wiki.log("x"), code=2))


def test_limit_of_new_pages(wiki):
    wiki.begin()
    files = [wiki.edit(f"concepts/p{i}.md", page(i, "x")) for i in range(4)]
    for i in range(4):
        wiki.index(f"p{i}")
    r = wiki.run("commit", "-m", "x", *files, "wiki/index.md", wiki.log("x"), code=2)
    assert [q["about"] for q in r["questions"]] == ["limit"]
    assert wiki.run("commit", "-m", "x", *files, "wiki/index.md", "wiki/log.md", "--approve", r["approval"])["ok"]


def test_e2e_25_abort_keeps_a_patch_and_the_users_edits(wiki):
    wiki.add(0, "Good text.")
    run = wiki.begin()["run_id"]
    a, b = wiki.edit("concepts/p0.md", page(0, "Half of an ed")), wiki.edit("concepts/new ü.md", "partial")
    wiki.log("typed by the user")
    wiki.fails("WIKI_NAME_FILES", "abort")
    r = wiki.run("abort", a, b)
    assert r["status"] == "rolled_back" and r["left"] == ["wiki/log.md"] and "Good text." in wiki.read("concepts/p0.md") and not (wiki.w / "concepts/new ü.md").exists()
    assert "typed by the user" in wiki.read("log.md") and run in r["patch"] and Path(r["patch"]).stat().st_mode & 0o777 == 0o600
    wiki.b.git("apply", r["patch"])
    assert "Half of an ed" in wiki.read("concepts/p0.md") and wiki.read("concepts/new ü.md") == "partial"
    wiki.begin()
    wiki.edit("concepts/p0.md", "broken")
    wiki.run("abort", "--all")
    assert wiki.b.git("status", "--porcelain") == "" and "Half of an ed" in wiki.read("concepts/p0.md")


def test_e2e_25_stop_between_git_and_the_database(wiki):
    rev = wiki.b("ingest", wiki.b.file("s.md", "# S\n\nText.\n"))["rev_id"]
    base = wiki.b.git("rev-parse", "HEAD")
    done = wiki.add(0, "x", "ingest", "--source", rev)

    def stop():
        c = sqlite3.connect(wiki.b.data / "state.sqlite")
        c.execute("UPDATE run SET status='open', result_commit=NULL, ended_at=NULL WHERE run_id=?", (done["run_id"],))
        c.execute("UPDATE document SET triage='queued'")
        c.commit()
        c.close()
        wiki.b.git("read-tree", base)
    stop()
    assert codes(wiki.b("doctor", code=2)) == {"RUN_NOT_RECORDED"}
    assert done["run_id"] in wiki.b("doctor", "--repair")["repaired"][0]
    row = "SELECT status, result_commit FROM run WHERE run_id=?"
    assert wiki.b.sql(row, done["run_id"]) == [("committed", done["commit"])] and wiki.b.git("status", "--porcelain") == ""
    assert wiki.b.sql("SELECT triage FROM document") == [("synthesized",)]
    stop()
    assert wiki.begin()["human_files_saved"] == [] and wiki.b.sql(row, done["run_id"]) == [("committed", done["commit"])]  # the next command repairs it too
    assert codes(wiki.b("doctor")) == {"RUN_OPEN"}


def test_e2e_34_revert(wiki):
    rev = wiki.b("ingest", wiki.b.file("s.md", "# S\n\nText.\n"))["rev_id"]
    wiki.add(0, "First.")
    one = wiki.add(1, "Second.", "ingest", "--source", rev)
    before = {n: wiki.read(n) for n in ("concepts/p0.md",)}
    wiki.add(2, "Third.")
    (wiki.b.vault / "notes/n.md").write_text("mine")
    r = wiki.run("revert", one["run_id"])
    assert r["human_files_saved"] == ["notes/n.md"] and not (wiki.w / "concepts/p1.md").exists() and (wiki.w / "concepts/p2.md").exists()
    assert "p1" not in wiki.read("index.md") and "p0" in wiki.read("index.md") and "p2" in wiki.read("index.md")
    assert "Undo: add p1" in wiki.read("log.md") and "| p1" in wiki.read("log.md")  # the log keeps both facts
    assert wiki.b.git("status", "--porcelain") == "" and wiki.read("concepts/p0.md") == before["concepts/p0.md"] and wiki.b("wiki", "check")["ok"]
    assert wiki.b.sql("SELECT triage FROM document") == [("queued",)] and wiki.b("doctor")["ok"]
    assert wiki.run("revert", r["commit"])["ok"] and "Second." in wiki.read("concepts/p1.md")  # an undo can be undone
    wiki.fails("RUN_UNKNOWN", "revert", "HEAD~99", code=1)
    acquire = wiki.b.sql("SELECT run_id FROM run WHERE op='acquire'")[0][0]
    wiki.fails("RUN_NOT_REVERTIBLE", "revert", acquire, code=1)


def test_e2e_34_revert_stops_if_later_work_depends_on_it(wiki):
    one = wiki.add(0, "First.")
    wiki.add(1, "See [[p0]].")
    head = wiki.b.git("rev-parse", "HEAD")
    r = wiki.run("revert", one["run_id"], code=2)
    assert "LINK_BROKEN" in codes(r) and wiki.b.git("rev-parse", "HEAD") == head and (wiki.w / "concepts/p0.md").exists()
    wiki.human("wiki/concepts/p0.md", wiki.read("concepts/p0.md") + "\nMy line.\n")
    head = wiki.b.git("rev-parse", "HEAD")
    wiki.fails("REVERT_CONFLICT", "revert", one["run_id"])
    assert wiki.b.git("rev-parse", "HEAD") == head and "My line." in wiki.read("concepts/p0.md") and wiki.b.git("status", "--porcelain") == ""


def test_e2e_34_rename_keeps_the_id(wiki):
    wiki.add(0, "First.")
    done = wiki.begin() and None
    (wiki.w / "concepts/p0.md").rename(wiki.w / "concepts/better.md")
    wiki.index("better", drop="p0")
    done = wiki.run("commit", "-m", "rename", "wiki/concepts/p0.md", "wiki/concepts/better.md", "wiki/index.md", wiki.log("rename"))
    assert wiki.b("read", "pg-aaaaaaaa")["id"] == "wiki/concepts/better.md"
    wiki.run("revert", done["run_id"])
    assert wiki.b("read", "pg-aaaaaaaa")["id"] == "wiki/concepts/p0.md"


def test_unfinished_git_operation(wiki):
    wiki.b.git("checkout", "-q", "-b", "x")
    wiki.human("notes/a.md", "1")
    wiki.b.git("checkout", "-q", "main")
    wiki.human("notes/a.md", "2")
    subprocess.run(["git", "-C", wiki.b.vault, "-c", "user.name=u", "-c", "user.email=u@localhost", "merge", "x"], capture_output=True, env=wiki.b.env)
    wiki.fails("GIT_BUSY", "begin", "--op", "change")
