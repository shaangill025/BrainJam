"""Import one part of a site, or a course. A crawl is a row in `collection`: its scope and every address that its pages named, in `scope_json`.
`brain crawl` registers the first page. `brain work` downloads it, and each downloaded page adds the pages that it links to. The dry run uses the
same rules, but it keeps everything in memory. No page is requested that is outside the site and path that the user named."""
import json
import re
import signal
import time
from collections import Counter
from urllib.parse import parse_qs, unquote, urlsplit

from ..core import db, forgotten
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import now
from ..core.revisions import sha
from .address import rule
from .batch import link_document
from .fetch import Fetcher, Refused
from .schedule import fetchable
from .store import find_document
from .text import canonical_url
from .useful import VIDEO, video
from .web import look

LIMITS = {"depth": 5, "max_pages": 200, "max_mb": 500}
LARGEST = {"depth": 50, "max_pages": 5000, "max_mb": 100_000}
ADDRESSES = 10_000  # in one crawl, with the ones that are left out
SHOWN = 1000
HASH, REMOVED = "sha256:", "(removed)"  # the first page of a crawl, if the user removed it
WHY = ("depth", "max_pages", "max_mb", "robots", "removed", "nofollow", "query", "file_type", "outside")  # the first ones are the most useful to know
FOLDER_FILE = re.compile(r"\.(?:x?html?|shtml|php\d?|aspx?|jsp|cfm|md|txt|pdf)$", re.I)
NOT_TEXT = re.compile(r"\.(?:png|jpe?g|gif|svg|webp|ico|bmp|tiff?|mp[34]|m4[av]|mov|avi|webm|mkv|wav|ogg|zip|t?gz|tar|bz2|xz|7z|rar|whl|jar|exe|dmg|pkg|deb|rpm|iso|css|js|mjs|woff2?|ttf|eot|pptx?|docx?|xlsx?|epub)$", re.I)
NO_LINKS = re.compile(r"\.(?:pdf|txt|md|csv|json|xml|py|ipynb|c|h|java|tex|ps)$", re.I)


def is_crawl(job: dict) -> bool:
    return job["input_key"].startswith("crawl_")


