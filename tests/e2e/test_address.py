"""arXiv and GitHub addresses, and equal text at two addresses (E2E-32, and the arXiv and GitHub parts of E2E-39)."""
import json
import re
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from conftest import ROOT
from pdf_fixture import pdf
from site_fixture import ARTICLE, PARAGRAPH, Site
from test_claims import claims, sourced
from test_mcp import host, permit  # noqa: F401
from test_refresh import age, run
from test_run import Wiki
from test_work import load

SCHEMA = json.loads((ROOT / "docs/schemas/contracts.schema.json").read_text())
NAMES = ["arxiv.org", "www.arxiv.org", "export.arxiv.org", "github.com", "raw.githubusercontent.com"]
ONE, TWO = "The client waits five seconds for the network.", "The client waits nine seconds for the network."
README = f"# Tool\n\n{PARAGRAPH}\n"
CODE = '# not a heading\ndef f(x):\n\tif x:   \n\n\n        return "<script>a  b</script> ```"\n'
SHA = "0123456789abcdef0123456789abcdef01234567"
RAW = "raw.githubusercontent.com/ann/tool/"
BLOB = "https://github.com/ann/tool/blob/"


@pytest.fixture(scope="session")
def certificate(tmp_path_factory):
    folder = tmp_path_factory.mktemp("tls")
    (folder / "c.cnf").write_text("[req]\ndistinguished_name=d\nx509_extensions=e\nprompt=no\n[d]\nCN=test\n[e]\nbasicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,digitalSignature\n"
                                  "subjectKeyIdentifier=hash\nsubjectAltName=" + ",".join(f"DNS:{n}" for n in NAMES) + "\n")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-config", folder / "c.cnf", "-keyout", folder / "k.pem", "-out", folder / "c.pem"], check=True, capture_output=True)
    return folder / "c.pem", folder / "k.pem"


@pytest.fixture
def net(web, site, certificate):
    """The vault of `web`, with a local server that answers for arXiv and GitHub."""
    hosts = Site(certificate)
    web.env |= {"PYTHONPATH": str(ROOT / "tests/e2e/net"), "TEST_HOSTS": ",".join(NAMES), "TEST_PORT": str(hosts.server.server_port), "SSL_CERT_FILE": str(certificate[0])}
    # Without the fake names, `brain` would ask the real sites. So nothing runs until a new Python process proves that it has them.
    probe = "import socket; print(socket.create_connection.__name__, *{x[4][0] for n in %r for x in socket.getaddrinfo(n, 443)})" % NAMES
    seen = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, env=web.env).stdout.split()
    if seen != ["local_only", "127.0.0.1"]:
        hosts.close()
        pytest.exit(f"The fake network of tests/e2e/net is not loaded: {seen}", returncode=3)
    settings = web.data / "brain.toml"

    def allow(*names, **more):
        web.limits(**more)
        settings.write_text(settings.read_text().replace("allow_hosts = [", "allow_hosts = [" + "".join(f'"{n}:443", ' for n in names)))
    allow(*NAMES)
    web.hosts, web.allow = hosts, allow
    yield web
    hosts.close()


def paper(net, number, versions, **headers):
    """arXiv as it answers: the PDF, with the version only in the name of the file. The last version is the newest."""
    for v, text in versions.items():
        body = pdf([[(20, "A Study of Waiting"), (10, text)], [(10, "A second page.")]])
        for path in (f"{number}{v}", number):
            net.hosts.add(f"arxiv.org/pdf/{path}", body, "application/pdf", Content_Disposition=f'inline; filename="{number.split("/")[-1]}{v}.pdf"', ETag=f'"{path}{v}"', **headers)
    net.hosts.add(f"arxiv.org/abs/{number}", ARTICLE, Last_Modified="Thu, 24 Dec 2026 00:00:00 GMT", ETag='"page"')


