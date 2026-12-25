import hashlib
import json
import re
import shutil
import subprocess
import time

import jsonschema
import pytest
from conftest import ROOT, codes
from pdf_fixture import PAPER, pdf

SCHEMA = json.loads((ROOT / "docs/schemas/contracts.schema.json").read_text())
TEXT = """# Timeouts

The client **waits five seconds** for [network activity](https://e.org/a) and then stops.

## Pools

A pool timeout means that your own process has no free connection.

> A reader wrote that
> long waits are normal here.

```
# not a heading
limit = 5
```
"""


def page(rev, *, id="pg-aaaaaaaa", type="concept", title="Timeouts", extra="", body=None):
    body = body or f"""A wait ends after five seconds.[^1]

- The limit is five seconds. [class:: sourced] [^1] ^clm-aaaaaaaa

```
[[not a link]] [^9]
```

[^1]: [[{rev}|Docs]] — "waits five seconds for network activity and then stops."
"""
    return f"---\nid: {id}\ntype: {type}\ntitle: {title}\nsummary: \"One line\"\ndomain: net\nstatus: active\nupdated: 2026-12-24\n{extra}---\n# {title}\n\n{body}"


@pytest.fixture
def wiki(ready):
    """A vault with one source and one correct page, already committed."""
    ready.rev = ready("ingest", ready.file("t.md", TEXT), "--url", "https://e.org/t")["rev_id"]
    ready.page = ready.vault / "wiki/concepts/timeouts.md"
    ready.page.write_text(page(ready.rev))
    (ready.vault / "wiki/index.md").write_text("# Index\n\n- [[timeouts|Timeouts]] — One line (concept, 2026-12-24)\n")
    log(ready, "ingest | Timeouts")
    ready.git("add", "-A")
    ready.git("commit", "-qm", "ingest: timeouts")
    return ready


def log(brain, entry):
    with (brain.vault / "wiki/log.md").open("a") as f:
        f.write(f"\n## [2026-12-24] {entry}\nText.\n")


def errors(report):
    return {f["code"] for f in report["findings"] if f["severity"] == "error"}


def commit(brain, *args):
    return subprocess.run(["git", "-C", brain.vault, "-c", "user.name=u", "-c", "user.email=u@localhost", "commit", "-m", "x", *args], capture_output=True, text=True, env=brain.env)


def test_e2e_33_correct_page_passes(wiki):
    r = wiki("wiki", "check")
    jsonschema.validate(r, {"$ref": "#/$defs/CheckResult", **SCHEMA})
    assert (r["ok"], r["pages"], r["quotes_verified"], codes(r)) == (True, 1, 1, {"PAGE_ORPHAN"})