def crawl(cfg: Config, seed: str, *, course: bool = False, prefix: str | None = None, also: list[str] | None = None, queries: bool = False, depth=None, max_pages=None, max_mb=None,
          sensitivity: str | None = None, dry_run: bool = False, max_minutes: float = 30, private: bool = False, progress=lambda text: None) -> tuple[dict, int]:
    """Register a crawl, or change its limits, or show how far it is. Only the dry run uses the network. `seed` can also be the ID of a crawl."""
    if by_id := re.fullmatch(r"crawl_[0-9a-f]{12}", seed):
        seed = _first_page(cfg, seed)
        if seed.startswith(HASH):  # the user removed the first page; the other pages go on without it
            if dry_run or prefix or course:
                raise BrainError("SOURCE_FORGOTTEN", "The user removed the first page of this crawl", "Only the limits, --also and --queries can change", 4)
    else:
        seed = canonical_url(seed)
    if not by_id and (video(seed) or rule(seed) or urlsplit(seed).hostname == "x.com"):
        raise BrainError("NOT_A_SITE", "This address is one paper, file, video or post, not a part of a site", "Use: brain ingest")
    for name, value in (("depth", depth), ("max_pages", max_pages), ("max_mb", max_mb)):
        if value is not None and not (name != "depth") <= value <= LARGEST[name]:
            raise BrainError("USAGE", f"--{name.replace('_', '-')} must be from {int(name != 'depth')} to {LARGEST[name]}")
    c, key = db.open_state(cfg.state), by_id[0] if by_id else f"crawl_{sha(seed)[:12]}"
    try:
        with db.transaction(c):
            row = c.execute("SELECT scope_json FROM collection WHERE collection_id=?", (key,)).fetchone()
            s = json.loads(row[0]) if row else {"connector": "site", "host": _host(seed), "prefix": _folder(seed), "also": [], "queries": False, "sensitivity": "public", **LIMITS, "known": {seed: {"from": None, "at": 0}}}
            if row and sensitivity not in (None, s["sensitivity"]):
                raise BrainError("SENSITIVITY_DIFFERS", f"This crawl was started as {s['sensitivity']}", exit_code=4)
            given = {"connector": "course" if course else None, "prefix": prefix and _prefix(seed, prefix), "also": also and [_place(a) for a in also], "queries": queries or None,
                     "depth": depth, "max_pages": max_pages, "max_mb": max_mb, "sensitivity": sensitivity}
            s |= {k: v for k, v in given.items() if v is not None}
            if not seed.startswith(HASH) and not _inside(seed, _main(s)):
                raise BrainError("USAGE", "The first page must be inside --prefix")
            old = find_document(c, [seed]) if not seed.startswith(HASH) else None
            forgotten.refuse(c, old)
            if not seed.startswith(HASH) and forgotten.alias(seed) in s["known"]:  # the user wants it again
                _back(s["known"], seed)
            if old and (d := c.execute("SELECT * FROM document WHERE doc_id=?", (old,)).fetchone())["kind"] and not fetchable(d):
                raise BrainError("NOT_REFRESHABLE", "You saved or imported this page yourself, so brain does not fetch it", "Start with another page of the same part of the site")
            if not dry_run:
                c.execute("INSERT INTO collection VALUES(?,?,?,?,?) ON CONFLICT(collection_id) DO UPDATE SET title=excluded.title, seed_url=excluded.seed_url", (key, REMOVED if seed.startswith(HASH) else seed, seed, "{}", now()))
                _sync(c, key, seed, s, changed=True)
        if dry_run:
            s["known"] = {seed: {"from": None, "at": 0}}
            stopped, results, refuse = _look(cfg, c, seed, s, max_minutes, progress)
            r = _report(c, key, seed, s, private, results, refuse) | {"stopped_by": stopped}
            return r, 3 if results.get(seed) else 0
        return _report(c, key, seed, s, private), 0
    finally:
        c.close()


def crawls(cfg: Config) -> tuple[dict, int]:
    c = db.open_state(cfg.state)
    try:
        rows = c.execute("SELECT collection_id, seed_url, scope_json FROM collection WHERE collection_id GLOB 'crawl_*' ORDER BY created_at, rowid").fetchall()
        found = [_report(c, r[0], r[1], json.loads(r[2]), False) for r in rows]
    finally:
        c.close()
    keep = ("crawl_id", "connector", "seed", "counts", "reached")
    return {"contract": "CrawlList/1", "crawls": [{k: r[k] for k in keep} for r in found]}, 0


# ---- scope

def _folder(seed: str) -> str:
    """The path that the user named. /guide/ and /guide are the same part; /guide/intro.html is a page in /guide/."""
    path = unquote(urlsplit(seed).path)
    return path.rsplit("/", 1)[0] + "/" if FOLDER_FILE.search(path) else path.rstrip("/") + "/"


def _prefix(seed: str, prefix: str) -> str:
    if "://" in prefix:
        if _host(prefix := canonical_url(prefix)) != _host(seed):
            raise BrainError("USAGE", "--prefix is on another site than the first page")
        prefix = urlsplit(prefix).path
    return "/" + unquote(prefix).strip("/") + "/" if prefix.strip("/") else "/"


def _place(address: str) -> list[str]:
    return [_host(address := canonical_url(address)), _folder(address)]


def _main(s: dict) -> tuple[str, str]:
    return s["host"], s["prefix"]


def _host(url: str) -> str:
    """http and https of one site are the same."""
    u = urlsplit(url)
    return f"{u.hostname}:{u.port}" if u.port and u.port not in (80, 443) else u.hostname or ""


def _inside(url: str, place: tuple[str, str]) -> bool:
    try:
        host, path = _host(url), urlsplit(url).path
    except ValueError:
        return False
    plain = unquote(path)
    deep = unquote(unquote(plain))  # a server can decode more than once, and go up with ".."
    if host != place[0] or "\\" in deep or {".", ".."} & set(deep.split("/")):
        return False
    return (plain.rstrip("/") + "/").startswith(place[1])


