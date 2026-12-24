import json

import jsonschema
import pytest
from conftest import ROOT
from pdf_fixture import PAPER, TEXT, pdf
from site_fixture import ARTICLE

SCHEMA = json.loads((ROOT / "docs/schemas/contracts.schema.json").read_text())


def bad(brain, name, data, words):
    e = brain("ingest", brain.file(name, data), code=2)["error"]
    assert e["code"] == "BRAIN_E_FILE_NOT_READABLE" and words in e["message"], e


def test_e2e_31_pdf_has_page_markers(ready):
    source = ready.file("study.pdf", pdf(PAPER))
    r = ready("ingest", source)
    jsonschema.validate(r, {"$ref": "#/$defs/IngestResult", **SCHEMA})
    text = (ready.vault / r["path"]).read_text()
    assert r["path"].startswith("raw/pdf/") and r["title"] == "A Study of Waiting in Networks"  # from the letters, not from the stamp at the side
    pages = text.split("## Page ")[1:]
    assert [p.split("\n")[0] for p in pages] == ["1", "2", "3", "4"]
    assert TEXT in pages[0] and "41% of clients" in pages[1] and "(no text on this page)" in pages[2]
    assert "\n\\# not a heading" in text and "\n\\```" in text and "<script" not in text and "alert(1)" in text
    assert "This transformer is attention-based and English-to be safe." in pages[3]  # a word is joined only if the document proves it
    assert ready("ingest", source)["status"] == "unchanged" and ready("doctor")["findings"] == []


@pytest.mark.parametrize("given,expected", [("Named Study", "Named Study"), ("Microsoft Word - x.docx", "A Study of Waiting in Networks"), ("", "A Study of Waiting in Networks")])
def test_pdf_title(ready, given, expected):
    assert ready("ingest", ready.file("s.pdf", pdf(PAPER, title=given)))["title"] == expected


def test_pdf_that_cannot_be_used(ready):
    bad(ready, "scan.pdf", pdf([[], [], []]), "scan")
    bad(ready, "mostly.pdf", pdf([[(10, TEXT)]] + [[]] * 9), "scan")
    bad(ready, "locked.pdf", pdf(PAPER, encrypt=True), "password")
    bad(ready, "broken.pdf", b"%PDF-1.4\nnothing", "damaged")
    bad(ready, "odd.pdf", b"", "damaged")
    assert ready.sql("SELECT count(*) FROM document") == [(0,)] and not (ready.data / "blobs").exists()


def test_e2e_31_pdf_limits(web, site):
    many = pdf([[(10, TEXT)]] * 30)
    url = site.add("/many.pdf", many, "application/pdf")
    web.limits(max_pdf_pages=20)
    r = web("ingest", url, code=3)
    assert r["status"] == "failed" and "30 pages; the limit is 20" in r["reason"] and web.sql("SELECT count(*) FROM revision") == [(0,)]
    web.limits()
    assert web("ingest", url)["status"] == "new_document"


def test_pdf_from_the_web(web, site):
    r = web("ingest", site.add("/a", pdf(PAPER), "application/octet-stream"))  # servers often give a wrong type
    assert web.sql("SELECT kind, extractor FROM document JOIN revision USING(doc_id)") == [("pdf", "pdf@1")] and r["path"].startswith("raw/pdf/")
    r = web("ingest", site.add("/b.pdf", ARTICLE, "application/pdf"), code=3)
    assert r["status"] == "failed" and r["rev_id"] is None


def test_saved_page_from_a_browser(ready):
    saved = ARTICLE.replace("<html>", "<!-- saved from url=(0024)https://example.org/docs/a?utm_source=x -->\n<html>", 1)
    r = ready("ingest", ready.file("page.html", saved))
    text = (ready.vault / r["path"]).read_text()
    assert r["title"] == "Timeouts" and "def f(x):" in text and "(https://example.org/other)" in text and "steal()" not in text
    assert ready.sql("SELECT canonical_url, kind FROM document") == [("https://example.org/docs/a", "web")]
    assert ready("ingest", ready.file("other.htm", ARTICLE.replace("five", "nine")), "--url", "https://example.org/docs/a")["rev_id"] == r["doc_id"] + ".r2"
    bad(ready, "app.html", '<html><body><div id="root"></div><script src="a.js"></script></body></html>', "JavaScript")
