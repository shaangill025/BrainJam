import json
import time

import jsonschema
import pytest
from conftest import ROOT, codes
from site_fixture import ARTICLE, PARAGRAPH, Site

SCHEMA = json.loads((ROOT / "docs/schemas/contracts.schema.json").read_text())


def refused(brain, url, status, words=""):
    r = brain("ingest", url, code=3)
    jsonschema.validate(r, {"$ref": "#/$defs/IngestResult", **SCHEMA})
    assert r["status"] == status and words in r["reason"], r
    return r


def nothing_stored(brain):
    assert brain.sql("SELECT count(*) FROM document") == [(0,)] and brain.sql("SELECT count(*) FROM revision") == [(0,)]
    assert not list(brain.vault.glob("raw/*/*.md")) and not (brain.data / "blobs").exists()


def test_e2e_31_good_page(web, site):
    r = web("ingest", site.add("/docs/a", ARTICLE, ETag='"v1"'))
    jsonschema.validate(r, {"$ref": "#/$defs/IngestResult", **SCHEMA})
    text = (web.vault / r["path"]).read_text()
    assert r["title"] == "Timeouts" and r["outline"] == ["# Timeouts"] and 'author: "A. Writer"' in text
    assert '```python\ndef f(x):\n\tif x:   \n\n\n        return "a  b"\n```' in text  # code is byte for byte
    assert ">>> quoted()" in text and "in_list()   # <script>" in text
    assert "| connect | 5 |" in text and f"(http://{site.host}/other)" in text
    assert "`<script>` with care &lt;b>. See" in text and "[bad](#removed)" in text and "[image: chart]" in text
    for gone in ("Menu entry", "Site banner", "Copyright line", "steal()", "¶"):
        assert gone not in text
    assert web.sql("SELECT etag, origin, triage FROM document") == [('"v1"', "url", "queued")] and web("doctor")["findings"] == []
    agent = site.requests[-1][2]
    assert "gill" not in json.dumps(agent).lower() and "Cookie" not in agent and agent["User-Agent"].startswith("brain/")


def test_e2e_31_bad_answers_have_a_reason_and_no_revision(web, site):
    refused(web, f"http://{site.host}/none", "failed", "HTTP 404")
    refused(web, site.add("/gone", "x", status=500), "failed", "HTTP 500")
    refused(web, site.add("/members", "x", status=403), "auth_gated", "HTTP 403")
    refused(web, site.add("/form", "<html><body><p>Welcome back</p><form><input type=password></form></body></html>"), "auth_gated", "login form")
    site.add("/login", ARTICLE)
    refused(web, site.redirect("/paid", "/login?next=/paid"), "auth_gated", "login page")
    refused(web, site.add("/app", '<html><body><div id="root"></div><script src="/a.js"></script></body></html>'), "needs_js")
    refused(web, site.add("/empty", "<html><body><nav>only a menu</nav></body></html>"), "failed", "no text")
    refused(web, site.add("/p.pdf", b"%PDF-1.7", "application/pdf"), "failed", "damaged")
    refused(web, site.add("/img", b"\x89PNG", "image/png"), "unsupported")
    refused(web, site.redirect("/loop", "/loop"), "failed", "redirects")
    nothing_stored(web)
    assert web.sql("SELECT count(*), count(DISTINCT target) FROM finding WHERE status='open'") == [(10, 10)]


def test_finding_is_closed_when_the_page_works_again(web, site):
    url = site.add("/a", "x", status=503)
    refused(web, url, "failed")
    refused(web, url, "failed")
    assert web.sql("SELECT status FROM finding") == [("open",)]
    site.add("/a", ARTICLE)
    web("ingest", url)
    assert web.sql("SELECT status FROM finding") == [("fixed",)]


@pytest.mark.parametrize("address", ["http://127.0.0.1:{port}/a", "http://localhost:{port}/a", "http://[::1]:{port}/a", "http://[::ffff:127.0.0.1]:{port}/a",
                                     "http://2130706433:{port}/a", "http://0.0.0.0:{port}/a", "http://10.0.0.1/", "http://169.254.169.254/latest/meta-data",
                                     "http://[fd00::1]/", "http://[64:ff9b::7f00:1]/", "http://100.64.0.1/"])
def test_e2e_31_private_addresses_get_no_request(web, address):
    other = Site()  # a second local server that is not on the allow list
    try:
        r = web("ingest", address.format(port=other.server.server_port), code=1)
        assert r["error"]["code"] == "BRAIN_E_URL_PRIVATE_ADDRESS" and other.requests == []
    finally:
        other.close()
    nothing_stored(web)


def test_e2e_31_redirect_to_a_private_address_is_stopped(web, site):
    other = Site()
    try:
        for i, target in enumerate([f"http://{other.host}/secret", f"http://localhost:{other.server.server_port}/secret", f"//{other.host}/x"]):
            assert web("ingest", site.redirect(f"/r{i}", target), code=1)["error"]["code"] == "BRAIN_E_URL_PRIVATE_ADDRESS"
        assert web("ingest", site.redirect("/f", "file:///etc/passwd"), code=1)["error"]["code"] == "BRAIN_E_URL_INVALID"
        site.redirect("/robots.txt", f"http://{other.host}/robots.txt")
        assert web("ingest", site.add("/ok", ARTICLE), code=1)["error"]["code"] == "BRAIN_E_URL_PRIVATE_ADDRESS"
        assert other.requests == []
    finally:
        other.close()
    nothing_stored(web)


