"""HTML to Markdown. `convert` runs this in a limited process."""
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from markdownify import MarkdownConverter

from ..core.markdown import fences

DROP = ["script", "style", "nav", "noscript", "template", "svg", "button", "iframe", "object", "embed", "form", "dialog"]


HEADINGS = [f"h{n}" for n in range(1, 7)]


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


def release_labels(soup) -> bool:
    """Some changelogs (Mintlify) show the version of each release in a button. It is the heading of that release, so the headings inside go below it."""
    labels = [b for b in soup.select('button[data-component-part="update-label"]') if words(b)]
    for b in labels:
        inside = block.find_all(HEADINGS) if (block := b.find_parent(class_="update")) else []
        down = max(0, 3 - min((int(h.name[1]) for h in inside), default=3))
        for h in inside:
            h.name = f"h{min(6, int(h.name[1]) + down)}"
        b.name, b.attrs = "h2", {}
    return bool(labels)


def find_links(soup, base: str) -> list[list]:
    """[address, section, words, in a menu, closed for robots] for each link, in the order of the page. The section is the headings above the
    link, without the title of the page. A link inside a heading belongs to the section around it. A menu has only the headings that are in it."""
    closed = lambda text: bool(re.search(r"\b(nofollow|none)\b", " ".join(text) if isinstance(text, list) else text or "", re.I))
    whole = any(closed(t.get("content")) for t in soup.find_all("meta", attrs={"name": re.compile("^robots$", re.I)}))
    menu = lambda t: t.find_parent(lambda p: p.name in ("nav", "aside", "footer") or p.get("role") == "navigation" or p.name == "header" and not p.find_parent(["main", "article", "section"]))
    found, places = [], {}
    for t in soup.find_all([*HEADINGS, "a", "iframe"]):
        place = menu(t)
        above = places.get(id(place), [])
        if t.name in HEADINGS:
            level = int(t.name[1])
            places[id(place)] = [x for x in above if x[0] < level] + [(level, words(t)[:100])]
        elif (target := t.get("href" if t.name == "a" else "src")) and len(target) < 2000 and len(found) < 5000:
            own = t.find_parent(HEADINGS)
            section = " > ".join(text for level, text in above if level > 1 and text and not (own and level >= int(own.name[1])))
            picture = t.find("img", alt=True)
            label = words(t) or t.get("aria-label") or t.get("title") or picture and picture["alt"] or ""
            try:
                address = urljoin(base, target.strip())
            except ValueError:
                continue
            found.append([address, section, " ".join(label.split())[:150], place is not None, whole or closed(t.get("rel"))])
    return found


def extract(data: bytes, base: str, charset: str | None, links: bool = False) -> dict:
    soup = BeautifulSoup(data, "html.parser", from_encoding=charset or None)
    meta = lambda *names: next((t["content"].strip() for n in names for t in soup.find_all("meta", attrs={"content": True}) if n in (t.get("name"), t.get("property")) and t["content"].strip()), None)
    title = meta("og:title") or (words(soup.title) if soup.title else None)
    password = soup.find("input", attrs={"type": "password"}) is not None
    shell = any("javascript" in words(n).lower() for n in soup.find_all("noscript")) or any(
        (e := soup.find(id=i)) and not words(e) for i in ("root", "app", "__next", "__nuxt"))
    if tag := soup.find("base", href=True):
        base = urljoin(base, tag["href"])
    around = {"links": find_links(soup, base)} if links else {}  # before the menus are removed
    labels = release_labels(soup)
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
    return {**around, "gate": gate, "extractor": "html@2" if labels else "html@1", "title": title, "author": meta("author"), "published_at": meta("article:published_time", "date"),
            "body": squeeze(Converter().convert_soup(main))}
