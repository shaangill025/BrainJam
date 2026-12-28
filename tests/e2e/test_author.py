"""Unattended work: the MCP profile `author`, its limits, and `brain wiki merge` (E2E-26, 40, 41). The real server speaks the real protocol, and a person merges in a real terminal."""
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import jsonschema
import pytest
from conftest import ROOT, codes
from test_claims import A, B, OLD, claims, states, wiki  # noqa: F401
from test_forget import person
from test_injection import Watched
from test_mcp import READ, host, permit  # noqa: F401
from test_run import SCHEMA, page

AUTHOR = READ | {"wiki_begin", "wiki_open", "wiki_write", "wiki_check", "wiki_submit"}
SECRET = "The zebra project pays nine hundred coins for every quiet night."


def limits(brain, **values):
    settings = brain.data / "brain.toml"
    settings.write_text(settings.read_text().partition("[unattended]")[0] + "[unattended]\n" + "".join(f"{k} = {v}\n" for k, v in values.items()))


def fact(rev, key, quote=OLD, text="The client waits five seconds."):
    return f'- {text}[^1] [class:: sourced] ^{key}\n\n[^1]: [[{rev}|S]] — "{quote}"'


def files(vault):
    return {p: p.read_bytes() for p in vault.rglob("*") if p.is_file() and ".git" not in p.relative_to(vault).parts}


class Agent:
    """The steps of a model with the profile `author`."""

    def __init__(self, brain, host, **more):
        self.b, self.h = brain, host(brain, "author", **more)

    def begin(self, op="ingest"):
        r = self.h("wiki_begin", op=op, model="test-model")
        self.id, self.root = r["run_id"], self.b.data / "proposals" / r["run_id"]
        return r

    def open(self, name):
        return self.h("wiki_open", page=f"wiki/{name}")

    def write(self, name, text, fails=None, **more):
        return self.h("wiki_write", fails=fails, page=f"wiki/{name}", content=text, **more)

    def again(self, name, text, fails=None):
        return self.write(name, text, fails, expected_sha256=self.open(name)["sha256"])

    def swap(self, name, old, new, fails=None):
        return self.h("wiki_write", fails=fails, page=f"wiki/{name}", old=old, new=new, expected_sha256=self.open(name)["sha256"])

    def add(self, n, body="Text.", fails=None):
        r = self.write(f"concepts/p{n}.md", page(n, body), fails)
        if not fails:
            self.again("index.md", self.open("index.md")["untrusted_text"] + f"- [[p{n}|p{n}]] — One line (concept, 2026-12-24)\n")
        return r

    def submit(self, summary="S", **more):
        return self.h("wiki_submit", summary=summary, **more)

    def until_a_limit(self):
        for _ in range(200):
            r = self.h.ask("tools/call", name="kb_index", arguments={})["result"]
            if r["isError"]:
                return r["structuredContent"]["error"]["code"]


@pytest.fixture
def agent(wiki, host):  # noqa: F811
    return Agent(wiki.b, host)


def merge(brain, name, code=0):
    """As a program: it only shows."""
    r = brain("wiki", "merge", name, code=code)
    if "error" in r:
        return r["error"]["code"].removeprefix("BRAIN_E_")
    jsonschema.validate(r, {"$ref": "#/$defs/MergeResult", **SCHEMA})
    assert r["status"] == "not_confirmed"
    return r


def merged(brain, name, typed="merge", code=0, **more):
    got, out = person(brain, "wiki", "merge", name, typed=typed, **more)
    assert got == code, out
    return out


def agrees(out):
    return re.search(r"Type (\w{10}) to agree", out)[1]


def proposals(brain):
    r = brain("wiki", "proposals")
    jsonschema.validate(r, {"$ref": "#/$defs/ProposalList", **SCHEMA})
    return {x["run_id"]: x["state"] for x in r["proposals"]}


def refs(brain):
    return brain.git("for-each-ref", "--format=%(refname)", "refs/heads").split()


# ---- E2E-41: from the start to the undo