def _permitted(s: dict, url: str) -> bool:
    return any(_inside(url, place) for place in [_main(s), *s["also"]])


def _video(url: str) -> str | None:
    """The one address of a YouTube video or list. Other pages of YouTube, such as a channel, are not a part of a course."""
    try:
        u = urlsplit(url)
        if not VIDEO.search((u.hostname or "").lower()):
            return None
        q = parse_qs(u.query)
    except ValueError:
        return None
    first, _, rest = u.path.strip("/").partition("/")
    name = q.get("v", [""])[0] if first == "watch" else rest if first in ("embed", "shorts", "live") else first
    if (first == "playlist" or name == "videoseries") and re.fullmatch(r"[\w-]{10,60}", group := q.get("list", [""])[0]):
        return f"https://www.youtube.com/playlist?list={group}"
    return f"https://www.youtube.com/watch?v={name}" if re.fullmatch(r"[\w-]{11}", name) and name != "videoseries" else None


# ---- which pages belong to the crawl, and their order

def _paths(known: dict) -> dict[str, tuple]:
    """The place of each page: the number of its link on the page before it, and so on up to the first page. The length is the depth."""
    paths = {}
    for url in known:
        chain = []
        while url not in paths and known[url]["from"] is not None:
            chain.append(url)
            url = known[url]["from"]
        path = paths.setdefault(url, ())
        for u in reversed(chain):
            path = paths[u] = (*path, known[u]["at"])
    return paths


def _section(known: dict, url: str) -> str | None:
    """The headings above the link, and before them the headings above the link to the page that has it."""
    parts = []
    while url:
        parts += [known[url].get("section")]
        url = known[url]["from"]
    return " > ".join(dict.fromkeys(p for p in reversed(parts) if p))[:300] or None


def _plan(s: dict, keep: set, refuse) -> tuple[list[str], dict[str, str]]:
    """(the pages in their order, {address that is left out: reason}). Near pages get the free places first. Pages in `keep` have theirs already.
    `refuse(url)` gives a reason that needs the database or robots.txt."""
    known, paths = s["known"], _paths(s["known"])
    room = s["max_pages"] - len(keep)
    full = sum(k.get("size", 0) for k in known.values()) >= s["max_mb"] * 1_000_000
    chosen, out = list(keep), {}
    for url in sorted(known, key=lambda u: (len(paths[u]), paths[u])):
        k = known[url]
        if url in keep or "is" in k:
            continue
        if "gone" in k:
            out[url] = "removed"
            continue
        film = s["connector"] == "course" and _video(url)
        why = ("outside" if not film and not _permitted(s, url) else "nofollow" if k.get("nofollow") else "query" if urlsplit(url).query and not s["queries"] and not film and k["from"]
               else "file_type" if NOT_TEXT.search(urlsplit(url).path) else refuse(url) or ("depth" if len(paths[url]) > s["depth"] else "max_mb" if full else "max_pages" if room < 1 else None))
        if why:
            out[url] = why
        else:
            room -= 1
            chosen.append(url)
    return sorted(chosen, key=paths.get), out


def _add_links(c, s: dict, page: str, links: list) -> None:
    """A shorter way to a page wins, so the order does not depend on which page was downloaded first. Of a page that the user removed, only the
    hash of its address and its place are written."""
    known = s["known"]
    if not _inside(page, _main(s)):
        return  # `also` permits files of another site, not a crawl of it
    paths = _paths(known)
    here = paths[page]
    if s["connector"] == "course":
        links = sorted(links, key=lambda x: x[3])  # the content of the page has the order of the course, not the menu
    for at, (href, section, label, _, nofollow) in enumerate(links):
        try:
            url = _video(href) or canonical_url(href)
        except BrainError:
            continue
        new = {"from": page, "at": at, **{k: v for k, v in (("section", section), ("label", label)) if v}}
        if url not in known and _removed(c, url):
            url, new = forgotten.alias(url), {"from": page, "at": at, "gone": True}
        elif forgotten.alias(url) in known:
            _back(known, url)
            paths = _paths(known)
        old = known.get(url)
        if old is None:
            if len(known) >= ADDRESSES:
                s["more"] = True
                continue
            known[url] = new | ({"nofollow": True} if nofollow else {})
            paths[url] = (*here, at)
            continue
        if not nofollow:
            old.pop("nofollow", None)
        if old["from"] is not None and (len(here) + 1, (*here, at)) < (len(paths[url]), paths[url]):
            old.pop("section", None)
            old |= new
            paths[url] = (*here, at)
        elif old["from"] == page and label and "gone" not in old:
            old.setdefault("label", label)  # the first link was only a picture