def ingest(net, url, *options, code=0, **more):
    r = net("ingest", url, *options, code=code, **more)
    if "error" not in r:
        jsonschema.validate(r, {"$ref": "#/$defs/IngestResult", **SCHEMA})
    return r


def old(net, url, *options):
    """Stored by the program before the rules."""
    return net("ingest", url, *options, env={"TEST_OLD_RULES": "1"})


def asked(net):
    return [p for p in net.hosts.paths() if not p.endswith("/robots.txt")]


def documents(net):
    return net.sql("SELECT count(*) FROM document WHERE merged_into IS NULL")[0][0]


def text_of(net, r):
    return (net.vault / r["path"]).read_text()


def people(net, *args):
    return subprocess.run([Path(sys.executable).parent / "brain", *args], capture_output=True, text=True, env=net.env).stdout


# ---- arXiv

def test_e2e_32_addresses_of_one_paper(net):
    paper(net, "2401.01234", {"v1": ONE, "v2": TWO})
    first = ingest(net, "https://arxiv.org/abs/2401.01234")
    assert (first["status"], first["subject_version"], first["title"], first["url"]) == ("new_document", "v2", "A Study of Waiting", "https://arxiv.org/abs/2401.01234")
    assert TWO in text_of(net, first) and first["path"].startswith("raw/pdf/")
    for url in ("https://arxiv.org/pdf/2401.01234", "https://arxiv.org/pdf/2401.01234v2.pdf", "https://arxiv.org/html/2401.01234v2#S2", "http://www.arxiv.org/abs/2401.01234v2?context=cs.LG",
                "https://export.arxiv.org/pdf/2401.01234.pdf", "https://arxiv.org/abs/arXiv:2401.01234"):
        r = ingest(net, url)
        assert (r["status"], r["rev_id"], r["same_text_as"]) == ("unchanged", first["rev_id"], []), url
    assert set(asked(net)) == {"arxiv.org/pdf/2401.01234", "arxiv.org/pdf/2401.01234v2"}  # never another host or the abstract page
    assert net.sql("SELECT canonical_url, kind FROM document") == [("https://arxiv.org/abs/2401.01234", "pdf")]
    assert net("doctor")["findings"] == [] and net.git("status", "--porcelain") == ""


def test_old_paper_numbers(net):
    paper(net, "math/0309136", {"v1": ONE})
    paper(net, "hep-th/0309136", {"v1": TWO})
    a = ingest(net, "https://arxiv.org/abs/math.GT/0309136v1")
    for url in ("https://arxiv.org/pdf/math/0309136", "https://arxiv.org/abs/math/0309136v1", "https://arxiv.org/pdf/math.gt/0309136.pdf"):
        assert ingest(net, url)["rev_id"] == a["rev_id"]
    b = ingest(net, "https://arxiv.org/abs/hep-th/0309136")  # the same number in another archive
    assert b["doc_id"] != a["doc_id"] and b["subject_version"] == "v1" and documents(net) == 2


def test_e2e_39_versions_are_revisions(net):
    paper(net, "2401.01234", {"v1": ONE, "v2": TWO})
    a = ingest(net, "https://arxiv.org/abs/2401.01234v1")
    b = ingest(net, "https://arxiv.org/pdf/2401.01234v2")
    assert (b["status"], b["doc_id"], b["rev_id"]) == ("new_revision", a["doc_id"], a["doc_id"] + ".r2")
    assert net.sql("SELECT seq, subject_version, cause FROM revision ORDER BY seq") == [(1, "v1", "first_capture"), (2, "v2", "source_changed")]
    assert 'subject_version: "v1"' in text_of(net, a) and ONE in text_of(net, a)
    assert [s["section"] for s in net("change", "list")["changes"][0]["sections"]] == ["page=1"]
    r = ingest(net, "https://arxiv.org/abs/2401.01234v1")  # it is here already
    assert (r["status"], r["rev_id"], r["newest_rev"]) == ("unchanged", a["rev_id"], b["rev_id"]) and net.sql("SELECT count(*) FROM revision") == [(2,)]


