import json
import sys

import jsonschema
from conftest import ROOT

SCHEMA = json.loads((ROOT / "docs/schemas/contracts.schema.json").read_text())


def post(number, text="A post", **more):
    return {"tweet_id": str(number), "status": "available", "created_at": "Wed Dec 09 20:19:24 +0000 2026", "full_text": text,
            "author": {"name": "Ann", "screen_name": "ann"}, "metrics": {"likes": 1}, "folders": [], "folder_ids": [], **more}


def link(url, short="https://t.co/a"):
    return {"entities": {"urls": [{"url": short, "expanded_url": url, "display_url": "x"}]}}


def export(brain, posts, name="x.json", state="complete", **info):
    return brain.file(name, json.dumps({"export_metadata": {"tool": "xarchive", "schema_version": 2, "exported_at": "2026-12-20T00:00:00.000Z",
                                        "collection": {"bookmarks": state}, **info}, "folders": [{"id": "f1", "name": "Reading"}], "bookmarks": posts}))


def item(**more):
    return {"contract": "SourceItem/1", "origin": "demo", "captured_at": "2026-12-20T00:00:00Z", **more}


def good(result):
    jsonschema.validate(result, {"$ref": "#/$defs/ImportResult", **SCHEMA})
    return result


def test_e2e_01_xarchive_export(ready):
    posts = [post(1, "Read https://t.co/a now <b>bold</b> <script>x</script> &amp; go", **link("https://example.org/a?utm_source=x"), folder_ids=["f1"], folders=["Reading"]),
             post(2, "Same link https://t.co/a", **link("https://example.org/a")),
             post(3, "Look", quoted_tweet={"tweet_id": "9", "full_text": "Old\nwords", "author": {"screen_name": "bob"}},
                  media=[{"type": "photo", "url": "https://pbs.twimg.com/m.jpg", "alt_text": "a [cat]"}], in_reply_to_tweet_id="1"),
             {"tweet_id": "4", "status": "unavailable", "folders": []}, post(2), {"tweet_id": 5}, "text", post(6, "")]
    source = export(ready, posts)
    plan = good(ready("import", source, "--dry-run"))
    assert (plan["items"], plan["links"], plan["already_stored"], plan["top_sites"]) == (3, 3, 0, {"example.org": 1, "x.com": 2})
    assert ready.sql("SELECT count(*) FROM document") == [(0,)] and not list(ready.vault.glob("raw/*/*.md"))
    r = good(ready("import", source))
    assert (r["tool"], r["new_document"], r["new_links"], r["links_waiting"], r["notes"]) == ("xarchive", 3, 2, 1, [])
    assert sum(r["skipped"].values()) == 5 and r["skipped"]["the post is not available on X and has no saved text"] == 1
    text = (ready.vault / "raw/post/x_1.r1.md").read_text()
    assert "Read https://example.org/a?utm_source=x now &lt;b>bold&lt;/b> &lt;script>x&lt;/script> & go" in text
    assert 'author: "Ann (@ann)"' in text and 'published_at: "2026-12-09T20:19:24Z"' in text and "likes" not in text
    third = (ready.vault / "raw/post/x_3.r1.md").read_text()
    assert "> Quoted post by @bob:\n> Old\n> words" in third and "[photo: a cat](https://pbs.twimg.com/m.jpg)" in third
    assert ready.sql("SELECT from_doc, relation, to_doc FROM document_link WHERE from_doc='x_3' ORDER BY relation") == [("x_3", "quotes", "x_9"), ("x_3", "replies_to", "x_1")]
    assert ready.sql("SELECT count(DISTINCT to_doc), count(*) FROM document_link WHERE relation='links_to'") == [(1, 2)]
    assert ready.sql("SELECT title, doc_id FROM collection JOIN collection_member USING(collection_id)") == [("Reading", "x_1")]
    assert ready.sql("SELECT DISTINCT triage FROM document") == [("indexed",)]
    assert ready("doctor")["findings"] == [] and ready.git("status", "--porcelain") == ""