def _removed(c, url: str) -> bool:
    return forgotten.blocked(forgotten.mark(c, find_document(c, [url]) or ""))


def _rename(known: dict, old: str, new: str) -> None:
    known[new] = known.pop(old)
    for k in known.values():
        for field in ("from", "is"):
            if k.get(field) == old:
                k[field] = new


def _back(known: dict, url: str) -> None:
    """The user took back a page that was removed."""
    _rename(known, forgotten.alias(url), url)
    known[url].pop("gone", None)


def _learned(c, s: dict, url: str, page, links: list) -> None:
    """Record what a downloaded page says. After a redirect, the final address is the page, and the first one is only another name for it."""
    known, final = s["known"], canonical_url(page.url)
    for address in (url, final):  # removed during the download, or known only now
        forgotten.refuse(c, find_document(c, [address]))
    if final != url:
        place, paths = {k: v for k, v in known[url].items() if k in ("from", "at", "section", "label")}, _paths(known)
        if final not in known or known[final]["from"] is not None and (len(paths[url]), paths[url]) < (len(paths[final]), paths[final]):
            known[final] = {k: v for k, v in known.get(final, {}).items() if k in ("doc", "size")} | place
        known[url]["is"] = final
    known[final].pop("is", None)
    known[final]["size"] = len(page.data)
    _add_links(c, s, final, links)


# ---- the real run: `work` calls this for each page

def options(cfg: Config, fetcher: Fetcher, job: dict) -> dict:
    """What `fetch_and_store` needs for a page of a crawl. Sets the address: the document can have another one from before."""
    c, key = db.open_state(cfg.state), job["input_key"]
    try:
        seed, s = _load(c, key)
        triage = c.execute("SELECT triage FROM document WHERE doc_id=?", (job["doc_id"],)).fetchone()[0]
    finally:
        c.close()
    url = job["url"] = next(u for u, k in s["known"].items() if k.get("doc") == job["doc_id"])

    def learn(page, links):
        """Before the page is stored: after a stop between the two, the page is downloaded again and says the same."""
        c = db.open_state(cfg.state)
        try:
            with db.transaction(c):
                seed, s = _load(c, key)
                _learned(c, s, url, page, links)
                _sync(c, key, seed, s, fetcher)
        finally:
            c.close()

    return {"permit": lambda u: _permitted(s, u), "learn": learn, "triage": {"synthesized": "queued", "skipped": "indexed"}.get(triage, triage)}


def _load(c, key: str) -> tuple[str, dict]:
    row = c.execute("SELECT seed_url, scope_json FROM collection WHERE collection_id=?", (key,)).fetchone()
    return row[0], json.loads(row[1])


def _refuse(c, s: dict, fetcher: Fetcher | None = None, ask: bool = False):
    def reason(url: str) -> str | None:
        if _removed(c, url):  # also if the removal was confirmed and is not complete
            return "removed"
        k = s["known"][url]
        if fetcher and not k.get("robots") and not _video(url) and not fetcher.permits(url, ask):
            k["robots"] = True
        return "robots" if k.get("robots") else None
    return reason