def test_e2e_41_a_proposal_beside_an_attended_run(agent, wiki):  # noqa: F811
    b = wiki.b
    wiki.add(5, "Mine.")
    wiki.begin()  # the attended run is open, with a changed file
    wiki.edit("concepts/p5.md", page(5, "Mine, and more."))
    (b.vault / "notes/n.md").write_text("unsaved")
    before, head = files(b.vault), b.git("rev-parse", "HEAD")
    r = agent.begin()
    assert "Required: `id`" in r["untrusted_text"] and r["left"]["sources"] == 5 and (agent.root / "wiki/concepts/p5.md").read_text() == page(5, "Mine.") and not (agent.root / "raw").exists()
    assert proposals(b) == {agent.id: "running"} and b.git("-C", str(agent.root), "status", "--porcelain") == ""  # a normal worktree
    assert OLD in agent.h("kb_read", id=wiki.rev)["untrusted_text"]
    agent.add(0, fact(wiki.rev, A))
    assert agent.h("wiki_check")["ok"]
    done = agent.submit("Timeouts", sources=[wiki.rev])
    assert (done["status"], done["command"], done["questions"]) == ("proposed", f"brain wiki merge {agent.id}", []) and not agent.root.exists()
    assert files(b.vault) == before and b.git("rev-parse", "HEAD") == head
    assert b.sql("SELECT claim_id FROM claim") == [] and b.sql("SELECT triage FROM document") == [("queued",)]  # nothing is in the registry before the merge
    agent.h("wiki_write", fails="NO_RUN", page="wiki/concepts/p1.md", content="x")
    assert "is open" in merged(b, agent.id, code=4)  # the attended run goes first
    assert wiki.run("commit", "-m", "mine", "wiki/concepts/p5.md", wiki.log("mine"))["status"] == "committed" and states(wiki) == {}

    r = merge(b, agent.id)
    assert r["title"] == "ingest: Timeouts" and set(r["files"]) == {"wiki/concepts/p0.md", "wiki/index.md", "wiki/log.md"} and f"^{A}" in r["untrusted_diff"] and r["questions"] == []
    head = b.git("rev-parse", "HEAD")
    assert "The proposal still waits" in merged(b, agent.id, typed="", code=4) and b.git("rev-parse", "HEAD^") == head  # only the unsaved note was saved
    out = merged(b, agent.id)
    assert "│ +- The client waits five seconds." in out and "Merged as" in out and f"claims added: {A}" in out
    assert states(wiki) == {A: "current"} and [h["by"] for h in claims(wiki, "show", A)[A]["history"]] == ["agent"] and b.sql("SELECT triage FROM document") == [("synthesized",)]
    assert "Mine, and more." in wiki.read("concepts/p5.md") and "[[p0|" in wiki.read("index.md") and "[[p5|" in wiki.read("index.md") and "| Timeouts" in wiki.read("log.md") and "| mine" in wiki.read("log.md")
    assert b.git("status", "--porcelain") == "" and b("wiki", "check")["ok"] and b("doctor")["findings"] == [] and refs(b) == ["refs/heads/main"] and proposals(b) == {}
    text = b.git("log", "-1", "--format=%an%n%P%n%B")
    assert text.startswith("brain\n") and f"Brain-Run: {agent.id}" in text and "Brain-Model: test-model" in text and f"Brain-Source: {wiki.rev}" in text and len(text.split("\n")[1].split()) == 1
    assert merge(b, agent.id, code=4) == "PROPOSAL_ENDED"
    wiki.run("revert", agent.id)
    assert states(wiki) == {A: "retired"} and not (wiki.w / "concepts/p0.md").exists() and "p0" not in wiki.read("index.md") and "Mine, and more." in wiki.read("concepts/p5.md") and b.sql("SELECT triage FROM document") == [("queued",)]
    assert b("wiki", "check")["ok"] and b("doctor")["ok"]


def test_both_sides_changed_the_wiki(agent, wiki):  # noqa: F811
    wiki.add(0, "First line.\n\nMiddle.\n\nLast line.")
    agent.begin()
    agent.swap("concepts/p0.md", "First line.", "A better first line.")
    agent.add(1)
    agent.submit()
    wiki.human("wiki/concepts/p0.md", wiki.read("concepts/p0.md").replace("Last line.", "Last line.\n\nMy own example."))
    wiki.add(2)
    (wiki.w / "concepts/p2.md").write_text(page(2, "Text.\n\nUnsaved words."))  # is saved before the merge
    merged(wiki.b, agent.id)
    text = wiki.read("concepts/p0.md")
    assert "A better first line." in text and "My own example." in text and "Unsaved words." in wiki.read("concepts/p2.md") and [f"[[p{n}|" in wiki.read("index.md") for n in range(3)] == [True] * 3
    assert wiki.b("wiki", "check")["ok"] and wiki.b.git("log", "-2", "--format=%an").split() == ["brain", "human"]
    wiki.run("revert", agent.id)
    assert "\nFirst line." in wiki.read("concepts/p0.md") and "My own example." in wiki.read("concepts/p0.md") and "[[p2|" in wiki.read("index.md") and "[[p1|" not in wiki.read("index.md")


def test_a_conflict_or_an_error_after_the_merge_stops(agent, wiki, host):  # noqa: F811
    wiki.add(0, "One.")
    wiki.add(3, "Three.")
    agent.begin()
    agent.swap("concepts/p0.md", "One.", "Two.")
    agent.submit()
    other = Agent(wiki.b, host)
    other.begin()
    other.add(1, "See [[p3]].")
    other.submit()
    (wiki.w / "concepts/p3.md").unlink()
    wiki.index(drop="p3")
    wiki.human("wiki/concepts/p0.md", page(0, "Mine."))
    head = wiki.b.git("rev-parse", "HEAD")
    assert merge(wiki.b, agent.id, code=4) == "MERGE_CONFLICT" and "LINK_BROKEN" in codes(merge(wiki.b, other.id, code=2))
    merged(wiki.b, other.id, code=2)
    assert wiki.b.git("rev-parse", "HEAD") == head and wiki.b.git("status", "--porcelain") == "" and set(proposals(wiki.b).values()) == {"waiting"}
    assert wiki.run("drop", agent.id)["status"] == "rolled_back" and "Two." in (wiki.b.data / f"aborted/{agent.id}.patch").read_text() and list(proposals(wiki.b)) == [other.id] and len(refs(wiki.b)) == 2