def test_e2e_31_robots(web, site):
    site.add("/robots.txt", "User-agent: other\nDisallow: /\n\nUser-agent: *\nDisallow: /private\nAllow: /private/open\nDisallow: /*.cgi$\nDisallow: /a*b*c*d*e*f*g*h*i*j*k*zz\n", "text/plain")
    for path in ("/private/x", "/%70rivate/x", "/run.cgi"):
        refused(web, site.add(path, ARTICLE), "blocked_by_robots")
    refused(web, site.redirect("/go", "/private/x"), "blocked_by_robots")
    for path in ("/private/open", "/run.cgi?a=1", "/a" + "bcdefghijk" * 150):
        web("ingest", site.add(path, ARTICLE + f"<!-- {path} -->"))
    assert not {"/private/x", "/%70rivate/x", "/run.cgi"} & set(site.paths())
    site.add("/robots.txt", "User-agent: brain\nDisallow: /docs\n\nUser-agent: *\nDisallow: /\n", "text/plain")
    web("ingest", site.add("/named", ARTICLE))
    site.add("/robots.txt", "x", status=503)
    refused(web, site.add("/later", ARTICLE), "failed", "robots.txt")
    assert "/later" not in site.paths()


def test_e2e_31_size_and_compression_limits(web, site):
    web.limits(max_bytes=200_000)
    refused(web, site.add("/big", "a" * 300_000), "failed", "larger than")
    refused(web, site.zipped("/bomb", 100_000_000), "failed", "larger than")
    refused(web, site.add("/odd", ARTICLE, Content_Encoding="br"), "failed", "compression")
    refused(web, site.add("/short", ARTICLE, Content_Length=len(ARTICLE.encode()) + 50, Connection="close"), "failed")
    nothing_stored(web)


def test_e2e_31_slow_server_is_stopped(web, site):
    web.limits(timeout_seconds=1)

    def drip(handler):
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html")
        handler.send_header("Content-Length", "100000")
        handler.end_headers()
        try:
            for _ in range(40):
                handler.wfile.write(b"a")
                handler.wfile.flush()
                time.sleep(0.2)
        except OSError:
            pass
    site.pages["/drip"] = drip
    start = time.time()
    refused(web, f"http://{site.host}/drip", "failed", "in time")
    assert time.time() - start < 5


def test_e2e_31_rate_limit_holds_between_commands(web, site):
    web.limits(interval_seconds=0.6)
    for i in range(2):
        web("ingest", site.add(f"/p{i}", ARTICLE.replace("five", str(i))))
    times = [t for t, _, _ in site.requests]
    assert len(times) == 4 and min(b - a for a, b in zip(times, times[1:])) >= 0.55


def test_e2e_32_redirects_become_names_of_one_document(web, site):
    final = site.add("/new", ARTICLE)
    first = web("ingest", site.redirect("/old", "/moved", 301), code=3)  # the next step does not exist yet
    assert first["status"] == "failed"
    site.redirect("/moved", "/new")
    a = web("ingest", f"http://{site.host}/old")
    b = web("ingest", final + "?utm_source=mail#part")
    assert a["status"] == "new_document" and (b["status"], b["doc_id"]) == ("unchanged", a["doc_id"])
    assert web.sql("SELECT canonical_url FROM document") == [(final,)]
    assert {x for x, in web.sql("SELECT alias FROM document_alias")} == {f"http://{site.host}/old", f"http://{site.host}/moved"}
    site.add("/new", ARTICLE.replace("five", "ten").replace("Menu entry", "New menu"))
    assert web("ingest", f"http://{site.host}/old")["rev_id"] == a["doc_id"] + ".r2"
    site.add("/new", ARTICLE.replace("five", "ten").replace("Menu entry", "Other menu"))
    assert web("ingest", final)["status"] == "unchanged"  # only the menu changed


def test_e2e_32_version_label_is_kept_when_it_is_not_given(web, site):
    url = site.add("/v", ARTICLE)
    a = web("ingest", url, "--subject", "pkg:pypi/httpx", "--subject-version", "0.27")
    assert web("ingest", url)["rev_id"] == a["rev_id"]
    assert web("ingest", url, "--subject", "pkg:pypi/httpx", "--subject-version", "0.28")["status"] == "new_revision"


def test_markdown_and_text_pages(web, site):
    r = web("ingest", site.add("/a.md", f"# Plain\n\n{PARAGRAPH}\n\nUse `<script>` first.\n\nLast words.\n", "text/markdown"))
    assert r["title"] == "Plain" and "Use `<script>` first.\n\nLast words." in (web.vault / r["path"]).read_text()


def test_hostile_text_is_fast_and_loses_nothing(web, site):
    evil = "<script " * 60_000 + "`" * 50_000 + " a`" * 50_000 + "\n\n> ```\n> x\n![p](https://t.example/p.png) tail\n"
    start = time.time()
    r = web("ingest", site.add("/evil.md", evil, "text/plain"))
    text = (web.vault / r["path"]).read_text()
    assert time.time() - start < 10 and "<script" not in text and "![p]" not in text and text.endswith("tail\n")
    refused(web, site.add("/deep", "<html><body>" + "<div>" * 100_000 + "x"), "failed", "converted")


def test_wrong_fetch_settings_are_refused(web):
    (web.data / "brain.toml").write_text("[fetch]\nallow_host = ['x']\n")
    assert web("ingest", "https://example.org/", code=1)["error"]["code"] == "BRAIN_E_CONFIG_INVALID"
    assert "CONFIG_INVALID" in json.dumps(web("doctor", code=1)) or codes(web("doctor", code=2))
