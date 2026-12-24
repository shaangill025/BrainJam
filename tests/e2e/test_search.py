import json
import shutil
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import jsonschema
import pytest
from conftest import ROOT, codes
from pdf_fixture import PAPER, pdf

SCHEMA = json.loads((ROOT / "docs/schemas/contracts.schema.json").read_text())
PAGE = '---\nid: pg-aaaaaaaa\ntype: concept\ntitle: Client timeouts\nsummary: "When a slow server is given up"\ndomain: net\nstatus: active\nupdated: 2026-12-24\naliases: [deadline]\n---\n# Client timeouts\n\nA request ends after five seconds.\n\n## Pools\n\nA pool can be exhausted.\n\n### Limits\n\nTen connections.\n\n## Retries\n\nNo retry by default.\n'


@pytest.fixture
def kb(ready):
    ready.page = ready.vault / "wiki/concepts/timeouts.md"
    ready.page.write_text(PAGE)
    ready.http = ready("ingest", ready.file("a.md", "# HTTP guide\n\nSet a timeout for each request.\n\n## Proxy_url\n\nThe option max_idle_conns limits the pool.\n\n```\n# not a heading\nretry = 3\n```\n"), "--url", "https://e.org/http", "--subject", "pkg:pypi/httpx")["rev_id"]
    ready.food = ready("ingest", ready.file("b.md", "# Baking\n\nBread needs an oven at 230 degrees and a request for patience.\n"))["rev_id"]
    ready.secret = ready("ingest", ready.file("s.md", "# Salary\n\nThe zebra project pays for timeouts.\n"), "--sensitivity", "private")["rev_id"]
    return ready


def find(brain, *args):
    r = brain("search", *args)
    jsonschema.validate(r, {"$ref": "#/$defs/SearchResult", **SCHEMA})
    return r


def ids(hits):
    return [h["owner_id"] for h in hits]


def test_e2e_22_two_lists_with_locators(kb):
    r = find(kb, "timeouts")
    assert ids(r["wiki"])[0] == "wiki/concepts/timeouts.md" and ids(r["evidence"]) == [kb.http]  # `timeouts` also finds `timeout`
    hit = find(kb, "max_idle_conns")["evidence"][0]
    assert (hit["locator"], hit["mode"], hit["subject"], hit["url"]) == ("Proxy_url", "lexical", "pkg:pypi/httpx", "https://e.org/http")
    line = hit["untrusted_text"].split("\n")[2]
    assert kb("quote", hit["owner_id"], line)["locator"] == hit["locator"]  # a passage can be quoted as it is
    assert ids(find(kb, "deadline")["wiki"]) == ids(find(kb, "give up a slow server")["wiki"])[:1] == ["wiki/concepts/timeouts.md"]  # alias and summary
    r = find(kb, "timeout", "--layer", "wiki")
    assert "evidence" not in r and r["wiki"]


def test_filters(kb):
    assert ids(find(kb, "request")["evidence"]) and set(ids(find(kb, "request")["evidence"])) == {kb.http, kb.food}
    assert ids(find(kb, "request", "--subject", "pkg:pypi/httpx")["evidence"]) == [kb.http]
    assert ids(find(kb, "request", "--rev", kb.food)["evidence"]) == [kb.food] and find(kb, "request", "--rev", kb.food)["wiki"] == []
    assert find(kb, "request", "--kind", "concept")["evidence"] == [] and find(kb, "request", "--kind", "concept")["wiki"]
    assert ids(find(kb, "request -oven")["evidence"]) == [kb.http]
    assert ids(find(kb, '"request for patience"')["evidence"]) == [kb.food] and find(kb, '"patience for request"')["evidence"] == []


def test_e2e_22_new_changed_and_deleted_texts(kb):
    find(kb, "timeout")
    kb.page.write_text(PAGE.replace("Ten connections", "Twelve walrus connections"))
    assert find(kb, "walrus")["wiki"][0]["locator"] == "Limits"
    kb.page.write_text(PAGE)
    assert find(kb, "walrus")["wiki"] == []
    kb.page.rename(kb.vault / "wiki/concepts/waiting.md")
    assert set(ids(find(kb, "pool")["wiki"])) == {"wiki/concepts/waiting.md"}
    new = kb("ingest", kb.file("a.md", "# HTTP guide\n\nThe limit is now a giraffe.\n"), "--url", "https://e.org/http")["rev_id"]
    assert ids(find(kb, "giraffe")["evidence"]) == [new]
    assert find(kb, "max_idle_conns")["evidence"] == []
    old = find(kb, "max_idle_conns", "--all-revisions")["evidence"][0]
    assert (old["owner_id"], old["is_latest"]) == (kb.http, False) and ids(find(kb, "max_idle_conns", "--rev", kb.http)["evidence"]) == [kb.http]