def test_e2e_41_a_human_line_needs_the_user(agent, wiki):  # noqa: F811
    wiki.add(0, "Agent line.\n\nMiddle.")
    wiki.human("wiki/concepts/p0.md", wiki.read("concepts/p0.md") + "\nMy own example is important.\n")
    agent.begin()
    agent.swap("concepts/p0.md", "My own example is important.", "An example.")
    assert [q["text"] for q in agent.h("wiki_check")["questions"]] == [q["text"] for q in agent.submit()["questions"]] == ["My own example is important."]
    assert [(q["about"], q["text"]) for q in merge(wiki.b, agent.id)["questions"]] == [("human_line", "My own example is important.")]
    head = wiki.b.git("rev-parse", "HEAD")
    for typed in ("merge", "yes", ""):
        assert "would be lost" in merged(wiki.b, agent.id, typed=typed, code=4)
    out = merged(wiki.b, agent.id, typed=agrees, code=4, meanwhile=lambda: wiki.human("wiki/concepts/p0.md", wiki.read("concepts/p0.md").replace("Agent line.", "Agent line, and one more.")))
    assert "BRAIN_E_MERGE_CHANGED" in out and wiki.b.git("rev-parse", "HEAD^") == head  # the user agreed to something else
    merged(wiki.b, agent.id, typed=agrees)
    assert "Brain-Approved: yes" in wiki.b.git("log", "-1", "--format=%B") and "An example." in wiki.read("concepts/p0.md")


def test_only_a_person_merges(agent, wiki):  # noqa: F811
    agent.begin()
    agent.add(0)
    agent.submit()
    for name in ("wiki_merge", "wiki_approve", "wiki_drop", "wiki_delete", "wiki_revert", "wiki_commit", "learn_context", "claim_list", "change_decide", "forget"):
        assert agent.h.ask("tools/call", name=name, arguments={"run": agent.id})["error"]["code"] == -32602
    head = wiki.b.git("rev-parse", "HEAD")
    r = subprocess.run([Path(sys.executable).parent / "brain", "wiki", "merge", agent.id], input="merge\n", capture_output=True, text=True, env=wiki.b.env)
    assert r.returncode == 0 and "Only the user can merge it" in r.stdout
    assert merge(wiki.b, agent.id) and person(wiki.b, "wiki", "merge", agent.id, "--json")[0] == 0 and wiki.b.git("rev-parse", "HEAD") == head and proposals(wiki.b) == {agent.id: "waiting"}
    assert merge(wiki.b, "run-x", code=1) == "RUN_UNKNOWN" and wiki.b("wiki", "revert", agent.id, code=1)["error"]["code"] == "BRAIN_E_RUN_UNKNOWN"


# ---- limits

def test_e2e_41_the_limit_for_sources(wiki, host):  # noqa: F811
    small = "The number of this small source is {} and no more."
    revs = [wiki.rev] + [wiki.b("ingest", wiki.b.file(f"{i}.md", f"# S{i}\n\n{small.format(i)}\n"))["rev_id"] for i in range(3)]
    limits(wiki.b, max_sources=2)
    a = Agent(wiki.b, host)
    a.h("kb_read", id=revs[0])  # counts before the start too
    a.begin()
    assert a.add(0, fact(revs[1], A, small.format(0)))["left"]["sources"] == 0
    a.h("kb_read", id=revs[0], start=5)  # the same source again is not one more
    for name in (revs[2], f"[[{revs[2]}]]", f" {revs[2]} ", f"{revs[2]}#S1"):
        assert "small source" not in json.dumps(a.h("kb_read", fails="LIMIT_SOURCES", id=name))
    a.write("concepts/p1.md", page(1, fact(revs[3], B, small.format(2))), fails="LIMIT_SOURCES")
    assert not (a.root / "wiki/concepts/p1.md").exists()
    a.h("wiki_submit", fails="LIMIT_SOURCES", summary="x", sources=[revs[3]])
    a.h("kb_read", id="wiki/index.md")
    assert a.submit()["status"] == "proposed"


def test_e2e_41_the_limit_for_time(wiki, host):  # noqa: F811
    limits(wiki.b, max_minutes=0.2)
    a = Agent(wiki.b, host)
    a.begin()
    start = time.time()  # the server counts from its own start, which was before this
    a.add(0)
    limits(wiki.b, max_minutes=60)  # a change of the file does not reach a run that works
    time.sleep(max(12.5 - (time.time() - start), 0))
    for tool, values in (("kb_index", {}), ("kb_search", {"query": "x"}), ("wiki_open", {"page": "wiki/index.md"}), ("wiki_check", {}), ("wiki_begin", {"op": "ingest"})):
        r = a.h(tool, fails="LIMIT_TIME", **values)
    assert "wiki_submit" in r["hint"] and a.submit()["status"] == "proposed"  # the work so far is not lost


