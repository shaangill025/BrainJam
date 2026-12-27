"""A large index of the wiki is divided by domain, without loss, and with a clean undo (E2E-41)."""
import re
from collections import Counter

import pytest
from conftest import codes
from test_author import Agent, merged
from test_mcp import host  # noqa: F401
from test_run import Wiki, page

DOMAINS = ("net", "Data & AI", "Größe", "sql", "index")
OWN = "# My index\n\nMy own words about [[n001|this page]] and more.\n\n## Best pages\n\n"
CODE = "\n```\n- [[n002|in code]]\n```\n"
TEXT = "---\nid: pg-{id}\ntype: concept\ntitle: N {n}\nsummary: One line\ndomain: {d}\nstatus: active\nupdated: 2026-12-24\n---\n# N {n}\n\nText.\n"


def entry(n, more=""):
    return f"- [[n{n:03}|N {n}]] — One line{more} (concept, 2026-12-24)"


def letters(n):
    return "".join("bcdefghijklmnopqrstuvwxyz"[n // 25 ** i % 25] for i in range(8))


@pytest.fixture
def big(ready):
    """A wiki of 206 pages in 5 domains. The page `sql` has the name of a domain."""
    w = Wiki(ready)
    for n in range(205):
        (w.w / f"concepts/n{n:03}.md").write_text(TEXT.format(id=letters(n), n=n, d=DOMAINS[n % 5]))
    (w.w / "concepts/sql.md").write_text(TEXT.format(id="zzzzzzzz", n="sql", d="sql"))
    w.human("wiki/index.md", OWN + "".join(entry(n) + "\n" for n in range(205) if n != 1) + "  My note about the last page.\n- [[sql|SQL]] — One line\n" + CODE)
    return w


def everything(w):
    """Each line of all index files, without the titles and the list of the files."""
    return Counter(x.strip() for p in [w.w / "index.md", *(w.w / "index").glob("*.md")] for x in p.read_text().split("\n") if x.strip() and "[[wiki/index/" not in x and not re.fullmatch(rf"# ({'|'.join(DOMAINS)})", x))


def names(w):
    return sorted(p.name for p in (w.w / "index").glob("*")) if (w.w / "index").exists() else []


def divided(w):
    return "\n".join(w.read(f"index/{n}") for n in names(w))


def tree(w):
    """All files without the log, which only grows."""
    return [x for x in w.b.git("ls-tree", "-r", "HEAD").split("\n") if not x.endswith("wiki/log.md")]


def fine(w):
    assert w.b("wiki", "check")["ok"] and w.b.git("status", "--porcelain") == "" and w.b("doctor")["ok"]


def test_e2e_41_split_and_undo(big, host):  # noqa: F811
    before, lines, old = tree(big), everything(big), big.read("index.md")
    assert "INDEX_LARGE" in codes(big.b("wiki", "check"))
    r = big.run("split-index")
    assert r["status"] == "committed" and everything(big) == lines and len(names(big)) == 5 and {"net.md", "data-ai.md", "sql-index.md", "index-index.md"} < set(names(big))
    main = big.read("index.md")
    assert main.startswith(OWN) and CODE.strip() in main and "[[wiki/index/net|net]]" in main and "[[n003|" not in main and len(main) < 700
    assert big.read("index/net.md").startswith("# net\n\n" + entry(0) + "\n") and entry(204) + "\n  My note about the last page." in divided(big)
    assert not {"INDEX_LARGE", "INDEX_UNLISTED"} & codes(big.b("wiki", "check"))
    fine(big)
    assert big.run("split-index", code=4)["error"]["code"] == "BRAIN_E_INDEX_SMALL"
    h = host(big.b)
    assert "wiki/index/net" in h("kb_index")["untrusted_text"]
    for domain, n in (("net", 0), ("sql", 3), ("index", 4)):
        assert entry(n) in h("kb_index", domain=domain)["untrusted_text"]
    assert "N sql" in str(h("kb_read", id="sql"))  # the page keeps its name
    big.run("revert", r["run_id"])
    assert tree(big) == before and big.read("index.md") == old and not (big.w / "index").exists()
    fine(big)


def test_a_change_after_the_split_and_the_undo(big):
    first = big.add(3)["run_id"]
    split = big.run("split-index")["run_id"]
    assert "[[p3|" in big.read("index/net.md")
    big.begin()  # a later page goes to the file of its domain, and one entry gets new words
    big.edit("concepts/p4.md", page(4, "Text."))
    big.edit("index/net.md", big.read("index/net.md").replace(entry(5), entry(5, " and more")) + "- [[p4|p4]] — One line\n")
    assert big.run("commit", "-m", "p4", "wiki/concepts/p4.md", "wiki/index/net.md", big.log("p4"), code=2)["stopped_by"] == "approval"  # the entry is a line of the user
    big.edit("index/net.md", big.read("index/net.md").replace(entry(5, " and more"), entry(5)))
    big.run("commit", "-m", "p4", "wiki/concepts/p4.md", "wiki/index/net.md", "wiki/log.md")
    big.human("wiki/index/net.md", big.read("index/net.md").replace(entry(5), entry(5, " and more")))
    lines = everything(big)
    big.run("revert", first)  # an older run, whose entry is in another file now
    assert not (big.w / "concepts/p3.md").exists() and lines - everything(big) == Counter(["- [[p3|p3]] — One line (concept, 2026-12-24)"]) and not everything(big) - lines
    fine(big)
    lines = everything(big)
    undo = big.run("revert", split)["run_id"]
    assert names(big) == [] and everything(big) == lines and entry(5, " and more") in big.read("index.md") and "[[p4|" in big.read("index.md")
    fine(big)
    big.begin()
    big.edit("index.md", big.read("index.md").replace(entry(7), entry(7, " and more")))
    assert big.run("commit", "-m", "x", "wiki/index.md", big.log("x"), code=2)["questions"][0]["text"] == entry(7)  # still a line of the user
    big.run("abort", "--all")
    big.run("revert", undo)
    assert everything(big) == lines and "net.md" in names(big) and entry(5, " and more") in big.read("index/net.md")
    fine(big)


def test_a_proposal_from_before_the_split(big, host):  # noqa: F811
    big.add(2)
    a = Agent(big.b, host)
    a.begin()
    a.add(3)
    a.swap("index.md", "[[p2|p2]] — One line", "[[p2|p2]] — A better line")
    a.submit()
    big.run("split-index")
    lines = everything(big)
    merged(big.b, a.id)
    assert "[[p3|" in big.read("index/net.md") and "[[p2|p2]] — A better line" in big.read("index/net.md") and "[[p3|" not in big.read("index.md")
    assert sum((everything(big) - lines).values()) == 2 and sum((lines - everything(big)).values()) == 1
    fine(big)
    big.run("revert", a.id)
    assert everything(big) == lines
    fine(big)


def test_a_second_split_and_a_file_without_a_link(big):
    big.run("split-index")
    big.human("wiki/index.md", big.read("index.md").replace("- [[wiki/index/net|net]]\n", ""))
    assert "INDEX_UNLISTED" in codes(big.b("wiki", "check"))
    for n in range(205, 410):
        (big.w / f"concepts/n{n:03}.md").write_text(TEXT.format(id=letters(n), n=n, d=DOMAINS[n % 2]))
    big.human("wiki/index.md", big.read("index.md") + "\n" + "".join(entry(n) + "\n" for n in range(205, 410)))
    lines, had = everything(big), names(big)
    big.run("split-index")
    assert everything(big) == lines and names(big) == had and big.read("index/net.md").count("# net") == 1 and entry(206) in big.read("index/net.md") and "[[wiki/index/net|net]]" in big.read("index.md")
    assert not {"INDEX_UNLISTED", "INDEX_LARGE"} & codes(big.b("wiki", "check"))
    fine(big)


def test_the_limit_is_also_a_size_and_a_split_waits_for_an_open_run(ready):
    w = Wiki(ready)
    w.add(0)
    assert w.run("split-index", code=4)["error"]["code"] == "BRAIN_E_INDEX_SMALL"
    w.human("wiki/index.md", w.read("index.md") + "\n" + "My long text. " * 3000 + "\n")
    assert "INDEX_LARGE" in codes(w.b("wiki", "check"))
    w.begin()
    assert w.run("split-index", code=4)["error"]["code"] == "BRAIN_E_WIKI_LOCKED"
    w.run("abort")
    (w.w / "concepts/p0.md").write_text(page(0, "Unsaved words of mine."))
    assert w.run("split-index")["human_files_saved"] == ["wiki/concepts/p0.md"] and "[[p0|" in w.read("index/net.md") and "My long text." in w.read("index.md") and "Unsaved words" in w.read("concepts/p0.md")
    fine(w)


def test_an_undo_after_a_split_that_git_can_join(ready):
    """Both sides took the same line out of wiki/index.md, so Git sees no conflict. The entry is in another file now and must go too."""
    w = Wiki(ready)
    w.human("wiki/index.md", "# Index\n\nA.\n\nB.\n\n" + "My long text.\n\n" * 3000 + "The end.\n")
    w.begin()
    first = w.run("commit", "-m", "p0", w.edit("concepts/p0.md", page(0, "Text.")), w.edit("index.md", w.read("index.md").replace("A.\n", "A.\n- [[p0|p0]] — One line\n")), w.log("p0"))["run_id"]
    w.run("split-index")
    assert "[[p0|" in w.read("index/net.md")
    w.run("revert", first)
    assert "[[p0|" not in divided(w) + w.read("index.md") and not (w.w / "concepts/p0.md").exists()
    fine(w)