def test_e2e_22_rebuild_gives_equal_results(kb):
    queries = ["timeout request", "pool", '"five seconds"', "bread or pools"]
    before = [find(kb, q) for q in queries]
    state, status, index = kb.sql("SELECT * FROM document ORDER BY doc_id"), kb.git("status", "--porcelain"), kb.data / "index.sqlite"
    assert index.stat().st_mode & 0o777 == 0o600  # it contains private text
    jsonschema.validate(kb("rebuild"), {"$ref": "#/$defs/RebuildResult", **SCHEMA})
    assert [find(kb, q) for q in queries] == before
    index.unlink()
    assert [find(kb, q) for q in queries] == before
    for damage in (b"", b"not a database" * 500, index.read_bytes()[:9000] + b"\x55" * 30000):
        index.write_bytes(damage)
        assert [find(kb, q) for q in queries] == before
    c = sqlite3.connect(index)
    c.execute("UPDATE index_meta SET value='0'")  # made by another version
    c.execute("DELETE FROM chunk")
    c.commit()
    c.close()
    assert [find(kb, q) for q in queries] == before
    assert (kb.sql("SELECT * FROM document ORDER BY doc_id"), kb.git("status", "--porcelain")) == (state, status) and not list(kb.data.glob(".index-*"))


def test_private_text_is_hidden_by_default(kb):
    r = find(kb, "zebra")
    assert r["evidence"] == [] and r["private_hidden"] == 1 and r["words_not_found"] == ["zebra"] and "salary" not in json.dumps(r).lower()
    r = find(kb, "zebra", "--private")
    assert ids(r["evidence"]) == [kb.secret] and r["evidence"][0]["sensitivity"] == "private" and r["private_hidden"] == 0
    e = kb("read", kb.secret, code=4)["error"]
    assert e["code"] == "BRAIN_E_PRIVATE_TEXT" and "zebra" not in json.dumps(e)
    assert "zebra" in kb("read", kb.secret, "--private")["untrusted_text"]
    (kb.vault / "personal/goals.md").write_text("quokka")
    (kb.vault / "notes/idea.md").write_text("quokka")
    assert find(kb, "quokka", "--private")["words_not_found"] == ["quokka"]


def test_wiki_is_not_hidden_and_one_document_cannot_fill_the_list(kb):
    long = "# Book\n\n" + "\n\n".join(f"## Part {i}\n\nTimeout timeout timeout request number {i}." for i in range(80))
    book = kb("ingest", kb.file("book.md", long))["rev_id"]
    r = find(kb, "timeout request", "--limit", "10")
    assert r["wiki"] and ids(r["evidence"]).count(book) == 2 and kb.http in ids(r["evidence"])
    assert len(find(kb, "timeout", "--rev", book, "--limit", "10")["evidence"]) == 10
    text = " ".join(f"word{i} filler text goes here." for i in range(3000))
    wide = kb("ingest", kb.file("wide.md", f"# Wide\n\n{text}\n"))["rev_id"]
    c = sqlite3.connect(kb.data / "index.sqlite")
    find(kb, "word0")
    ranges = c.execute("SELECT start_char, end_char FROM chunk WHERE owner_id=? ORDER BY seq", (wide,)).fetchall()
    c.close()
    assert len(ranges) > 20 and all(b[0] <= a[1] and a[1] < b[1] for a, b in zip(ranges, ranges[1:]))  # no text is lost between passages
    for word in ("word0", "word1499", "word2999"):
        hit = find(kb, word)["evidence"][0]
        assert hit["owner_id"] == wide and len(hit["untrusted_text"]) <= 1400 and hit["untrusted_text"] in (kb.vault / hit["path"]).read_text()


