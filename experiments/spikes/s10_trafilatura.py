"""S10 (BL-00): does the uv Python load sqlite-vec, and which converter keeps code lines, headings and tables of web pages?
Fetches five public pages, one request each. A code line counts as kept if one output line equals it without whitespace and quote marks.
Usage: uv run --no-project --python 3.13 --with trafilatura,markdownify,sqlite-vec,beautifulsoup4 python s10_trafilatura.py"""
import json, pathlib, platform, re, sqlite3, time, urllib.request as u, sqlite_vec, trafilatura, markdownify
from bs4 import BeautifulSoup
PAGES = ["https://docs.python.org/3/library/sqlite3.html", "https://www.python-httpx.org/advanced/timeouts/", "https://sqlite.org/wal.html",
 "https://git-scm.com/docs/git-worktree", "https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/ETag"]
class Conv(markdownify.MarkdownConverter):            # code is copied, never converted
    def convert_pre(self, el, text, *a, **k):
        t, f = el.get_text().strip("\n"), "```"
        while f in t: f += "`"
        return f"\n\n{f}\n{t}\n{f}\n\n"
sq = lambda s: re.sub(r"\s+", "", s); ws = lambda s: " ".join(s.split())
plain = lambda md: ws(re.sub(r"[`*]|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", md))
c = sqlite3.connect(":memory:"); c.enable_load_extension(True); sqlite_vec.load(c)
out = {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version, "sqlite_vec": c.execute("select vec_version()").fetchone()[0], "trafilatura": trafilatura.__version__, "pages": []}
for url in PAGES:
    html = u.urlopen(u.Request(url, headers={"User-Agent": "brain-spike/0.1"}), timeout=30).read().decode("utf-8", "replace")
    s = BeautifulSoup(html, "html.parser"); m = s.find("main") or s.find(attrs={"role": "main"}) or s.find("article") or s.body
    for t in m(["script", "style", "nav", "noscript"]): t.decompose()
    code = [l for p in m.find_all("pre") for l in p.get_text().splitlines() if l.strip()]
    heads = [ws(h.get_text()).rstrip("¶#").strip() for h in m.find_all(["h1", "h2", "h3"])]
    cells = [x for t in m.find_all("table") for x in (ws(d.get_text()) for d in t.find_all(["td", "th"])) if x]
    row = {"url": url, "code_lines": len(code), "headings": len(heads), "table_cells": len(cells)}
    for name, md in (("trafilatura", trafilatura.extract(html, output_format="markdown", include_tables=True, include_formatting=True) or ""),
                     ("markdownify", Conv(heading_style="ATX", escape_misc=False, escape_underscores=False, escape_asterisks=False).convert_soup(m))):
        have = {sq(l) for l in md.splitlines()} | {sq(l.lstrip("> ")) for l in md.splitlines()}; hs = " ".join(plain(l) for l in md.splitlines() if l.startswith("#")); text = plain(md)
        row[name] = {"code_kept": sum(sq(l) in have for l in code), "headings_kept": sum(h in hs for h in heads), "cells_kept": sum(x in text for x in cells)}
    out["pages"].append(row); time.sleep(1)
print(json.dumps(out, indent=1)); pathlib.Path(__file__).with_name("results").joinpath("s10.json").write_text(json.dumps(out, indent=1))