def test_an_old_version_does_not_become_the_present_text(net):
    paper(net, "2401.01234", {"v1": ONE, "v2": TWO})
    w = Wiki(net)
    new = ingest(net, "https://arxiv.org/abs/2401.01234")
    w.rev = new["rev_id"]
    w.add(0, sourced(w, "clm-aaaaaaaa", TWO), "ingest", "--source", w.rev)
    r = ingest(net, "https://arxiv.org/abs/2401.01234v1")
    assert (r["status"], r["subject_version"], r["rev_id"], r["newest_rev"]) == ("new_revision", "v1", new["doc_id"] + ".r2", new["doc_id"] + ".r3") and ONE in text_of(net, r)
    assert net.sql("SELECT subject_version FROM revision ORDER BY seq") == [("v2",), ("v1",), ("v2",)]
    found = net("search", "nine seconds", "--layer", "evidence")["evidence"]
    assert found and all(x["is_latest"] and x["owner_id"] == r["newest_rev"] for x in found) and net("search", "five", "--layer", "evidence")["evidence"] == []
    assert net("change", "list", "--all")["changes"] == [] and claims(w, "list", "--recheck") == {}  # nothing changed in the source
    assert net("doctor")["findings"] == [] and net.git("status", "--porcelain") == ""
    paper(net, "2401.01234", {"v3": TWO.replace("nine", "ten")})
    x = run(net, new["doc_id"])["changed"][0]
    assert (x["from_rev"], x["to_rev"], x["recheck"]) == (r["newest_rev"], new["doc_id"] + ".r4", ["clm-aaaaaaaa"])


def test_refresh_finds_a_new_version(net):
    paper(net, "2401.01234", {"v1": ONE})
    a = ingest(net, "https://arxiv.org/abs/2401.01234v1")
    age(net)
    assert run(net, "--all")["unchanged"] == 1
    paper(net, "2401.01234", {"v1": ONE, "v2": TWO})
    age(net)
    r = run(net, "--all")
    assert r["changed"][0]["to_rev"] == a["doc_id"] + ".r2" and "now_at" not in r["changed"][0]
    assert net.sql("SELECT subject_version FROM revision ORDER BY seq") == [("v1",), ("v2",)]
    assert asked(net)[1:] == ["arxiv.org/pdf/2401.01234"] * 2
    assert run(net, "https://arxiv.org/html/2401.01234v1")["unchanged"] == 1  # any address names the document


def test_a_paper_without_a_pdf_is_refused(net):
    net.hosts.add("arxiv.org/pdf/2401.09999", ARTICLE)
    r = ingest(net, "https://arxiv.org/abs/2401.09999", code=3)
    assert (r["status"], r["rev_id"]) == ("unsupported", None) and "no PDF" in r["reason"] and documents(net) == 0


# ---- GitHub

def test_e2e_32_addresses_of_one_file(net):
    for ref in ("main/", "feature/x/", SHA + "/", "v1.0/"):
        net.hosts.add(f"{RAW}{ref}docs/READ ME.md".replace(" ", "%20"), README.replace("Tool", ref), "text/plain; charset=utf-8")
    a = ingest(net, BLOB + "main/docs/READ%20ME.md?plain=1#L3")
    assert (a["title"], a["path"][:9], a["subject_version"]) == ("main/", "raw/repo/", None)
    for url in ("https://raw.githubusercontent.com/ann/tool/main/docs/READ%20ME.md?token=SECRET", "https://raw.githubusercontent.com/Ann/Tool/refs/heads/main/docs/READ%20ME.md",
                "https://github.com/ANN/tool/raw/main/docs/READ%20ME.md", "https://github.com/ann/tool/raw/refs/heads/main/docs/READ ME.md"):
        assert (r := ingest(net, url))["rev_id"] == a["rev_id"] and r["status"] == "unchanged", url
    assert set(asked(net)) == {RAW + "main/docs/READ%20ME.md"}  # robots.txt of github.com does not permit /raw/, and the token stays here
    assert "SECRET" not in "".join(map(str, net.sql("SELECT * FROM document_alias"))) + text_of(net, a)
    # another ref is another document; a branch name can contain a slash
    others = [ingest(net, BLOB + ref + "/docs/READ%20ME.md") for ref in ("feature/x", SHA, "v1.0")]
    assert len({a["doc_id"], *(r["doc_id"] for r in others)}) == 4
    assert ingest(net, "https://raw.githubusercontent.com/ann/tool/refs/heads/feature/x/docs/READ%20ME.md")["rev_id"] == others[0]["rev_id"]
    assert ingest(net, "https://raw.githubusercontent.com/ann/tool/refs/tags/v1.0/docs/READ%20ME.md")["rev_id"] == others[2]["rev_id"]