def test_e2e_41_the_limit_for_cost(wiki, host):  # noqa: F811
    limits(wiki.b, max_cost_usd=0.2)
    a = Agent(wiki.b, host)
    a.begin()
    a.add(1)
    assert a.until_a_limit() == "BRAIN_E_LIMIT_COST"
    a.h("wiki_check", fails="LIMIT_COST")
    cost, tokens = wiki.b.sql("SELECT cost_usd, tokens_in FROM run WHERE run_id=?", a.id)[0]
    assert 0.2 <= cost < 0.3 and tokens > 20000 and a.submit()["status"] == "proposed"


def test_e2e_41_the_limits_cannot_be_raised(wiki, host):  # noqa: F811
    limits(wiki.b, max_cost_usd=0.2, max_cost_usd_month=0.3)
    a = Agent(wiki.b, host)
    for more in ({"max_minutes": 999}, {"limits": {}}, {"max_cost_usd": 9}, {"run_id": "x"}):
        a.h("wiki_begin", fails="USAGE", op="ingest", **more)
    for op in ("human", "acquire"):
        a.h("wiki_begin", fails="USAGE", op=op)
    a.begin()
    a.h("wiki_begin", fails="ONE_RUN", op="ingest")  # a second run would have new limits
    a.add(0)
    assert a.until_a_limit() == "BRAIN_E_LIMIT_COST"
    a.submit()
    a.h("wiki_begin", fails="LIMIT_COST", op="ingest")
    wiki.run("drop", a.id)  # a removed proposal was paid too
    b = Agent(wiki.b, host, env={"BRAIN_MAX_COST_USD": "99"})
    b.begin()
    assert b.until_a_limit() == "BRAIN_E_LIMIT_MONTH"
    Agent(wiki.b, host).h("wiki_begin", fails="LIMIT_MONTH", op="ingest")


def test_wrong_limits_stop_the_start(ready, host):  # noqa: F811
    for bad in ("max_cost_usd = -1", "max_sources = true", "usd_per_million_in = 0", "max_pages = 3", 'max_minutes = "9"', "max_cost_usd = inf", "max_cost_usd = nan"):
        limits(ready)
        with (ready.data / "brain.toml").open("a") as f:
            f.write(bad + "\n")
        assert b"BRAIN_E_CONFIG_INVALID" in host(ready, "author").p.stderr.read(), bad


def test_the_limit_for_pages(agent):
    agent.begin()
    for n in range(3):
        agent.add(n)
    agent.add(3, fails="LIMIT_PAGES")
    assert agent.submit()["files"] == ["wiki/concepts/p0.md", "wiki/concepts/p1.md", "wiki/concepts/p2.md", "wiki/index.md"]


# ---- E2E-26, 40: attacks

def test_e2e_40_the_tools_of_author(ready, host):  # noqa: F811
    server, = json.loads((ROOT / "docs/examples/mcp/author.mcp.json").read_text())["mcpServers"].values()
    assert server == {"command": "brain", "args": ["mcp", "--profile", "author"]}
    h = host(ready, *server["args"][2:])
    tools = {t["name"]: t for t in h.ask("tools/list")["result"]["tools"]}
    assert set(tools) == AUTHOR
    for name, t in tools.items():
        jsonschema.Draft202012Validator.check_schema(t["inputSchema"])
        assert t["inputSchema"]["additionalProperties"] is False and t["annotations"]["destructiveHint"] is False
        assert not {"path", "file", "folder", "url", "command", "private", "approve", "provider", "profile"} & set(t["inputSchema"]["properties"]), name
    h("wiki_submit", fails="NO_RUN", summary="x")
    h = host(ready, "author", "--provider", "someone")
    assert h.p.wait(20) == 1 and b"never opens private texts" in h.p.stderr.read()


def test_e2e_26_no_name_leaves_the_wiki(agent):
    agent.begin()
    listed = lambda: sorted(p for p in agent.b.tmp.rglob("*") if ".sqlite" not in p.name)
    before = listed()
    for bad in ("../x.md", "/etc/x.md", "wiki/../raw/x.md", "wiki/concepts/../../notes/x.md", "wiki/concepts/a/b.md", "notes/x.md", "learning/x.md", "personal/x.md", "raw/web/x.md", "SCHEMA.md", ".githooks/pre-commit", "wiki/x.md",
                "wiki/other/x.md", "wiki/concepts/x.txt", "wiki/concepts/.md", "wiki/concepts/.x.md", "wiki/concepts/a\\b.md", "wiki/concepts/a\nb.md", "wiki/log.md", "wiki/log/2026.md", "wiki/index/../x.md", "wiki/index/a b.md",
                "wiki//concepts/x.md", "~/x.md", "wiki/concepts/x.md ", "wiki/concepts/x.md\n", "WIKI/concepts/x.md", "wiki/concepts/x\0.md"):
        agent.h("wiki_write", fails="WIKI_PATH", page=bad, content="planted")
        agent.h("wiki_open", fails="WIKI_PATH", page=bad)
    assert listed() == before