def test_e2e_33_each_broken_rule_has_its_own_code(wiki):
    rev, good = wiki.rev, page(wiki.rev)
    cite = f"[[{rev}|Docs]] — "
    (wiki.vault / "personal/me.md").write_text("private goals")
    cases = {
        "QUOTE_NOT_FOUND": good.replace('"waits five', '"waits nine'), "QUOTE_SHORT": good.replace("waits five seconds for network activity and then stops.", "five seconds"),
        "CITATION_FORM": good.replace(cite, "See the docs: "), "REVISION_UNKNOWN": good.replace(rev, "res_000000000000.r1"), "NOT_EVIDENCE": good.replace(rev, "index"),
        "FOOTNOTE_MISSING": good.replace("seconds.[^1]", "seconds.[^2]"), "LINK_BROKEN": good.replace("A wait", "A [[missing page]] wait"), "LINK_PERSONAL": good.replace("A wait", "A [[me]] wait"),
        "FRONTMATTER_MISSING": good.replace("domain: net\n", ""), "FRONTMATTER_VALUE": good.replace("status: active", "status: done"), "LEARNER_DATA": good.replace("domain:", "mastery_level: 4\ndomain:"),
        "WRONG_FOLDER": good.replace("type: concept", "type: topic"), "ID_INVALID": good.replace("pg-aaaaaaaa", "pg-1"), "ID_DUPLICATE": good.replace("^clm-aaaaaaaa", "^clm-aaaaaaaa\n- Again. [class:: judgment] ^clm-aaaaaaaa"),
        "CLAIM_NO_EVIDENCE": good.replace("[class:: sourced] [^1]", "[class:: sourced]"), "CLAIM_CLASS": good.replace("sourced", "true"), "CLAIM_NO_ID": good.replace(" ^clm-aaaaaaaa", ""),
        "CLAIM_UNKNOWN": good.replace("sourced]", "sourced] [supersedes:: clm-bbbbbbbb]"), "SECRET": good.replace("A wait", "ghp_" + "a1B2" * 9 + " wait")}
    for code, text in cases.items():
        assert text != good, code
        wiki.page.write_text(text)
        r = wiki("wiki", "check", code=2)
        assert code in errors(r) and errors(r) <= {code, "CLAIM_NO_EVIDENCE"}, (code, r["findings"])
        assert "a1B2a1B2" not in json.dumps(r)
    wiki.page.write_text(good.replace("sourced", "synthesis"))  # one source is not a synthesis
    assert errors(wiki("wiki", "check", code=2)) == {"CLAIM_NO_EVIDENCE"}
    wiki.page.write_text(good)
    index = wiki.vault / "wiki/index.md"
    entry = index.read_text()
    for text in ("# Index\n", entry + entry):
        index.write_text(text)
        assert errors(wiki("wiki", "check", code=2)) == {"INDEX_ENTRY"}
    index.write_text(entry)
    source = next(wiki.vault.glob("raw/*/*.md"))
    source.write_text(source.read_text().replace("five", "nine"))
    assert "RAW_CHANGED" in errors(wiki("wiki", "check", code=2)) and "QUOTE_NOT_FOUND" not in errors(wiki("wiki", "check", code=2))


def test_qry_04_quote_and_locator(wiki):
    def find(text, code=0, rev=None):
        r = wiki("quote", rev or wiki.rev, text, code=code)
        jsonschema.validate(r, {"$ref": "#/$defs/EvidenceRef", **SCHEMA})
        return r
    assert find("waits five seconds")["locator"] == "Timeouts"
    assert find("**waits five seconds** for [network activity](https://e.org/a)")["locator"] == "Timeouts"
    assert find("your own  process\nhas no free")["locator"] == "Pools" and find("limit = 5")["locator"] == "Pools"
    assert find("A reader wrote that long waits are normal")["locator"] == "Pools"
    assert find("a pool timeout", code=2)["found"] is False  # letters are exact
    assert find("A pool timeout means that your process has no free connection", code=2)["closest"].startswith("A pool timeout means that your own process")
    assert find("Bananas grow in warm countries only", code=2)["closest"] is None
    r = wiki("ingest", wiki.file("p.pdf", pdf(PAPER)))
    assert find("We found that 41% of clients never stop.", rev=r["rev_id"])["locator"] == "page=2"
    assert wiki("quote", "../../x", "a", code=1)["error"]["code"] == "BRAIN_E_REVISION_UNKNOWN"


def test_e2e_33_git_commit_is_stopped(wiki):
    head = wiki.git("rev-parse", "HEAD")
    good = page(wiki.rev)
    wiki.page.write_text(good.replace('"waits five', '"waits nine'))
    r = commit(wiki, "-a")
    assert r.returncode and "QUOTE_NOT_FOUND" in r.stderr and "--no-verify" in r.stderr and "wiki/concepts/timeouts.md:" in r.stderr
    assert commit(wiki, "wiki/concepts/timeouts.md").returncode and wiki.git("rev-parse", "HEAD") == head  # Git uses another index for this form
    wiki.git("add", "-A")
    wiki.page.write_text(good)  # the file on disk is correct, but the staged one is not
    assert wiki("wiki", "check")["ok"] and commit(wiki).returncode
    wiki.git("add", "-A")
    wiki.page.write_text(good.replace('"waits five', '"waits nine'))  # and the other way
    wiki.git("commit", "-q", "--allow-empty", "-m", "ok")
    assert commit(wiki, "-a", "--no-verify").returncode == 0
    (wiki.vault / "notes/idea.md").write_text("My own [[loose]] note")
    wiki.git("add", "notes")
    assert commit(wiki).returncode == 0  # an old error in another page does not stop this commit