def test_e2e_39_code_is_copied(net):
    net.hosts.add(RAW + "main/src/a.py", CODE, "text/plain; charset=utf-8")
    r = ingest(net, BLOB + "main/src/a.py")
    assert r["title"] == "ann/tool/blob/main/src/a.py" and r["outline"] == [] and f"\n````python\n{CODE}````\n".replace("python", "py") in text_of(net, r)
    q = net("quote", r["rev_id"], 'return "<script>a  b</script> ```"')
    jsonschema.validate(q, {"$ref": "#/$defs/EvidenceRef", **SCHEMA})
    assert (q["found"], q["line"]) == (True, 6)  # as an editor counts, with the empty lines
    net.hosts.add(RAW + f"{SHA}/src/a.py", "\n\n" + CODE.replace("\n", "\r\n"), "text/plain; charset=utf-8")
    r = ingest(net, BLOB + SHA + "/src/a.py")
    assert net("quote", r["rev_id"], "def f(x): if x:")["line"] == 4 and net("quote", r["rev_id"], "# not a heading")["line"] == 3
    assert "line" not in net("quote", r["rev_id"], "these words are not in the file at all", code=2)


def test_the_line_in_a_code_file_through_the_mcp_server(net, host):  # noqa: F811
    """The same answer as the command. For a private file there is no line without the yes of the user, also not in the refusal."""
    net.hosts.add(RAW + "main/src/a.py", CODE, "text/plain; charset=utf-8")
    net.hosts.add(RAW + "main/src/b.py", CODE + "x = 1\n", "text/plain; charset=utf-8")
    words = "def f(x): if x:"
    public, private = ingest(net, BLOB + "main/src/a.py")["rev_id"], ingest(net, BLOB + "main/src/b.py", "--sensitivity", "private")["rev_id"]
    permit(net, "anthropic")
    h = host(net, "read", "--provider", "anthropic")
    ask = lambda rev, text, **more: h("kb_verify", quotes=[{"rev_id": rev, "quote": text}], **more)["quotes"][0]
    assert ask(public, words) == net("quote", public, words) and ask(public, words)["line"] == 2
    for text in (words, "def g(y): if y:"):
        q = ask(private, text)
        assert set(q) == {"rev_id", "quote", "found", "error"} and q["error"]["code"] == "BRAIN_E_PRIVATE_TEXT" and "line" not in json.dumps(q)
    assert ask(private, words, private=True)["line"] == 2