def _sync(c, key: str, seed: str, s: dict, fetcher: Fetcher | None = None, changed: bool = False) -> None:
    """Bring documents, jobs and members in line with the plan. A page that has its place keeps it, unless the user `changed` the scope or the size
    limit is reached. Then only the pages that were already requested stay."""
    known, jobs = s["known"], dict(c.execute("SELECT target_id, status FROM job WHERE stage='fetch' AND input_key=?", (key,)).fetchall())
    full = sum(k.get("size", 0) for k in known.values()) >= s["max_mb"] * 1_000_000
    have = [u for u, k in known.items() if "is" not in k and not forgotten.blocked(forgotten.mark(c, k.get("doc") or "")) and ("size" in k or "doc" in k and not ((changed or full) and jobs.get(k["doc"]) == "pending"))]
    chosen, _ = _plan(s, set(have), _refuse(c, s, fetcher))
    owner = {known[u]["doc"]: u for u in chosen if "doc" in known[u]}
    for url in sorted(chosen, key=lambda u: len(_path(known, u))):  # near pages are downloaded first
        k = known[url]
        if "doc" not in k:
            doc = link_document(c, url, s["sensitivity"], job=False)[0]
            if doc in owner:  # two addresses of one stored page
                k["is"] = owner[doc]
                continue
            k["doc"], owner[doc] = doc, url
            c.execute("UPDATE document SET canonical_url=?, origin='link', triage='indexed' WHERE doc_id=? AND origin='forgotten'", (url, doc))  # the user permitted it again
            d = c.execute("SELECT * FROM document WHERE doc_id=?", (doc,)).fetchone()
            if "size" not in k and (not d["kind"] or fetchable(d)):  # a page that the user saved stays as it is
                c.execute("INSERT INTO job(stage,target_id,input_key,updated_at) VALUES('fetch',?,?,?) ON CONFLICT DO NOTHING", (doc, key, now()))
        elif "size" in k and jobs.get(k["doc"]) == "pending":  # it came through another address
            c.execute("UPDATE job SET status='done', updated_at=? WHERE stage='fetch' AND target_id=? AND input_key=?", (now(), k["doc"], key))
    for url in [u for u, k in known.items() if "doc" in k and "is" not in k and u not in chosen]:
        doc = known[url].pop("doc")
        c.execute("DELETE FROM job WHERE stage='fetch' AND target_id=? AND input_key=?", (doc, key))
        c.execute("DELETE FROM collection_member WHERE collection_id=? AND doc_id=?", (key, doc))
        c.execute("""DELETE FROM document WHERE doc_id=?1 AND kind IS NULL AND origin='link' AND NOT EXISTS (SELECT 1 FROM document_link WHERE to_doc=?1) AND NOT EXISTS (SELECT 1 FROM job WHERE target_id=?1)
                     AND NOT EXISTS (SELECT 1 FROM document_alias WHERE doc_id=?1) AND NOT EXISTS (SELECT 1 FROM collection_member WHERE doc_id=?1) AND NOT EXISTS (SELECT 1 FROM document WHERE merged_into=?1)
                     AND NOT EXISTS (SELECT 1 FROM meta WHERE key='forgotten:'||?1)""", (doc,))
    c.executemany("""INSERT INTO collection_member VALUES(?,?,?,?) ON CONFLICT(collection_id,doc_id) DO UPDATE SET position=excluded.position, section=excluded.section""",
                  [(key, known[u]["doc"], i, _section(known, u)) for i, u in enumerate((u for u in chosen if "is" not in known[u]), 1)])
    c.execute("UPDATE collection SET scope_json=? WHERE collection_id=?", (json.dumps(s, ensure_ascii=False), key))


def _path(known: dict, url: str) -> list[int]:
    path = []
    while known[url]["from"] is not None:
        path.append(known[url]["at"])
        url = known[url]["from"]
    return path


# ---- `brain forget`

def mentions(c, docs: list[str], addresses: list[str]) -> list[dict]:
    """The crawls whose record names one of these. `whole`: no other page is left, so the record goes too."""
    out = []
    for key, seed, scope in c.execute("SELECT collection_id, seed_url, scope_json FROM collection WHERE collection_id GLOB 'crawl_*' ORDER BY created_at, rowid").fetchall():
        known = json.loads(scope)["known"]
        if names := _names_of(known, docs, addresses):
            out.append({"crawl_id": key, "first_page": seed in names, "whole": not any("doc" in k for u, k in known.items() if u not in names)})
    return out