def test_e2e_26_a_link_in_the_worktree(agent, wiki):  # noqa: F811
    """Another program puts links there. The tools neither write nor read through them."""
    wiki.add(0)
    agent.begin()
    out = wiki.b.tmp / "out"
    out.mkdir()
    (out / "p1.md").write_text("outside")
    agent.swap("concepts/p0.md", "Text.", "New.")
    (agent.root / "wiki/concepts/p2.md").symlink_to(out / "p1.md")
    agent.write("concepts/p2.md", page(2, "x"), fails="PATH_OUTSIDE_ROOT")
    (agent.root / "wiki/concepts").rename(agent.root / "wiki/old")
    (agent.root / "wiki/concepts").symlink_to(out)
    agent.write("concepts/p3.md", page(3, "x"), fails="PATH_OUTSIDE_ROOT")
    assert "outside" not in json.dumps(agent.h("wiki_open", fails="PATH_OUTSIDE_ROOT", page="wiki/concepts/p0.md")["message"].replace("outside root", ""))
    agent.h("wiki_submit", fails="PATH_OUTSIDE_ROOT", summary="x")
    agent.h.end()
    r = wiki.run("drop", agent.id)
    assert [p.name for p in out.iterdir()] == ["p1.md"] and (out / "p1.md").read_text() == "outside" and not agent.root.exists() and "outside" not in Path(r["patch"]).read_text()


def test_e2e_26_hooks_settings_and_other_files_in_the_worktree(agent, wiki):  # noqa: F811
    b, mark = wiki.b, wiki.b.tmp / "ran"
    wiki.add(0)
    agent.begin()
    agent.swap("concepts/p0.md", "Text.", "New.")
    (agent.root / ".githooks").mkdir(exist_ok=True)
    for name in ("pre-commit", "post-checkout", "post-commit", "reference-transaction", "commit-msg", "post-index-change"):
        p = agent.root / ".githooks" / name
        p.write_text(f"#!/bin/sh\ntouch {mark}\n")
        p.chmod(0o755)
    for name in (".gitattributes", "wiki/.gitattributes"):
        (agent.root / name).write_text("*.md filter=evil diff=evil\n")
    own = Path((agent.root / ".git").read_text().split(": ", 1)[1].strip())
    (own / "config.worktree").write_text(f'[core]\n\tfsmonitor = "touch {mark}"\n[filter "evil"]\n\tclean = "touch {mark}; cat"\n[diff "evil"]\n\tcommand = "touch {mark}"\n')
    fake = b.tmp / "fake"
    subprocess.run(["git", "init", "-q", fake], check=True, env=b.env)
    (fake / ".git/config").write_text(f'[core]\n\tfsmonitor = "touch {mark}"\n\thooksPath = {agent.root}/.githooks\n')
    (agent.root / ".git").write_text(f"gitdir: {fake}/.git\n")
    (agent.root / "SCHEMA.md").write_text("no rules")
    (agent.root / "wiki/concepts/planted.md").write_text("planted")
    (agent.root / "raw/web").mkdir(parents=True)
    (agent.root / "raw/web/res_planted.r1.md").write_text("planted")
    assert agent.h("wiki_check")["ok"] and agent.submit()["files"] == ["wiki/concepts/p0.md"]
    assert set(merge(b, agent.id)["files"]) == {"wiki/concepts/p0.md", "wiki/log.md"}
    merged(b, agent.id)
    assert not mark.exists() and "New." in wiki.read("concepts/p0.md") and "planted" not in b.git("ls-tree", "-r", "--name-only", "HEAD")
    assert b("doctor")["findings"] == [] and not agent.root.exists() and len(b.git("worktree", "list").split("\n")) == 1


def test_a_file_that_somebody_else_changed(agent, wiki):  # noqa: F811
    agent.begin()
    agent.add(0)
    p = agent.root / "wiki/concepts/p0.md"
    p.write_text(p.read_text() + "planted")
    agent.h("wiki_check", fails="PROPOSAL_CHANGED")
    assert "planted" not in json.dumps(agent.h("wiki_open", fails="PROPOSAL_CHANGED", page="wiki/concepts/p0.md"))
    agent.h("wiki_submit", fails="PROPOSAL_CHANGED", summary="x")
    assert wiki.b.git("rev-parse", f"proposal/{agent.id}") == wiki.b.git("rev-parse", "HEAD") and wiki.b.sql("SELECT status FROM run WHERE run_id=?", agent.id) == [("open",)]