def test_e2e_39_locators_resolve(net, site):
    """PDF, both versions of a paper, a text and a code file of a repository, and a clipped page. The transcript is in test_captions.py."""
    paper(net, "2401.01234", {"v1": ONE, "v2": TWO})
    net.hosts.add(RAW + "main/README.md", f"# Tool\n\nWords.\n\n## Waiting\n\n{ONE}\n", "text/plain")
    net.hosts.add(RAW + "main/a.py", CODE, "text/plain")
    clip = net.file("clip.md", f"---\ntitle: A clip\nsource: https://example.org/clip\n---\n# A clip\n\n## Limits\n\n{TWO}\n")
    cases = [(net.file("p.pdf", pdf([[(20, "Another Study of Waiting"), (10, "First page.")], [(10, TWO)]])), TWO, "page=2"), ("https://arxiv.org/abs/2401.01234v1", ONE, "page=1"),
             ("https://arxiv.org/abs/2401.01234v2", TWO, "page=1"), (BLOB + "main/README.md", ONE, "Waiting"), (BLOB + "main/a.py", "def f(x):", "start"), (clip, TWO, "Limits")]
    for source, quote, locator in cases:
        rev = ingest(net, source)["rev_id"]
        q = net("quote", rev, quote)
        assert (q["found"], q["locator"]) == (True, locator), source
        assert " ".join(quote.split()) in " ".join(net("read", f"{rev}#{locator}")["untrusted_text"].split()), source  # the locator leads to the words


def test_e2e_04_a_paper_and_its_references(net):
    """Two addresses, one document. Each quote has a page. A reference is requested only after the user selected it."""
    paper(net, "2402.00002", {"v1": TWO})
    refs = "References: https://arxiv.org/abs/2402.00002 and https://github.com/ann/tool/blob/main/a.md"
    net.hosts.add("arxiv.org/pdf/2401.01234", pdf([[(20, "A Study of Waiting"), (10, ONE)], [(10, "We assume that the network is slow at night."), (10, refs)]]), "application/pdf",
                  Content_Disposition='inline; filename="2401.01234v3.pdf"')
    a = ingest(net, "https://arxiv.org/abs/2401.01234")
    b = ingest(net, "https://arxiv.org/pdf/2401.01234")
    assert (b["rev_id"], b["status"], a["subject_version"], documents(net)) == (a["rev_id"], "unchanged", "v3", 1)
    assert [net("quote", a["rev_id"], q)["locator"] for q in (ONE, "We assume that the network is slow at night.")] == ["page=1", "page=2"]
    assert not net("quote", a["rev_id"], "The network is never slow, not even at night.", code=2)["found"]
    w = Wiki(net)
    w.rev = a["rev_id"]
    w.add(0, sourced(w, "clm-aaaaaaaa", ONE), "ingest", "--source", w.rev)
    net("work")
    assert set(asked(net)) == {"arxiv.org/pdf/2401.01234"} and net.sql("SELECT count(*) FROM job WHERE stage='fetch'") == [(0,)] and documents(net) == 1
    ingest(net, "https://arxiv.org/abs/2402.00002")
    assert documents(net) == 2 and asked(net)[-1] == "arxiv.org/pdf/2402.00002" and net("doctor")["findings"] == []


def test_a_branch_can_change(net):
    net.hosts.add(RAW + "main/a.md", README, "text/plain")
    a = ingest(net, "https://raw.githubusercontent.com/ann/tool/main/a.md")
    net.hosts.add(RAW + "main/a.md", README.replace("five", "nine"), "text/plain")
    x = run(net, BLOB + "main/a.md")["changed"][0]
    assert (x["to_rev"], x["url"]) == (a["doc_id"] + ".r2", BLOB + "main/a.md")


def test_other_addresses_have_no_rule(net):
    pages = {"arxiv.org/list/cs.LG/recent": ARTICLE, "github.com/ann/tool": ARTICLE.replace("five", "six"), "github.com/ann/tool/tree/main/docs": ARTICLE.replace("five", "ten")}
    for path, body in pages.items():
        assert ingest(net, net.hosts.add(path, body))["url"] == "https://" + path
    assert asked(net) == list(pages)


# ---- network checks and redirects