def _names_of(known: dict, docs: list[str], addresses: list[str]) -> set[str]:
    names = {u for u, k in known.items() if u in addresses or k.get("doc") in docs}
    return names | {u for u, k in known.items() if k.get("is") in names}


def forget(c, docs: list[str], addresses: list[str]) -> None:
    """Remove a page from the records, inside the caller's transaction. Its place stays with the hash of the address, so the pages below it keep their
    order, and a later link to it is known. The words of its links and its headings go too, and the addresses outside the scope that it named."""
    for x in mentions(c, docs, addresses):
        key = x["crawl_id"]
        if x["whole"]:
            c.execute("DELETE FROM collection_member WHERE collection_id=?", (key,))
            c.execute("DELETE FROM collection WHERE collection_id=?", (key,))
            continue
        seed, s = _load(c, key)
        known = s["known"]
        names = _names_of(known, docs, addresses)
        for url in [u for u, k in known.items() if k["from"] in names and u not in names]:
            if "doc" in known[url] or "is" in known[url] or "gone" in known[url] or _permitted(s, url):
                known[url].pop("section", None), known[url].pop("label", None)
            else:
                del known[url]
        for url in names:
            known[url] = {"from": known[url]["from"], "at": known[url]["at"], "gone": True}
            _rename(known, url, forgotten.alias(url))
        c.executemany("UPDATE collection_member SET section=? WHERE collection_id=? AND doc_id=?", [(_section(known, u), key, k["doc"]) for u, k in known.items() if "doc" in k and "is" not in k])
        c.execute("UPDATE collection SET scope_json=? WHERE collection_id=?", (json.dumps(s, ensure_ascii=False), key))
        if x["first_page"]:
            c.execute("UPDATE collection SET seed_url=?, title=? WHERE collection_id=?", (forgotten.alias(seed), REMOVED, key))


def _first_page(cfg: Config, key: str) -> str:
    c = db.open_state(cfg.state)
    try:
        row = c.execute("SELECT seed_url FROM collection WHERE collection_id=?", (key,)).fetchone()
    finally:
        c.close()
    if not row:
        raise BrainError("CRAWL_UNKNOWN", f"No crawl {key}", "See: brain crawl")
    return row[0]


# ---- the dry run

def _look(cfg: Config, c, seed: str, s: dict, max_minutes: float, progress) -> tuple[str, dict, object]:
    """Read the pages for their links, one after the other, and store nothing. Files are only listed. The pages at the last level are read too:
    without that, nobody knows if the limit leaves something out."""
    end, fetcher, results, trouble, stop = time.monotonic() + max_minutes * 60, Fetcher(cfg), {}, 0, []
    refuse = _refuse(c, s, fetcher, ask=True)
    before = {n: signal.signal(n, lambda *_: stop.append(1)) for n in (signal.SIGINT, signal.SIGTERM)}
    try:
        while True:
            known, paths = s["known"], _paths(s["known"])
            chosen, _ = _plan(s, {u for u in known if "is" not in known[u] and (u in results or "size" in known[u])}, refuse)
            todo = [u for u in chosen if u not in results and "size" not in known[u] and _inside(u, _main(s)) and not NO_LINKS.search(urlsplit(u).path)]
            if not todo or stop or time.monotonic() >= end:
                return "interrupted" if todo and stop else "time" if todo else "done", results, refuse
            url = min(todo, key=lambda u: (len(paths[u]), paths[u]))
            try:
                look(cfg, url, fetcher, lambda u: _permitted(s, u), lambda page, links: _learned(c, s, url, page, links))
                trouble = 0
            except (Refused, BrainError) as e:
                if isinstance(e, BrainError) and (url == seed or e.exit_code == 3):
                    raise
                final = known[url].get("is", url)
                results[final] = {"reason": f"{getattr(e, 'status', 'failed')}: {getattr(e, 'reason', None) or str(e)}"} | ({"leads_to": e.leads_to} if getattr(e, "leads_to", None) else {})
                trouble = trouble + 1 if e.retryable else 0
                if trouble >= 3 or e.retryable and "429" in str(e):
                    return "site problem", results, refuse
            progress(f"{sum('size' in k for k in known.values()) + len(results)} read, {len(todo) - 1} to read: {url[:100]}")
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