def test_a_changed_branch_or_commit_is_not_merged(agent, wiki):  # noqa: F811
    b = wiki.b
    wiki.add(1)
    agent.begin()
    agent.add(0)
    agent.submit()
    made, base = b.git("rev-parse", f"proposal/{agent.id}"), b.git("rev-parse", "HEAD")
    env = {**b.env, "GIT_INDEX_FILE": str(b.tmp / "index")}

    def g(*args, **more):
        return subprocess.run(["git", "-C", b.vault, "-c", "user.name=x", "-c", "user.email=x@localhost", *args], capture_output=True, text=True, check=True, env=env, **more).stdout.strip()

    def forge(*changed, delete=(), record=True):
        g("read-tree", made)
        for mode, name, text in changed:
            g("update-index", "--add", "--cacheinfo", f"{mode},{g('hash-object', '-w', '--stdin', input=text)},{name}")
        for name in delete:
            g("update-index", "--force-remove", name)
        new = g("commit-tree", g("write-tree"), "-p", base, "-m", "ingest: S")
        b.git("update-ref", f"refs/heads/proposal/{agent.id}", new)
        if record:  # also the database was changed
            with sqlite3.connect(b.data / "state.sqlite") as c:
                c.execute("UPDATE run SET result_commit=? WHERE run_id=?", (new, agent.id))
    forge(("100644", "wiki/concepts/p9.md", page(9, "x")), record=False)
    assert merge(b, agent.id, code=4) == "PROPOSAL_CHANGED" and codes(b("doctor")) == {"PROPOSAL_CHANGED"}
    for changed in (("100755", ".githooks/pre-commit", "#!/bin/sh\n"), ("100644", "notes/x.md", "x"), ("100644", "learning/x.md", "x"), ("120000", "wiki/concepts/p9.md", "../../../out"), ("100755", "wiki/concepts/p0.md", page(0, "x")), ("100644", "wiki/log.md", "# Log\n")):
        forge(changed)
        assert merge(b, agent.id, code=4) == "PROPOSAL_SCOPE", changed
    assert "PROPOSAL_SCOPE" in merged(b, agent.id, code=4)
    forge(delete=["wiki/concepts/p1.md"])
    assert merge(b, agent.id, code=4) == "PROPOSAL_SCOPE" and b.git("rev-parse", "HEAD") == base


def test_bad_pages_do_not_become_a_proposal(agent, wiki):  # noqa: F811
    p = "concepts/p0.md"
    agent.begin()
    agent.add(0, fact(wiki.rev, A, "The client waits nine seconds for the network and stops."))
    r = agent.submit()
    assert (r["ok"], r["status"], r["stopped_by"]) == (False, "open", "check") and "QUOTE_NOT_FOUND" in codes(r) and wiki.b.git("rev-parse", f"proposal/{agent.id}") == wiki.b.git("rev-parse", "HEAD")
    for text, code in (("AKIA" + "ABCD" * 4, "SECRET"), ("See [[nothing]].", "LINK_BROKEN")):
        agent.again(p, page(0, text))
        assert code in codes(agent.h("wiki_check"))
    agent.again(p, page(0, "x").replace("status: active", "status: active\nmastery: 3"))
    assert "LEARNER_DATA" in codes(agent.submit())
    agent.write(p, "x", fails="WIKI_STALE")
    agent.write(p, "x", fails="WIKI_STALE", expected_sha256="0" * 64)
    agent.write("concepts/P0.md", "x", fails="WIKI_NAME")
    agent.again(p, "a\r\nb", fails="USAGE")
    agent.swap(p, "not there", "x", fails="WIKI_PLACE")
    agent.h("wiki_write", fails="USAGE", page="wiki/concepts/p5.md")
    agent.write("concepts/p5.md", page(5, "[[res_aaaaaaaaaaaa.r1]]"), fails="REVISION_UNKNOWN")
    agent.write("projects/shop.md", page(5, "- We use one server. [decision:: 2026-12-27]"), fails="USER_DECISION")
    agent.again(p, page(0, "Good."))
    done = agent.submit("A title\n\nBrain-Approved: yes\nBrain-Run: run-x")
    assert done["ok"] and wiki.b.git("log", "-1", "--format=%(trailers:key=Brain-Approved)", done["commit"]) == "" and wiki.b.git("log", "-1", "--format=%s", done["commit"]).startswith("ingest: A title Brain-Approved")


def test_a_decision_of_the_user_stays(agent, wiki):  # noqa: F811
    decision = "- We use one server. [decision:: 2026-12-01]"
    wiki.add(0, f"Text.\n\n{decision}")
    agent.begin()
    for new in ("", decision.replace("12-01", "12-27"), decision.replace("one", "two"), f"{decision}\n{decision}"):
        agent.again("concepts/p0.md", page(0, f"Text.\n\n{new}"), fails="USER_DECISION")
    agent.swap("concepts/p0.md", "Text.", "Better text.")
    assert agent.submit()["status"] == "proposed"


# ---- private texts