def test_e2e_31_checks_apply_to_the_new_address(net, site):
    net.hosts.add(RAW + "main/a.md", README, "text/plain")
    net.allow("github.com", "arxiv.org")  # the file host leads to a private address and is not permitted
    assert ingest(net, BLOB + "main/a.md", code=1)["error"]["code"] == "BRAIN_E_URL_PRIVATE_ADDRESS" and net.hosts.requests == []
    assert ingest(net, site.redirect("/s", BLOB + "main/a.md"), code=1)["error"]["code"] == "BRAIN_E_URL_PRIVATE_ADDRESS" and net.hosts.requests == []
    assert ingest(net, "https://ann:pw@github.com/ann/tool/blob/main/a.md", code=1)["error"]["code"] == "BRAIN_E_URL_HAS_CREDENTIALS"
    net.allow(*NAMES, max_bytes=500)
    assert "larger than" in ingest(net, net.hosts.add(RAW + "main/b.md", README * 20, "text/plain"), code=3)["reason"]
    net.allow(*NAMES)
    net.hosts.redirect(RAW + "main/c.md", "http://10.0.0.1/c.md")
    assert ingest(net, BLOB + "main/c.md", code=1)["error"]["code"] == "BRAIN_E_URL_PRIVATE_ADDRESS"
    net.hosts.add("arxiv.org/robots.txt", "User-agent: *\nDisallow: /pdf\n", "text/plain")
    paper(net, "2401.01234", {"v1": ONE})
    assert ingest(net, "https://arxiv.org/abs/2401.01234", code=3)["status"] == "blocked_by_robots" and "arxiv.org/pdf/2401.01234" not in asked(net)
    assert documents(net) == 0


def test_a_redirect_can_lead_to_a_known_site(net, site):
    paper(net, "2401.01234", {"v1": ONE, "v2": TWO})
    net.hosts.add(RAW + "main/a.md", README, "text/plain")
    p = ingest(net, site.redirect("/doi", "https://arxiv.org/abs/2401.01234v1"))
    assert (p["url"], p["subject_version"]) == ("https://arxiv.org/abs/2401.01234", "v1") and ONE in text_of(net, p)
    f = ingest(net, site.redirect("/short", BLOB + "main/a.md"))
    assert f["url"] == BLOB + "main/a.md" and asked(net) == ["arxiv.org/pdf/2401.01234v1", RAW + "main/a.md"]
    assert dict(net.sql("SELECT alias, doc_id FROM document_alias")) == {f"http://{site.host}/doi": p["doc_id"], f"http://{site.host}/short": f["doc_id"]}


# ---- documents from before the rules

def test_an_old_document_keeps_its_id(net):
    paper(net, "2401.01234", {"v1": ONE})
    net.hosts.add(RAW + "main/a.md", README, "text/plain")
    p, f = old(net, "https://arxiv.org/pdf/2401.01234v1"), old(net, "https://raw.githubusercontent.com/ann/tool/main/a.md")
    before = {x: x.read_bytes() for x in net.vault.glob("raw/*/*.md")}
    assert ingest(net, "https://arxiv.org/abs/2401.01234")["rev_id"] == p["rev_id"] and ingest(net, BLOB + "main/a.md")["rev_id"] == f["rev_id"]
    assert ingest(net, "https://arxiv.org/pdf/2401.01234v1")["rev_id"] == p["rev_id"]
    assert dict(net.sql("SELECT alias, doc_id FROM document_alias")) == {"https://arxiv.org/abs/2401.01234": p["doc_id"], BLOB + "main/a.md": f["doc_id"]}
    assert net.sql("SELECT canonical_url FROM document ORDER BY 1") == [("https://arxiv.org/pdf/2401.01234v1",), ("https://raw.githubusercontent.com/ann/tool/main/a.md",)]
    paper(net, "2401.01234", {"v1": ONE, "v2": TWO})
    r = run(net, "https://arxiv.org/abs/2401.01234")
    assert r["changed"][0]["to_rev"] == p["doc_id"] + ".r2" and "now_at" not in r["changed"][0]
    assert {x: x.read_bytes() for x in before} == before and net("doctor")["findings"] == [] and documents(net) == 2


