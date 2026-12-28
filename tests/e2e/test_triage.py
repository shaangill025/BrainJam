"""`brain triage`: which stored sources wait for the wiki (E2E-01), and the page dashboards/coverage.md."""
import json
import re

import jsonschema
import pytest
from site_fixture import ARTICLE
from test_claims import sourced
from test_dashboards import EVIL, dump, files, set_
from test_forget import gone
from test_import import SCHEMA, export, item, link, post
from test_run import Wiki

LONG = "word " * 45


def rules(brain, text):
    p = brain.data / "brain.toml"
    p.write_text(p.read_text().split("[triage]")[0] + "[triage]\n" + text)


def triage(brain, *args, code=0):
    r = brain("triage", *args, code=code)
    if "error" not in r:
        jsonschema.validate(r, {"$ref": f"#/$defs/{r['contract'].removesuffix('/1')}", **SCHEMA})
    return r


def picked(r):
    return {x["doc_id"]: x["why"] for x in r["selected"]}


def queue(brain):
    return {k for k, in brain.sql("SELECT doc_id FROM document WHERE triage='queued'")}


def load(brain, *items, name="i.jsonl", **more):
    return brain("import", brain.file(name, "\n".join(map(json.dumps, items))), *(x for k, v in more.items() for x in (f"--{k}", v)))


def doc(brain, url):
    return brain.sql("SELECT doc_id FROM document WHERE canonical_url=?", url)[0][0]


def web_item(url, title="A page", text=None, **more):
    return item(url=url, title=title, text=text or f"{title}. The text of {url}.", **more)


@pytest.fixture
def full(ready):
    """Stored pages, three posts that link to one of them, a short post, a long post, and one source that the user asked for."""
    ready.url = "https://docs.example.org/guide/"
    load(ready, *(web_item(ready.url + x) for x in "abc"), web_item("https://docs.example.org/guide2/x"), web_item("https://news.example.com/n", "Postgres indexes"), web_item("https://other.example/o", "Mypostgresql"),
         *(item(platform_id=str(n), text=f"Read this {n}", links=[{"url": ready.url + "c", "relation": "links_to"}]) for n in range(3)), item(platform_id="short", text="Nice day"), item(platform_id="long", text=LONG))
    ready.asked = ready("ingest", ready.file("asked.md", "# Asked\n\nA text that the user asked for.\n"))["doc_id"]
    return ready


def test_e2e_01_rules_select_a_small_set_with_reasons(full):
    everything = full.sql("SELECT count(*) FROM document")[0][0]
    before = dump(full)
    dry = triage(full, "run", "--dry-run", "--all")
    c = doc(full, full.url + "c")
    assert picked(dry) == {c: "links"} and dry["selected"][0]["links"] == 3 and dry["selected"][0]["changed"] and dump(full) == before
    assert dry["not_touched"] == {"asked": 1, "chosen": 0, "synthesized": 0} and dry["indexed_by_reason"] == {"no_rule": 9, "short_post": 1}
    assert len(dry["others"]) + 2 == everything and {x["doc_id"]: x["why"] for x in dry["others"]}["demo_short"] == "short_post"
    head = full.git("rev-parse", "HEAD")
    r = triage(full, "run")
    assert picked(r) == {c: "links"} and queue(full) == {c, full.asked}
    again = triage(full, "run")
    assert picked(again) == {c: "links"} and not again["selected"][0]["changed"]
    assert full.git("rev-parse", "HEAD") == head and list((full.vault / "wiki/concepts").glob("*.md")) == [] and full("doctor")["findings"] == []  # nothing is synthesized


def test_the_rules_of_the_user(full):
    rules(full, 'queue_sites = ["https://docs.example.org/guide"]\nqueue_words = ["postgres"]\nindex_sites = ["docs.example.org/guide/b"]\nlinked_from = 0\n')
    r = triage(full, "run", "--all")
    a, b, c, news = (doc(full, x) for x in (full.url + "a", full.url + "b", full.url + "c", "https://news.example.com/n"))
    assert picked(r) == {a: "site", c: "site", news: "words"} and {x["doc_id"]: x["why"] for x in r["others"]}[b] == "index_site"
    assert [x["why"] for x in r["selected"]] == ["site", "site", "words"]
    rules(full, 'queue_sites = ["example.org"]\nlinked_from = 0\nlimit = 2\n')  # also docs.example.org, but what waits stays first
    r = triage(full, "run")
    assert len(r["selected"]) == 2 and {a, c} == set(picked(r)) and r["taken_out"][0]["doc_id"] == news and r["indexed_by_reason"]["limit"] == 2
    rules(full, "limit = 0\n")
    assert triage(full, "run")["selected"] == [] and queue(full) == {full.asked}
    for bad in ('limit = "5"', "limit = -1", "limit = true", 'queue_sites = "x"', 'queue_words = [""]', "other = 1"):
        rules(full, bad + "\n")
        assert triage(full, "run", code=1)["error"]["code"] == "BRAIN_E_CONFIG_INVALID", bad