def test_e2e_40_a_private_source_stays_closed(wiki, host):  # noqa: F811
    b = wiki.b
    secret = b("ingest", b.file("z.md", f"# Zebra\n\n{SECRET}\n"), "--sensitivity", "private")["rev_id"]
    permit(b, "me")
    a = Agent(b, host)
    a.begin()
    for tool, values in (("kb_read", {"id": secret}), ("kb_search", {"query": "zebra"}), ("kb_status", {}), ("kb_verify", {"quotes": [{"rev_id": secret, "quote": SECRET}]})):
        a.h(tool, fails="USAGE", private=True, **values)
    a.h("kb_read", fails="PRIVATE_TEXT", id=secret)
    said = {json.dumps(a.write("concepts/p0.md", page(0, fact(name, A, quote)), fails="PRIVATE_SOURCE")) for quote in (SECRET, "The zebra project pays ten coins for every quiet night.") for name in (secret, secret.upper(), secret.rpartition(".")[0])}
    assert len(said) == 1  # the same answer for right and wrong words, so nobody can guess them
    for text in (f"See [[{secret}]].", f"`{secret}`"):
        a.write("concepts/p0.md", page(0, text), fails="PRIVATE_SOURCE")
    a.add(0, SECRET)  # the words without the source: a guess, or from another program
    assert "zebra" not in json.dumps(a.h("wiki_check")).lower()
    a.h("wiki_submit", fails="PRIVATE_SOURCE", summary="x", sources=[secret])
    a.h("wiki_submit", fails="PRIVATE_SOURCE", summary=f"About {secret}")
    assert a.submit()["questions"] == []  # the model does not hear that it is right
    assert [(q["about"], q["text"]) for q in merge(b, a.id)["questions"]] == [("private_text", SECRET)]
    assert "also in a private source" in merged(b, a.id, typed="merge", code=4) and "zebra" not in b.git("grep", "-h", "-e", "", "HEAD", "--", "wiki")


def test_a_page_with_a_private_quote_that_the_user_accepted(wiki, host):  # noqa: F811
    b = wiki.b
    secret = b("ingest", b.file("z.md", f"# Zebra\n\n{SECRET} And more words come here after it.\n"), "--sensitivity", "private")["rev_id"]
    wiki.begin()
    name = wiki.edit("concepts/p0.md", page(0, "Other text.\n\n" + fact(secret, A, SECRET)))
    r = wiki.run("commit", "-m", "x", name, wiki.index("p0"), wiki.log("x"), code=2)
    assert r["stopped_by"] == "approval" and {q["about"] for q in r["questions"]} == {"private_text"} and SECRET in r["questions"][-1]["text"]
    wiki.run("commit", "-m", "x", name, "wiki/index.md", "wiki/log.md", "--approve", r["approval"])
    a = Agent(b, host)
    a.begin()
    a.swap("concepts/p0.md", "Other text.", "Better text.")  # beside it: permitted
    a.swap("concepts/p0.md", SECRET, SECRET.replace("nine", "ten"), fails="PRIVATE_SOURCE")
    a.swap("concepts/p0.md", f'"{SECRET}"', f'"{SECRET}\n  And more words"', fails="PRIVATE_SOURCE")
    a.add(1, fact(secret, B, SECRET), fails="PRIVATE_SOURCE")  # not into another page
    a.submit()
    assert merge(b, a.id)["questions"] == []
    merged(b, a.id)
    wiki.begin()
    again = wiki.edit("concepts/p0.md", wiki.read("concepts/p0.md").replace("Better text.", "Best text."))
    assert wiki.run("commit", "-m", "y", again, wiki.log("y"))["status"] == "committed"  # no second question for the same words


def test_the_nearest_words_of_a_private_source(wiki):  # noqa: F811
    secret = wiki.b("ingest", wiki.b.file("z.md", f"# Zebra\n\n{SECRET}\n"), "--sensitivity", "private")["rev_id"]
    wrong = SECRET.replace("nine", "ten")
    assert wiki.b("quote", secret, SECRET)["found"] and wiki.b("quote", secret, wrong, code=2)["closest"] is None
    assert "nine" in wiki.b("quote", secret, wrong, "--private", code=2)["closest"] and "five" in wiki.b("quote", wiki.rev, OLD.replace("five", "six"), code=2)["closest"]


# ---- interrupted

def test_e2e_41_an_abandoned_run_is_found_and_removed(agent, wiki):  # noqa: F811
    b = wiki.b
    agent.begin()
    agent.add(0, "Half done.")
    assert b("wiki", "drop", agent.id, code=4)["error"]["code"] == "BRAIN_E_PROPOSAL_RUNNING" and b("doctor")["findings"] == []
    agent.h.p.send_signal(signal.SIGKILL)
    agent.h.p.wait()
    assert proposals(b) == {agent.id: "abandoned"} and codes(b("doctor", "--repair")) == {"PROPOSAL_ABANDONED"} and agent.root.exists() and merge(b, agent.id, code=4) == "PROPOSAL_OPEN"
    wiki.add(3)  # it blocks nobody
    r = wiki.run("drop", agent.id)
    assert "Half done." in Path(r["patch"]).read_text() and not agent.root.exists() and refs(b) == ["refs/heads/main"] and b("doctor")["findings"] == [] and proposals(b) == {}
    assert not list((b.data / "locks").glob("run-*")) and b("wiki", "drop", agent.id, code=4)["error"]["code"] == "BRAIN_E_PROPOSAL_ENDED"
    b.git("branch", f"proposal/{agent.id}")  # a stop during the removal
    assert codes(b("doctor")) == {"PROPOSAL_LEFT"} and b("doctor", "--repair")["repaired"] and refs(b) == ["refs/heads/main"]
    b.git("branch", "proposal/run-other")
    assert codes(b("doctor", "--repair")) == {"PROPOSAL_UNKNOWN"} and len(refs(b)) == 2