def test_e2e_01_second_import_adds_only_what_changed(ready):
    ready("import", export(ready, [post(1), post(2)]))
    head = ready.git("rev-parse", "HEAD")
    again = ready("import", export(ready, [post(1, metrics={"likes": 999}), {"tweet_id": "2", "status": "unavailable"}]))
    assert (again["unchanged"], again["new_document"], again["new_revision"]) == (1, 0, 0) and ready.git("rev-parse", "HEAD") == head
    r = ready("import", export(ready, [post(1, "Edited"), post(3)], state="partial"))
    assert (r["new_revision"], r["new_document"]) == (1, 1) and "partial" in r["notes"][0]
    assert ready.sql("SELECT rev_id FROM revision ORDER BY rev_id") == [("x_1.r1",), ("x_1.r2",), ("x_2.r1",), ("x_3.r1",)]


def test_e2e_01_import_continues_after_a_stop(ready):
    posts = [post(n, f"Post {n} https://t.co/a", **link(f"https://example.org/{n}")) for n in range(600)]
    source = export(ready, posts)
    hook = ready.vault / ".git/hooks"
    ready.git("config", "core.hooksPath", str(hook))
    hook.mkdir(exist_ok=True)
    # a later commit fails, so its group is on disk but not in Git or SQLite
    (hook / "reference-transaction").write_text('#!/bin/sh\n[ "$1" = prepared ] && grep -q refs/heads/ || exit 0\n[ "$(git rev-list --count HEAD)" -lt 2 ]\n')
    (hook / "reference-transaction").chmod(0o755)
    assert ready("import", source, code=3)["error"]["code"] == "BRAIN_E_GIT_FAILED"
    stored, files = ready.sql("SELECT count(*) FROM revision")[0][0], len(list(ready.vault.glob("raw/post/*.md")))
    assert 0 < stored < files and ready.git("status", "--porcelain")  # earlier groups are safe, and the stopped group left files that nothing knows yet
    (hook / "reference-transaction").unlink()
    ready.git("config", "core.hooksPath", ".githooks")
    r = ready("import", source)
    assert (r["unchanged"], r["new_document"], r["links_waiting"]) == (files, 600 - files, 600)
    assert ready.sql("SELECT count(*), count(DISTINCT doc_id) FROM revision") == [(600, 600)]
    assert ready("doctor")["findings"] == [] and ready.git("status", "--porcelain") == ""


def test_e2e_01_linked_page_is_filled_by_ingest(web, site):
    from site_fixture import ARTICLE
    final = site.add("/new", ARTICLE)
    short = site.redirect("/s", "/new")
    web("import", export(web, [post(1, "a", **link(short)), post(2, "b", **link(final))]))
    assert web.sql("SELECT count(*) FROM job WHERE status='pending'") == [(2,)]
    r = web("ingest", short)
    assert r["status"] == "new_document"
    assert web.sql("SELECT kind, title, origin FROM document WHERE doc_id=?", r["doc_id"]) == [("web", "Timeouts", "url")]
    assert web.sql("SELECT count(*) FROM job WHERE status='pending'") == [(0,)]  # both addresses lead to this page
    assert web.sql("SELECT count(DISTINCT COALESCE(merged_into, doc_id)) FROM document_link JOIN document ON doc_id=to_doc") == [(1,)]
    assert web("ingest", final)["doc_id"] == r["doc_id"] and web("doctor")["findings"] == []


def test_one_post_has_one_identity(ready):
    ready("import", export(ready, [post(7)]))
    f = ready.file("p.md", "# Clip\n\nA post\n")
    assert ready("ingest", f, "--url", "https://twitter.com/new_name/status/7?s=20", "--kind", "post")["doc_id"] == "x_7"