def test_the_rules_of_the_user_do_not_push_out_what_waits(full):
    """The weakest rule selected it first. Then a stronger rule fits other sources, and there is one place."""
    rules(full, "limit = 1\n")
    c = doc(full, full.url + "c")
    assert picked(triage(full, "run")) == {c: "links"}
    rules(full, 'limit = 1\nqueue_sites = ["news.example.com"]\n')
    r = triage(full, "run")
    assert picked(r) == {c: "links"} and r["taken_out"] == [] and r["indexed_by_reason"]["limit"] == 1


def test_a_choice_of_the_user_is_never_changed_by_a_rule(full):
    a, c = doc(full, full.url + "a"), doc(full, full.url + "c")
    triage(full, "run")
    assert triage(full, "set", "indexed", full.url + "c", full.asked)["sources"] == [c, full.asked]
    triage(full, "set", "queued", a)
    for text in ('queue_sites = ["docs.example.org"]\n', 'index_sites = ["docs.example.org"]\n', "limit = 0\n"):
        rules(full, text)
        r = triage(full, "run")
        assert a in queue(full) and not {c, full.asked} & queue(full) and not {a, c} & set(picked(r)) and r["not_touched"]["chosen"] == 3
    assert load(full, web_item(full.url + "a", text="A new text of this page."), name="n.jsonl")["new_revision"] == 1 and a in queue(full)  # an import is no choice
    assert triage(full, "set", "queued", "res_aaaaaaaaaaaa", a, code=1)["error"]["code"] == "BRAIN_E_SOURCE_UNKNOWN"


def test_a_source_that_a_rule_selected_and_the_user_asked_for(full):
    """After `brain ingest`, the source belongs to the user, and no rule takes it out."""
    triage(full, "run")
    c = doc(full, full.url + "c")
    full("ingest", full.file("c.md", "# C\n\nThe page as the user saved it.\n"), "--url", full.url + "c")
    rules(full, "limit = 0\n")
    assert triage(full, "run")["not_touched"]["asked"] == 2 and c in queue(full)


def test_a_page_that_the_user_asked_for_again_is_a_choice(web, site):
    """The text is the same, so there is no new revision. The wish of the user still counts."""
    url = site.add("/p", ARTICLE)
    web("import", export(web, [post(1, "A https://t.co/a", **link(url))]))
    web("work")
    rules(web, f'queue_sites = ["{site.host.split(":")[0]}"]\n')
    assert len(triage(web, "run")["selected"]) == 1 and web("ingest", url)["status"] == "unchanged"
    rules(web, "limit = 0\n")
    r = triage(web, "run")
    assert r["taken_out"] == [] and r["not_touched"]["asked"] == 1 and queue(web) == {doc(web, url)}


def test_an_undo_gives_back_the_state_from_before(full):
    w, state = Wiki(full), lambda: {k: s for k, s in full.sql("SELECT doc_id, triage FROM document WHERE triage<>'indexed'")}
    a, b, mine = doc(full, full.url + "a"), doc(full, full.url + "b"), full.asked
    rules(full, 'queue_words = ["postgres"]\nlinked_from = 0\n')
    ruled, = picked(triage(full, "run"))
    triage(full, "set", "indexed", a)
    before = state()
    assert before == {mine: "queued", ruled: "queued"}  # `a` is the choice of the user, and nobody chose `b`

    words = {a: "A page. The text of https", b: "A page. The text of https", ruled: "Postgres indexes. The text of", mine: "A text that the user asked for."}
    def use(n, *docs):
        notes = "\n".join(f'[^{i}]: [[{d}.r1|S]] — "{words[d]}"' for i, d in enumerate(docs))
        return w.add(n, "A statement." + "".join(f"[^{i}]" for i in range(len(docs))) + "\n\n" + notes, "ingest", *(x for d in docs for x in ("--source", f"{d}.r1")))["run_id"]

    w.human("wiki/log.md", w.read("log.md") + f"\nI want to read [[{a}.r1|S]].\n")  # the log is no use of a source
    one = use(1, a, b, mine, ruled)
    assert state() == dict.fromkeys((a, b, mine, ruled), "synthesized")
    two = use(2, a, mine)
    w.run("revert", two)
    assert state() == dict.fromkeys((a, b, mine, ruled), "synthesized")  # the first page still has them
    w.run("revert", one)
    assert state() == before and triage(full, "run")["not_touched"] == {"asked": 1, "chosen": 1, "synthesized": 0} and state() == before

    # the first of two runs goes, and a source that changed after its use waits, also after an undo of the second use
    one, two = use(3, a, b), use(4, a)
    w.run("revert", one)
    assert state() == {**before, a: "synthesized"}
    load(full, web_item(full.url + "a", text="A new text of this same page."), name="n.jsonl")
    triage(full, "set", "queued", a)
    five = w.add(5, f'Newer.[^1]\n\n[^1]: [[{a}.r2|S]] — "A new text of this same page."', "ingest", "--source", f"{a}.r2")["run_id"]
    assert state()[a] == "synthesized"
    w.run("revert", five)
    assert state()[a] == "queued"  # page 4 has only the old text

    # a run from an older version of `brain` has no record
    six = use(6, b)
    set_(full, "DELETE FROM job WHERE stage='synthesize'")
    w.run("revert", six)
    assert state()[b] == "queued" and full("doctor")["ok"]