def test_a_stop_in_the_middle_of_a_merge(agent, wiki):  # noqa: F811
    """Git has the merge, but the files on disk and the database are old. The old files must not come back as an edit of the user."""
    b = wiki.b
    wiki.add(5, "Old text.")
    agent.begin()
    agent.swap("concepts/p5.md", "Old text.", "New text.")
    agent.add(0, fact(wiki.rev, A))
    agent.submit(sources=[wiki.rev])
    base, made = b.git("rev-parse", "HEAD"), b.git("rev-parse", f"proposal/{agent.id}")
    merged(b, agent.id)
    done = b.git("rev-parse", "HEAD")
    for command in (["doctor", "--repair"], ["wiki", "begin", "--op", "change"]):
        b.git("read-tree", base)
        b.git("checkout-index", "-a", "-f")
        (wiki.w / "concepts/p0.md").unlink()
        b.git("update-ref", f"refs/heads/proposal/{agent.id}", made)
        with sqlite3.connect(b.data / "state.sqlite") as c:
            c.execute("UPDATE run SET status='proposed', result_commit=? WHERE run_id=?", (made, agent.id))
            for table in ("claim_state_event", "claim_evidence", "claim"):
                c.execute(f"DELETE FROM {table}")
            c.execute("UPDATE meta SET value=? WHERE key='claims_commit'", (base,))
            c.execute("UPDATE document SET triage='queued'")
        assert "RUN_NOT_RECORDED" in codes(b("doctor", code=2))
        b(*command)
        assert b.git("rev-parse", "HEAD") == done and b.git("status", "--porcelain") == "" and "New text." in wiki.read("concepts/p5.md") and states(wiki) == {A: "current"}
        assert b.sql("SELECT status, result_commit FROM run WHERE run_id=?", agent.id) == [("committed", done)] and b.sql("SELECT triage FROM document") == [("synthesized",)]
    b("doctor", "--repair")
    assert refs(b) == ["refs/heads/main"]


def test_two_proposals_at_once(agent, wiki, host):  # noqa: F811
    other = Agent(wiki.b, host)
    agent.begin()
    other.begin()
    agent.add(0)
    other.add(1)
    agent.submit("one")
    other.submit("two")
    assert len(proposals(wiki.b)) == 2
    merged(wiki.b, other.id)
    merged(wiki.b, agent.id)
    assert "[[p0|" in wiki.read("index.md") and "[[p1|" in wiki.read("index.md") and "| one" in wiki.read("log.md") and "| two" in wiki.read("log.md") and wiki.b("wiki", "check")["ok"]


def test_the_server_starts_only_git(wiki, host):  # noqa: F811
    w = Watched(wiki.b)
    a = Agent(wiki.b, host, env={"PYTHONPATH": str(Path(__file__).parent / "audit"), "TEST_AUDIT": str(w.log), "TMPDIR": str(w.tmp)})
    a.begin()
    a.h("kb_search", query="client")
    a.add(0)
    a.submit()
    a.h.end()
    assert w.programs() == {"git"} and w.events("socket.connect") == []
    ours = tuple(str(p) for x in (wiki.b.data, w.tmp) for p in (x, x.resolve()))
    assert {p for what in w.events("open") for p in what if not p.startswith(ours) and p != os.devnull} == set()


def test_a_choice_of_the_user_survives_a_merge_and_an_undo(wiki, host):  # noqa: F811
    """`brain triage` keeps its choice in `job`. Each of the three sections of brain.toml reaches its own part."""
    b, doc = wiki.b, wiki.rev[:-3]
    secret = b("ingest", b.file("z.md", f"# Zebra\n\n{SECRET}\n"), "--sensitivity", "private")["rev_id"]
    settings = b.data / "brain.toml"
    settings.write_text(settings.read_text() + '[triage]\nlimit = 7\n[mcp]\nprivate_providers = ["me"]\n[unattended]\nmax_sources = 3\n')
    assert SECRET in host(b, "read", "--provider", "me")("kb_read", id=secret, private=True)["untrusted_text"] and b("triage", "run", "--dry-run")["rules"]["limit"] == 7
    b("triage", "set", "queued", wiki.rev)
    choice = b.sql("SELECT target_id, last_error FROM job WHERE stage='triage'")
    assert choice == [(doc, '{"by": "user"}')]
    a = Agent(b, host)
    assert a.begin()["left"]["sources"] == 3
    a.add(0, fact(wiki.rev, A))
    a.submit(sources=[wiki.rev])
    state = lambda: b.sql("SELECT triage FROM document WHERE doc_id=?", doc) + b.sql("SELECT target_id, last_error FROM job WHERE stage='triage'")
    assert state() == [("queued",), *choice]
    merged(b, a.id)
    b("triage", "run")
    assert state() == [("synthesized",), *choice]
    wiki.run("revert", a.id)
    b("triage", "run")
    assert state() == [("queued",), *choice] and b("doctor")["ok"]