def test_private_import_keeps_the_text_out_of_the_vault(ready):
    ready("import", export(ready, [post(1, "Secret words")]), "--sensitivity", "private")
    assert "Secret" not in (ready.vault / "raw/post/x_1.r1.md").read_text() + ready.git("log", "-p")
    assert "Secret words" in (ready.data / "restricted/x_1.r1.md").read_text()
    assert ready("import", export(ready, [post(1, "Other")]))["skipped"] == {"stored before with another sensitivity": 1}


def test_wrong_exports_store_nothing(ready):
    for text, code, exit_code in [("{}", "FORMAT_UNSUPPORTED", 1), ("not json", "FORMAT_UNSUPPORTED", 1), ("", "FORMAT_UNSUPPORTED", 1), ("[" * 100_000, "FORMAT_UNSUPPORTED", 1)]:
        assert ready("import", ready.file("bad.json", text), code=exit_code)["error"]["code"] == f"BRAIN_E_{code}"
    assert ready("import", export(ready, [post(1)], schema_version=3), code=1)["error"]["code"] == "BRAIN_E_FORMAT_UNSUPPORTED"
    assert ready("import", export(ready, []), code=2)["error"]["code"] == "BRAIN_E_IMPORT_EMPTY"
    assert ready.sql("SELECT count(*) FROM document") == [(0,)]


def tool(brain, code, *args, name="demo"):
    script = brain.file(f"{name}.py", code)
    settings = brain.data / "brain.toml"
    settings.write_text(settings.read_text() + f"\n[tools.{name}]\ncommand = {json.dumps([sys.executable, str(script), *args])}\n")


def test_another_tool_through_the_contract(ready):
    lines = [item(platform_id="a-b_c", text="# Clip\n\nWords", kind="video", url="https://video.example/watch?v=1", collections=[{"id": "l", "title": "List"}]),
             item(url="https://example.org/only-link"), item(platform_id="n1", text="No address"), item(origin="res", platform_id="1", text="x"),
             item(url="file:///etc/passwd", text="x"), item(platform_id="2"), {**item(url="https://example.org/z"), "links": 5}, {"contract": "Other/1"}]
    for x in lines[:3]:
        jsonschema.validate(x, {"$ref": "#/$defs/SourceItem", **SCHEMA})
    source = ready.file("in.txt", "\n".join(map(json.dumps, lines)) + "\nbroken\n")
    tool(ready, "import sys, os; assert 'SECRET_KEY' not in os.environ; print(open(sys.argv[1]).read())", "{file}")
    r = good(ready("import", source, "--tool", "demo", env={"SECRET_KEY": "k"}))
    assert (r["tool"], r["new_document"], r["link_only"], sum(r["skipped"].values())) == ("demo", 2, 2, 5)
    assert ready("import", source)["unchanged"] == 4  # the same lines without the tool
    assert {k for k, in ready.sql("SELECT kind FROM document WHERE kind IS NOT NULL")} == {"video", "post"} and ready("doctor")["findings"] == []


def test_tool_failures_store_nothing(ready):
    tool(ready, f"import sys; print({json.dumps(json.dumps(item(platform_id='1', text='x')))}); sys.exit('no login')")
    e = ready("import", "--tool", "demo", code=3)["error"]
    assert e["code"] == "BRAIN_E_TOOL_FAILED" and "no login" in e["message"] and ready.sql("SELECT count(*) FROM document") == [(0,)]
    assert ready("import", "--tool", "other", code=1)["error"]["code"] == "BRAIN_E_TOOL_UNKNOWN"
    assert ready("import", ready.file("f", "x"), "--tool", "demo", code=1)["error"]["code"] == "BRAIN_E_USAGE"
    settings = ready.data / "brain.toml"
    settings.write_text(settings.read_text() + '[tools.shell]\ncommand = "rm -rf x"\n')
    assert "BRAIN_E_CONFIG_INVALID" in json.dumps(ready("import", "--tool", "shell", code=1))