def test_any_query_is_text_and_never_syntax(kb):
    for q in ('timeout"', "timeout*", "timeout AND", "(timeout", "timeout ^ {", "timeout; DROP TABLE chunk", "tïmeout", "-- timeout", "time\0out timeout", "x " * 500 + "timeout"):
        q = q.replace("\0", " ")
        assert kb.http in ids(find(kb, "--", q)["evidence"]), q
    assert find(kb, "title:timeout")["evidence"] == []  # the words must stand together, as they are written
    assert find(kb, "what is the")["query"]  # only common words
    for q in ("", "?!", '""', "-timeout"):
        assert kb("search", "--", q, code=1)["error"]["code"] == "BRAIN_E_QUERY_EMPTY", q
    assert find(kb, "timeout blockchain")["words_not_found"] == ["blockchain"]
    assert kb("search", "x", "--limit", "0", code=1)["error"]["code"] == "BRAIN_E_USAGE"


def test_read(kb):
    def read(*args, code=0):
        r = kb("read", *args, code=code)
        if not code:
            jsonschema.validate(r, {"$ref": "#/$defs/ReadResult", **SCHEMA})
        return r
    whole = read("timeouts")
    assert whole["untrusted_text"].startswith("# Client timeouts") and whole["status"] == "active" and whole["sections"] == ["Client timeouts", "Pools", "Limits", "Retries"]
    for name in ("wiki/concepts/timeouts.md", "pg-aaaaaaaa", "[[timeouts]]", "Timeouts"):
        assert read(name) == whole
    part = read("timeouts#pools")["untrusted_text"]
    assert "Ten connections" in part and "No retry" not in part and "five seconds" not in part
    assert "retry = 3" in read(f"{kb.http}#Proxy_url")["untrusted_text"]
    e = read("timeouts#Colour", code=1)["error"]
    assert e["code"] == "BRAIN_E_SECTION_NOT_FOUND" and "Pools" in e["hint"]
    first = read("timeouts", "--max-chars", "30")
    assert first["next"] == 30 and first["untrusted_text"] + read("timeouts", "--from", "30")["untrusted_text"] == whole["untrusted_text"]
    paper = kb("ingest", kb.file("p.pdf", pdf(PAPER)))["rev_id"]
    assert "41%" in read(f"{paper}#page=2")["untrusted_text"] and read(f"{paper}#Page 2")["untrusted_text"] == read(f"{paper}#page=2")["untrusted_text"]
    assert find(kb, "clients never stop", "--rev", paper)["evidence"][0]["locator"] == "page=2"
    for name in ("nothing", "../../data/brain", "personal/x", "", "notes/idea", "res_000000000000.r9"):
        assert read(name, code=1)["error"]["code"] in ("BRAIN_E_PAGE_NOT_FOUND", "BRAIN_E_REVISION_UNKNOWN"), name


def test_changed_evidence_is_not_searched(kb):
    find(kb, "oven")
    source = kb.vault / "raw/note" / f"{kb.food}.md"
    source = source if source.exists() else next(kb.vault.glob(f"raw/*/{kb.food}.md"))
    source.write_text(source.read_text().replace("oven", "volcano"))
    kb("rebuild")
    r = find(kb, "volcano")
    assert r["evidence"] == [] and [(f["code"], f["target"]) for f in r["findings"]] == [("NOT_SEARCHABLE", kb.food)]
    kb.git("checkout", "--", "raw")
    r = find(kb, "oven")
    assert ids(r["evidence"]) == [kb.food] and r["findings"] == []


def test_searches_at_the_same_time(kb):
    (kb.data / "index.sqlite").unlink(missing_ok=True)
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda _: find(kb, "timeout request"), range(6)))
    assert all(r == results[0] for r in results) and results[0]["wiki"]


def test_text_for_a_person(kb):
    r = subprocess.run([Path(sys.executable).parent / "brain", "search", "zebra", "pool"], capture_output=True, text=True, env=kb.env)
    assert "WIKI PAGES" in r.stdout and "timeouts.md#Pools" in r.stdout and "1 private sources also match" in r.stdout and "zebra project" not in r.stdout


def test_e2e_22_schema_and_backup(kb):
    assert (ROOT / "docs/schemas/index.sql").read_text() == (ROOT / "src/brain/retrieve/index.sql").read_text()
    find(kb, "timeout")
    copy = kb.tmp / "copy"
    kb("backup", copy)
    shutil.rmtree(kb.data)
    shutil.rmtree(kb.vault)
    kb("restore", copy)
    assert codes(kb("doctor")) == set() and find(kb, "timeout")["wiki"]