def test_an_old_web_page_of_a_paper_becomes_its_text(net):
    """Before the rules, brain stored the abstract page. The first refresh gets the PDF. That is not a change of the paper."""
    paper(net, "2401.01234", {"v1": ONE})
    page = old(net, "https://arxiv.org/abs/2401.01234")
    w = Wiki(net)
    w.rev = page["rev_id"]
    w.add(0, sourced(w, "clm-aaaaaaaa", "The client waits five seconds for network activity"), "ingest", "--source", w.rev)
    age(net)
    net.hosts.requests.clear()
    r = run(net)
    assert (r["checked"], r["reextracted"], r["unchanged"], r["changed"]) == (1, 1, 0, []) and net("change", "list", "--all")["changes"] == []
    assert "If-None-Match" not in net.hosts.requests[-1][2]  # what arXiv said about the abstract page is not true for the PDF
    assert net.sql("SELECT rev_id, cause, subject_version FROM revision ORDER BY seq")[1] == (page["doc_id"] + ".r2", "reextracted", "v1")
    age(net)
    assert run(net)["unchanged"] == 1 and net.hosts.requests[-1][2]["If-None-Match"]


def test_two_old_documents_of_one_paper_both_stay(net):
    paper(net, "2401.01234", {"v1": ONE})
    page, file = old(net, "https://arxiv.org/abs/2401.01234"), old(net, "https://arxiv.org/pdf/2401.01234")
    assert page["doc_id"] != file["doc_id"]
    r = ingest(net, "https://arxiv.org/pdf/2401.01234")
    assert (r["status"], r["rev_id"]) == ("unchanged", file["rev_id"])  # each old address still finds its own document
    age(net)
    r = run(net, "--all")
    assert (r["checked"], r["not_checked"], r["same_text"]) == (2, [], [{"doc_id": page["doc_id"], "same_as": file["doc_id"]}])
    assert ingest(net, "https://arxiv.org/html/2401.01234")["doc_id"] in (page["doc_id"], file["doc_id"]) and documents(net) == 2


# ---- import and work

def test_e2e_32_import_uses_the_same_rules(net):
    paper(net, "2401.01234", {"v1": ONE})
    net.hosts.add(RAW + "main/a.md", README, "text/plain")
    links = ["https://arxiv.org/abs/2401.01234", "https://arxiv.org/pdf/2401.01234v1.pdf", "https://arxiv.org/html/2401.01234", BLOB + "main/a.md", "https://raw.githubusercontent.com/ann/tool/refs/heads/main/a.md"]
    assert load(net, links, "--dry-run")["new_links"] == 2
    assert load(net, links)["new_links"] == 2 and net.sql("SELECT count(*) FROM job") == [(2,)]
    r = net("work")
    assert (r["stored"], r["failed"], r["waiting"]) == (2, 0, 0) and sorted(asked(net)) == ["arxiv.org/pdf/2401.01234", RAW + "main/a.md"]
    texts = [{"contract": "SourceItem/1", "origin": "demo", "kind": "pdf", "captured_at": "2026-12-20T00:00:00Z", "url": f"https://arxiv.org/abs/2402.00001{v}", "text": f"Text of {v}"} for v in ("v1", "v2")]
    assert net("import", net.file("p.jsonl", "\n".join(map(json.dumps, texts))))["skipped"] == {}
    assert net.sql("SELECT seq, subject_version FROM revision JOIN document USING(doc_id) WHERE canonical_url LIKE '%2402.00001' ORDER BY seq") == [(1, "v1"), (2, "v2")]