def test_e2e_33_staged_rules(wiki):
    def stopped(code):
        wiki.git("add", "-A")
        r = wiki("wiki", "check", "--staged", code=2)
        assert errors(r) == {code}, r["findings"]
        wiki.git("reset", "-q", "--hard")
        wiki.git("clean", "-qfd", "wiki", "raw", "notes")
    (wiki.vault / "wiki/log.md").write_text("# Log\n")
    stopped("LOG_CHANGED")
    source = next(wiki.vault.glob("raw/*/*.md"))
    source.write_text(source.read_text().replace("five", "nine"))
    stopped("RAW_CHANGED")
    head, body = source.read_text().split("\n---\n", 1)  # an edit that also corrects the recorded hash
    changed = body.replace("five", "nine")
    source.write_text(head.replace(hashlib.sha256(body.encode()).hexdigest(), hashlib.sha256(changed.encode()).hexdigest()) + "\n---\n" + changed)
    stopped("RAW_CHANGED")
    source.unlink()
    stopped("RAW_CHANGED")
    (wiki.vault / "notes/key.md").write_text("AKIA" + "ABCD" * 4)
    stopped("SECRET")
    (wiki.vault / "notes/out.md").symlink_to("/etc/hosts")
    stopped("SYMBOLIC_LINK")
    other = wiki.vault / "wiki/concepts/other.md"
    other.write_text(page(wiki.rev, id="pg-bbbbbbbb", title="Other", body="See [[timeouts]].\n"))
    index = wiki.vault / "wiki/index.md"
    index.write_text(index.read_text() + "- [[other|Other]] — x\n")
    wiki.git("add", "-A")
    assert codes(wiki("wiki", "check", "--staged")) == {"LOG_ENTRY"}
    log(wiki, "change | Other")
    wiki.git("add", "-A")
    assert wiki("wiki", "check", "--staged")["findings"] == [] and commit(wiki).returncode == 0
    wiki.page.unlink()
    index.write_text("# Index\n\n- [[other|Other]] — x\n")
    wiki.git("add", "-A")
    r = wiki("wiki", "check", "--staged", code=2)  # the page that still links here did not change, but this commit breaks it
    assert [(f["code"], f["target"].split(":")[0]) for f in r["findings"] if f["severity"] == "error"] == [("LINK_BROKEN", "wiki/concepts/other.md")]


def test_private_sources(wiki):
    r = wiki("ingest", wiki.file("s.md", "# Plan\n\nThe secret plan is to wait for nine whole days.\n"), "--sensitivity", "private")
    good = page(wiki.rev).replace("[^1]: ", f'[^2]: [[{r["rev_id"]}|Plan]] — "The secret plan is to wait for nine whole days."\n[^1]: ').replace("seconds.[^1]", "seconds.[^1][^2]")
    wiki.page.write_text(good)
    assert "QUOTE_PRIVATE" in codes(wiki("wiki", "check"))
    wiki.page.write_text(good.replace("nine whole days", "ten whole days"))
    r = wiki("wiki", "check", code=2)
    assert "QUOTE_NOT_FOUND" in errors(r) and "nine whole" not in json.dumps(r)  # the hint must not show private text
    shutil.rmtree(wiki.data / "restricted")
    assert {"QUOTE_NOT_CHECKED", "TEXT_NOT_HERE"} <= codes(wiki("wiki", "check"))


def test_newer_revision_is_reported(wiki):
    wiki("ingest", wiki.file("t.md", TEXT + "\nMore.\n"), "--url", "https://e.org/t")
    assert "CITES_OLD_REVISION" in codes(wiki("wiki", "check"))


def test_example_vault_has_no_errors(ready):
    shutil.copytree(ROOT / "docs/examples/vault", ready.vault, dirs_exist_ok=True)
    r = ready("wiki", "check")
    assert r["ok"] and r["quotes_verified"] > 5, r["findings"]


