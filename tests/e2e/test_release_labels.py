"""A changelog that shows the version of each release in a button, as on sites that Mintlify makes. Without the version, brain cannot say which release changed a rule."""
import re
import sqlite3

import pytest
from conftest import codes
from test_refresh import changes, run, tiers

PACKAGE = "pkg:npm/tool"
MENU = "<button type='button' aria-haspopup='menu'>9.9.9</button><button>Copy page</button>"
OLD = {"1.1.0": "<p>Deny rules now apply to subagents too.</p>", "1.0.0": "<h2>Fixes</h2><p>The first release waits five seconds.</p><h3>Known problems</h3><p>None that we know about.</p>"}
NEW = {"1.2.0": "<p>The limit for one output is now 200 lines.</p>", **OLD}


def page(releases, label="update-label"):
    parts = "".join(f"""<div class="update flex" id="{v}"><div><a href="#{v}" aria-label="Navigate to changelog: {v}"></a>
        <button type="button" data-component-part="{label}">{v}</button><div data-component-part="update-description">December {v[2]}, 2026</div></div>
        <div data-component-part="update-content">{text}</div></div>""" for v, text in releases.items())
    return f"<html><head><title>Tool changelog</title></head><body><main><h1>Tool changelog</h1>{MENU}<p>{'Release notes for the tool, with each change. ' * 6}</p>{parts}</main></body></html>"


def add(site, releases, **options):
    return site.add("/changelog", page(releases, **options), "text/html")


def as_before(web, rev):
    """The stored text as brain wrote it before it could read these labels."""
    path = web.vault / web.sql("SELECT md_path FROM revision WHERE rev_id=?", rev)[0][0]
    head, body = re.fullmatch(r"(---\n.*?\n---\n)(.*)", path.read_text(), re.S).groups()
    body = re.sub(r"^## \d\S*\n\n", "", body, flags=re.M)
    from hashlib import sha256
    digest = sha256(body.encode()).hexdigest()
    head = re.sub(r"body_sha256: \w+", f"body_sha256: {digest}", head.replace("html@2", "html@1"))
    path.write_text(head + body)
    web.git("commit", "--no-verify", "-qam", "an older brain")
    with sqlite3.connect(web.data / "state.sqlite") as c:
        rule = c.execute("SELECT sql FROM sqlite_master WHERE name='revision_immutable'").fetchone()[0]
        c.execute("DROP TRIGGER revision_immutable")
        c.execute("UPDATE revision SET extractor='html@1', body_sha256=? WHERE rev_id=?", (digest, rev))
        c.execute(rule)
    assert codes(web("doctor")) == set()


def test_each_release_has_its_version_as_heading(web, site):
    r = web("ingest", add(site, NEW), "--kind", "changelog", "--subject", PACKAGE)
    assert r["outline"] == ["# Tool changelog", "## 1.2.0", "## 1.1.0", "## 1.0.0", "### Fixes", "#### Known problems"]
    text = (web.vault / r["path"]).read_text()
    assert "## 1.2.0\n\nDecember 2, 2026" in text and "9.9.9" not in text and "Copy page" not in text


@pytest.mark.parametrize("label", ["", "other"])
def test_other_buttons_stay_out(web, site, label):
    r = web("ingest", add(site, NEW, label=label))
    assert "1.2.0" not in (web.vault / r["path"]).read_text().split("---\n", 2)[2] and r["outline"][:2] == ["# Tool changelog", "## Fixes"]
    assert web.sql("SELECT extractor FROM revision") == [("html@1",)]


def test_a_saved_page_is_read_in_the_same_way(ready):
    r = ready("ingest", ready.file("log.html", page(NEW)))
    assert "## 1.1.0" in r["outline"]


def test_a_new_release_is_one_change_with_its_version(web, site):
    r = web("ingest", add(site, OLD), "--kind", "changelog", "--subject", PACKAGE)
    add(site, NEW)
    [change] = run(web, r["doc_id"])["changed"]
    assert tiers(change) == {"1.2.0": "added"}


@pytest.mark.parametrize("again", ["refresh", "ingest"])
def test_the_better_reading_is_not_a_change_of_the_source(web, site, again):
    """The page changed too. Only the new release is a change, and not the headings that the older brain could not read."""
    url = add(site, OLD)
    r = web("ingest", url, "--kind", "changelog", "--subject", PACKAGE)
    as_before(web, r["rev_id"])
    add(site, NEW)
    if again == "refresh":
        out = run(web, r["doc_id"])
        assert (out["checked"], out["unchanged"], out["reextracted"], len(out["changed"])) == (1, 0, 0, 1)
    else:
        assert web("ingest", url)["rev_id"] == r["doc_id"] + ".r3"
    [change] = changes(web, "list", "--all")["changes"]
    assert (change["from_rev"][-3:], change["to_rev"][-3:], tiers(change)) == (".r2", ".r3", {"1.2.0": "added"})
    assert web.sql("SELECT cause, extractor FROM revision ORDER BY seq") == [("first_capture", "html@1"), ("reextracted", "html@2"), ("source_changed", "html@2")]
    assert codes(web("doctor")) == set() and web.git("status", "--porcelain") == ""


def test_the_same_page_is_only_read_again(web, site):
    url = add(site, OLD)
    r = web("ingest", url)
    as_before(web, r["rev_id"])
    assert web("ingest", url)["rev_id"] == r["doc_id"] + ".r2" and web("ingest", url)["status"] == "unchanged"
    assert changes(web, "list", "--all")["changes"] == []


def test_a_page_that_starts_to_use_labels_did_change(web, site):
    r = web("ingest", add(site, OLD, label="other"))
    add(site, OLD)
    assert run(web, r["doc_id"])["changed"] and web.sql("SELECT cause FROM revision ORDER BY seq") == [("first_capture",), ("source_changed",)]