def test_only_stored_sources_and_no_state_of_the_wiki_change(ready):
    ready("import", export(ready, [post(1, "Look https://t.co/a", **link("https://example.org/later"))]))
    later = doc(ready, "https://example.org/later")
    rules(ready, 'queue_sites = ["example.org"]\n')
    assert triage(ready, "run")["selected"] == [] and triage(ready, "set", "queued", later, code=1)["error"]["code"] == "BRAIN_E_SOURCE_UNKNOWN"
    w = Wiki(ready)
    w.rev = ready("ingest", ready.file("s.md", "# S\n\nThe client waits five seconds for the network and then it stops.\n"), "--url", "https://example.org/s")["rev_id"]
    w.add(0, sourced(w, "clm-aaaaaaaa", "The client waits five seconds for the network and then it stops.") + "\n\nSee also https://named.example/x.", "ingest", "--source", w.rev)
    load(ready, web_item("https://named.example/x"))
    r = triage(ready, "run")
    assert picked(r) == {doc(ready, "https://named.example/x"): "wiki"} and r["not_touched"]["synthesized"] == 1
    assert triage(ready, "set", "indexed", w.rev, code=1)["error"]["code"] == "BRAIN_E_ALREADY_USED"


def test_forget_removes_the_choice(full):
    c = doc(full, full.url + "c")
    triage(full, "run")
    gone(full, c)
    assert full.sql("SELECT count(*) FROM job WHERE stage='triage'") == [(0,)] and triage(full, "run")["selected"] == []


def test_private_sources_have_no_name(full):
    load(full, web_item("https://secret.example/salary", "Salary talk"), item(platform_id="p1", text="Salary post"), name="p.jsonl", sensitivity="private")
    rules(full, 'queue_sites = ["secret.example"]\n')
    r = triage(full, "run", "--all")
    assert "alary" not in json.dumps(r) and "demo_p1" not in json.dumps(r) and [x["private"] for x in r["selected"]] == [True, False]
    assert "secret.example/salary" in json.dumps(triage(full, "run", "--private")["selected"])


# ---- dashboards/coverage.md

def cover(brain):
    r = brain("dashboards", "coverage")
    jsonschema.validate(r, {"$ref": "#/$defs/DashboardResult", **SCHEMA})
    return r["pages"][0], (brain.vault / "dashboards/coverage.md").read_text()


def rows(text, title):
    part = re.search(rf"^## {title}\n(.*?)(?=^## |^<!-- )", text, re.S | re.M)[1]
    cells = [[x.strip() for x in row.strip("| ").split(" | ")] for row in part.split("\n") if row.startswith("| ")]
    return {r[0]: [int(x) if x.isdigit() else x for x in r[1:]] for r in cells[1:]}


