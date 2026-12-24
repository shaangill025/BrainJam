"""HTML to Markdown. `convert` runs this in a limited process."""
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from markdownify import MarkdownConverter

from ..core.markdown import fences

DROP = ["script", "style", "nav", "noscript", "template", "svg", "button", "iframe", "object", "embed", "form", "dialog"]


def words(node) -> str:
    return " ".join(node.get_text(" ").split())


class Converter(MarkdownConverter):
    class Options(MarkdownConverter.DefaultOptions):
        heading_style = "ATX"
        bullets = "-"
        escape_misc = escape_underscores = escape_asterisks = False

    def convert_pre(self, el, text, *args, **kwargs):
        """Code is copied, never converted (S10)."""
        code, fence = el.get_text().strip("\n"), "```"
        while fence in code:
            fence += "`"
        found = re.search(r"\b(?:language|lang|highlight)-(?!source\b)([\w+#-]+)", " ".join(c for e in (el, el.parent, el.find("code")) if e for c in e.get("class") or []))
        return f"\n\n{fence}{found.group(1) if found else ''}\n{code}\n{fence}\n\n"

    def escape(self, text, *args, **kwargs):
        """Text such as <T> must stay text and not become a tag."""
        return re.sub(r"<(?=[A-Za-z/!])", "&lt;", super().escape(text, *args, **kwargs))


def squeeze(text: str) -> str:
    """At most one empty line between paragraphs. Code keeps its empty lines."""
    out = []
    for line, code in fences(text):
        if code or line.strip() or out and out[-1].strip():
            out.append(line)
    return "\n".join(out)


def extract(data: bytes, base: str, charset: str | None) -> dict:
    soup = BeautifulSoup(data, "html.parser", from_encoding=charset or None)
    meta = lambda *names: next((t["content"].strip() for n in names for t in soup.find_all("meta", attrs={"content": True}) if n in (t.get("name"), t.get("property")) and t["content"].strip()), None)
    title = meta("og:title") or (words(soup.title) if soup.title else None)
    password = soup.find("input", attrs={"type": "password"}) is not None
    shell = any("javascript" in words(n).lower() for n in soup.find_all("noscript")) or any(
        (e := soup.find(id=i)) and not words(e) for i in ("root", "app", "__next", "__nuxt"))
    if tag := soup.find("base", href=True):
        base = urljoin(base, tag["href"])
    for t in soup.find_all(DROP):
        t.decompose()
    articles = soup.find_all("article")
    body = soup.body or soup
    main = soup.find("main") or soup.find(attrs={"role": "main"}) or (articles[0] if len(articles) == 1 else None)
    if main is None or len(words(main)) < 200 < len(words(body)) // 4:
        main = body
        for t in main.find_all(["header", "footer"]):
            if not t.find_parent(["article", "section"]):
                t.decompose()
    for a in main.select("a.headerlink, a.anchor, a[aria-hidden=true], [hidden]"):
        a.decompose()
    for tag, key in (("a", "href"), ("img", "src")):
        for t in main.find_all(tag, attrs={key: True}):
            t[key] = urljoin(base, t[key].strip()).replace(" ", "%20").replace("(", "%28").replace(")", "%29")
    text = words(main)
    gate = "auth_gated" if password and len(text) < 1500 else "needs_js" if len(text) < 200 and shell else None if text else "failed"
    if not title and (h := main.find("h1")):
        title = words(h)
    return {"gate": gate, "title": title, "author": meta("author"), "published_at": meta("article:published_time", "date"),
            "body": squeeze(Converter().convert_soup(main))}