def test_nfr_03_fifteen_pages_in_a_large_vault(wiki):
    lines = [json.dumps({"contract": "SourceItem/1", "origin": "demo", "platform_id": str(i), "captured_at": "2026-12-20T00:00:00Z", "text": f"Post {i}"}) for i in range(1500)]
    wiki("import", wiki.file("i.jsonl", "\n".join(lines)))
    index = "# Index\n\n- [[timeouts|T]] — x\n"
    for i in range(15):
        text = page(wiki.rev, id=f"pg-bbbbbbb{'abcdefghijklmno'[i]}", title=f"P{i}").replace("clm-aaaaaaaa", f"clm-bbbbbbb{'abcdefghijklmno'[i]}")
        (wiki.vault / f"wiki/concepts/p{i}.md").write_text(text)
        index += f"- [[p{i}|P{i}]] — x\n"
    (wiki.vault / "wiki/index.md").write_text(index)
    log(wiki, "ingest | many")
    wiki.git("add", "-A")
    start = time.time()
    r = wiki("wiki", "check", "--staged")
    assert r["findings"] == [] and r["quotes_verified"] == 16 and time.time() - start < 2


def test_e2e_33_init_connects_an_older_vault(wiki):
    assert re.search(r"brain$", wiki.git("config", "brain.program")) and wiki.git("config", "brain.data") == str(wiki.data)


def test_a_new_statement_without_a_source_gives_a_warning(wiki):
    """One warning for each page with the lines, before and after `git add`. It never stops a commit, and old statements are only information."""
    def found(*args, severity="warn"):
        return [f for f in wiki("wiki", "check", *args)["findings"] if f["code"] == "NO_SOURCE" and f["severity"] == severity]

    def lines(f):
        return [int(n) for n in re.findall(r"\d+", f["detail"].split("at line")[1].split(". ")[0])]

    good, note = page(wiki.rev), f'[^1]: [[{wiki.rev}|Docs]] — "waits five seconds for network activity and then stops."\n'
    assert not found() and not found(severity="info")
    body = """A wait ends after five seconds.[^1]

The pool has at most ten connections.

These limits come from the page:[^1]

- the first limit is five seconds
  - and this is its smaller part, also covered
- the second limit is five seconds as well

Another list:

- A list item that nobody can prove
- An item with a source of its own.[^1]
  - its child explains the item above in more words

  A second paragraph of the same item, also covered.

There are three kinds of waiting that you can see:

What happens if the network is slow for an hour?

See also [[index]].

Short text.

| Kind | Time |
|---|---|
| connect | five whole seconds |

A paragraph on two lines that starts without a source
and has its source at the end.[^1]

```
This is code and not a statement of the page.
```

## A heading that is long enough to be a sentence

- My own opinion is that five seconds are enough. [class:: judgment] ^clm-aaaaaaab

""" + note
    wiki.page.write_text(page(wiki.rev, body=body))
    text = wiki.page.read_text().split("\n")
    wanted = [n for n, line in enumerate(text, 1) if line.startswith(("The pool has", "- A list item that", "| Kind"))]
    (one,) = found()
    assert lines(one) == wanted and one["target"] == f"wiki/concepts/timeouts.md:{wanted[0]}" and "3 new or changed statements" in one["detail"]
    log(wiki, "change | Timeouts")
    wiki.git("add", "-A")
    assert [lines(f) for f in found("--staged")] == [wanted]
    assert commit(wiki).returncode == 0  # the hook lets it pass
    # Now they are old: information only. A moved line stays old, a changed line is new, and so is a line that lost its footnote.
    assert not found() and [lines(f) for f in found(severity="info")] == [wanted]
    moved = body.replace("The pool has at most ten connections.\n\n", "").replace("\n[^1]: ", "\nThe pool has at most ten connections.\n\n[^1]: ")
    wiki.page.write_text(page(wiki.rev, body=moved))
    assert not found() and len(lines(found(severity="info")[0])) == 3
    wiki.page.write_text(page(wiki.rev, body=moved.replace("most ten connections", "most nine connections").replace("- An item with a source of its own.[^1]", "- An item with a source of its own.")))
    assert "4 new or changed statements" in found()[0]["detail"]  # the changed one, the item, and its two parts, which had the source of the item


def test_many_statements_without_a_source_stay_one_warning(wiki):
    many = "".join(f"\nStatement number {n} has no source at all.\n" for n in range(30))
    wiki.page.write_text(page(wiki.rev).replace("\n[^1]: ", many + "\n[^1]: "))
    (one,) = [f for f in wiki("wiki", "check")["findings"] if f["code"] == "NO_SOURCE"]
    assert one["detail"].startswith("30 new or changed statements") and "and 18 more" in one["detail"] and len(one["detail"]) < 300