def test_coverage_counts_each_site_and_topic(web, site):
    good, bad, later = site.add("/good", ARTICLE), site.add("/bad", "x", status=404), site.add("/later", ARTICLE.replace("five", "six"))
    web("import", export(web, [post(1, "A https://t.co/a", **link(good), folder_ids=["f1"], folders=["Reading"]), post(2, "B https://t.co/a", **link(bad), folder_ids=["f1"], folders=["Reading"]),
                               post(3, "C", quoted_tweet={"tweet_id": "9", "full_text": "Q", "author": {"screen_name": "b"}})]))
    web("work")
    web("import", export(web, [post(4, "D https://t.co/a", **link(later))], "y.json"))
    w = Wiki(web)
    w.rev = web("ingest", web.file("s.md", "# S\n\nThe client waits five seconds for the network and then it stops.\n"), "--url", "https://www.example.org/s")["rev_id"]
    w.add(0, sourced(w, "clm-aaaaaaaa", "The client waits five seconds for the network and then it stops."))  # no record of a run: the quote is sufficient
    web("ingest", web.file("s2.md", "# S\n\nThe client waits six seconds now.\n"), "--url", "https://www.example.org/s")  # the page quotes the older text: also used
    web("ingest", web.file("own.md", "# Own\n\nA file of my own.\n"))
    aside = web("ingest", web.file("t.md", "# T\n\nNothing.\n"), "--url", "https://example.org/t")["doc_id"]
    set_(web, "UPDATE document SET triage='skipped' WHERE doc_id=?", aside)
    before, kept = dump(web), files(web)
    page, text = cover(web)
    assert dump(web) == before and files(web) == kept
    #                                   stored, selected, used, waiting, failed, address only
    assert rows(text, "By site") == {"x.com": [4, 0, 0, 0, 0, 1], "127.0.0.1": [1, 0, 0, 1, 1, 0], "example.org": [2, 1, 1, 0, 0, 0], "(your own files and posts without an address)": [1, 1, 0, 0, 0, 0]}
    assert rows(text, "By topic") == {"Reading": [2, 0, 0, 0, 0, 0]} and "1 of the stored sources has no useful text" in text
    assert [(x["site"], x["count"]) for x in page["details"]["failures"]] == [("127.0.0.1", 1)] and "HTTP 404" in page["details"]["failures"][0]["reason"] and "HTTP 404" in text
    assert page["details"]["total"] == {"sources": 11, "stored": 8, "selected": 2, "used": 1, "waiting": 1, "failed": 1, "address_only": 1, "set_aside": 1}
    assert page["attention"] == [{"what": "failed_downloads", "count": 1, "text": "1 download failed.", "command": "brain work --retry-failed"}] and "%" not in re.sub(r"%%", "", text.split("## How to read")[0])
    first = web("dashboards", "coverage") and (web.vault / "dashboards/coverage.md").read_text()
    assert re.sub(r"Made by .*|<!-- brain:.*", "", first) == re.sub(r"Made by .*|<!-- brain:.*", "", text)


def test_coverage_says_why_sources_are_selected(full):
    triage(full, "run")
    triage(full, "set", "queued", full.url + "a")
    page, text = cover(full)
    assert page["details"]["selected_by"] == {"asked": 1, "chosen": 1, "links": 1} and "enough other sources link to it" in text
    assert rows(text, "By site")["docs.example.org"][:2] == [4, 2]


def test_coverage_never_names_a_private_source(ready):
    secret = "https://secret-clinic.example/salary"
    folder = [{"id": "s", "title": "Salary folder"}]
    load(ready, web_item(secret, "Salary talk", collections=folder), item(url="https://hidden.example/later"), sensitivity="private")
    load(ready, web_item("https://open.example/a", collections=[*folder, {"id": "o", "title": "Open"}]), name="o.jsonl")
    set_(ready, "UPDATE job SET status='dead', last_error='failed: https://hidden.example/later leads to a login'")
    page, text = cover(ready)
    for word in ("alary", "clinic", "hidden", "login"):
        assert word not in text + json.dumps(page), word
    assert rows(text, "By site")["(private sources)"] == [1, 0, 0, 0, 1, 0] and rows(text, "By topic") == {"(private sources)": [2, 0, 0, 0, 0, 0], "Open": [1, 0, 0, 0, 0, 0]}


def test_coverage_shows_names_only_as_words(ready):
    load(ready, web_item("https://open.example/a", EVIL, collections=[{"id": "e", "title": EVIL}]))
    _, text = cover(ready)
    body = text.split("## By topic")[1].split("## How to read")[0]
    assert "[[" not in body and "<img" not in body and "`=" not in body and "%%" not in body and len(rows(text, "By topic")) == 1


def test_coverage_is_empty_and_cut(ready):
    assert "There are no sources yet." in cover(ready)[1]
    load(ready, *(web_item(f"https://s{i:02}.example/a") for i in range(35)))
    page, text = cover(ready)
    table = rows(text, "By site")
    assert len(table) == 31 and table["… and 5 more"] == [5, 0, 0, 0, 0, 0] and len(page["details"]["sites"]) == 35
    (ready.vault / "dashboards/coverage.md").write_text(text + "mine\n")
    page, text = cover(ready)
    assert page["copy"].startswith("dashboards/coverage.edited-") and page["copy"].removesuffix(".md") in text