# ---- the report

def _report(c, key: str, seed: str, s: dict, private: bool, results: dict | None = None, refuse=None) -> dict:
    """`results`: the failures of a dry run. Without it, this is the state in the database."""
    known, dry = s["known"], results is not None
    chosen, out = _plan(s, {u for u, k in known.items() if "is" not in k and ("doc" in k or "size" in k or dry and u in results)}, refuse or _refuse(c, s))
    names, pages, counts = {}, [], Counter()
    for url, k in known.items():
        names.setdefault(k.get("is", url), []).append(k)
    jobs = {r[0]: r for r in c.execute("SELECT target_id, status, last_error FROM job WHERE stage='fetch' AND input_key=?", (key,))}
    for at, url in enumerate(chosen, 1):
        doc = known[url].get("doc") or find_document(c, [url])
        d = doc and c.execute(f"""SELECT t.*, (SELECT rev_id FROM revision r WHERE r.doc_id=t.doc_id AND NOT {forgotten.gone('r')} ORDER BY seq DESC LIMIT 1) AS rev_id
                                  FROM document d JOIN document t ON t.doc_id=COALESCE(d.merged_into, d.doc_id) WHERE d.doc_id=?""", (doc,)).fetchone()
        mine = [jobs[k["doc"]] for k in names[url] if k.get("doc") in jobs]
        if d and forgotten.blocked(forgotten.mark(c, d["doc_id"])):
            out[url] = "removed"
            continue
        dead = next((j for j in mine if j["status"] == "dead"), None) if not any(j["status"] in ("pending", "running") for j in mine) else None
        reason = results.get(url, {}).get("reason") if dry else dead and dead["last_error"]
        if dry and not reason and _video(url):
            reason = f"failed: {video(url)}"
        status = "failed" if reason and (dry or not d or not d["rev_id"]) else "stored" if d and d["rev_id"] else "to_download" if dry else "waiting"
        counts[status] += 1
        hidden = not private and (d["sensitivity"] if d else s["sensitivity"]) != "public"
        pages.append({"position": at, "url": None if hidden else url, "section": None if hidden else _section(known, url), "label": None if hidden else known[url].get("label"),
                      "title": None if hidden or not d else d["title"], "doc_id": d["doc_id"] if d else None, "rev_id": d["rev_id"] if d else None, "status": status,
                      **({"reason": reason.partition(":")[0] if hidden else reason} if status == "failed" else {}), **({"leads_to": results[url]["leads_to"]} if dry and not hidden and "leads_to" in results.get(url, {}) else {})})
    show, order = private or s["sensitivity"] == "public", list(known)
    left_out = [{"url": url if show and why != "removed" else None, "reason": why, "section": _section(known, url) if show and why != "removed" else None} for why in WHY for url in order if out.get(url) == why]
    return {"contract": "CrawlResult/1", "crawl_id": key, "connector": s["connector"], "dry_run": dry, "seed": seed if show and not seed.startswith(HASH) else None,
            "scope": {"prefix": s["prefix"] if show else None, "also": ["".join(a) for a in s["also"]] if show else [], "queries": s["queries"], "sensitivity": s["sensitivity"], **{k: s[k] for k in LIMITS}},
            "reached": [w for w in LIMITS if w in out.values()] + ["addresses"] * bool(s.get("more")), "counts": {**{k: counts[k] for k in ("to_download", "waiting", "stored", "failed") if dry or k != "to_download"}, "excluded": len(out)},
            "pages": pages, "excluded_by_reason": {w: n for w in WHY if (n := sum(x == w for x in out.values()))}, "excluded": left_out[:SHOWN], "excluded_not_shown": max(0, len(left_out) - SHOWN)}