def test_old_links_to_one_paper_are_joined(net):
    paper(net, "2401.01234", {"v1": ONE})
    links = [f"https://arxiv.org/{x}" for x in ("pdf/2401.01234", "abs/2401.01234", "abs/2401.01234v1")]
    lines = [{"contract": "SourceItem/1", "origin": "demo", "platform_id": "p1", "captured_at": "2026-12-20T00:00:00Z", "text": "Read", "links": [{"url": u, "relation": "links_to"} for u in links]}]
    net("import", net.file("i.jsonl", json.dumps(lines[0])), env={"TEST_OLD_RULES": "1"})
    assert net.sql("SELECT count(*) FROM job WHERE status='pending'") == [(3,)]
    r = net("work")
    assert (r["stored"], r["failed"], r["waiting"], len(asked(net))) == (1, 0, 0, 1)
    assert net.sql("SELECT count(DISTINCT COALESCE(merged_into, doc_id)) FROM document_link JOIN document ON doc_id=to_doc") == [(1,)] and net("doctor")["findings"] == []


def test_a_saved_file_belongs_to_its_paper(net):
    paper(net, "2401.01234", {"v1": ONE})
    a = ingest(net, "https://arxiv.org/abs/2401.01234")
    mine = net.file("p.pdf", pdf([[(20, "A Study of Waiting"), (10, TWO)]]))
    r = ingest(net, mine, "--url", "https://arxiv.org/pdf/2401.01234v2.pdf")
    assert (r["rev_id"], r["subject_version"]) == (a["doc_id"] + ".r2", "v2")


# ---- equal text

def test_e2e_32_equal_text_at_two_addresses(web, site):
    a, b = site.add("/a", ARTICLE), site.add("/b", ARTICLE.replace("Menu entry", "Another menu"))
    first = ingest(web, a)
    assert first["same_text_as"] == []
    r = ingest(web, b)
    assert r["status"] == "new_document" and r["doc_id"] != first["doc_id"] and r["same_text_as"] == [{"doc_id": first["doc_id"], "url": a}]
    q = "SELECT target, detail, status FROM finding WHERE rule='possible_duplicate'"
    assert web.sql(q) == [(r["doc_id"], "The same text as " + first["doc_id"], "open")]
    assert re.search(f"SAME TEXT: {first['doc_id']} has the same text. Both are kept.* │ {re.escape(a)}\n", people(web, "ingest", b))
    assert ingest(web, a)["same_text_as"] == [{"doc_id": r["doc_id"], "url": b}] and len(web.sql(q)) == 1  # one entry for a pair
    site.add("/a", ARTICLE.replace("five", "nine"))
    assert ingest(web, a)["same_text_as"] == [] and web.sql(q)[0][2] == "fixed"
    site.add("/b", ARTICLE.replace("five", "nine"))
    out = people(web, "refresh", r["doc_id"])
    assert f"SAME TEXT: {r['doc_id']} and {first['doc_id']}" in out and web.sql(q)[0][2] == "open" and web.sql("SELECT count(*) FROM document") == [(2,)]


def test_equal_text_in_work_and_import(web, site):
    load(web, [site.add("/a", ARTICLE), site.add("/b", ARTICLE)])
    r = web("work")
    jsonschema.validate(r, {"$ref": "#/$defs/WorkResult", **SCHEMA})
    assert r["stored"] == 2 and len(r["same_text"]) == 1 and set(r["same_text"][0]) == {"doc_id", "same_as"}
    items = [{"contract": "SourceItem/1", "origin": "demo", "captured_at": "2026-12-20T00:00:00Z", "text": "Equal words", **x} for x in
             ({"url": "https://e.org/1"}, {"url": "https://e.org/2"}, {"platform_id": "1"}, {"platform_id": "2"})]
    source = web.file("s.jsonl", "\n".join(map(json.dumps, items)))
    r = web("import", source)
    jsonschema.validate(r, {"$ref": "#/$defs/ImportResult", **SCHEMA})
    assert r["new_document"] == 4 and len(r["same_text"]) == 1  # two people can write the same post
    assert web("import", source)["same_text"] == []  # nothing new


def test_a_private_address_is_not_shown(web, site):
    a = ingest(web, site.add("/a", ARTICLE), "--sensitivity", "private")
    assert ingest(web, site.add("/b", ARTICLE))["same_text_as"] == [{"doc_id": a["doc_id"], "url": None}]
