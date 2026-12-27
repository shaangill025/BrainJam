"""dashboards/coverage.md: how many sources of each site and each collection are stored, wait, failed, are selected and are used in the wiki.

It gives counts only. There is no percentage, because the number of read pages does not say what somebody knows. A private source is only counted: its
site and its collection are a part of its address and title. `collect` only reads, and `render` makes the page from the collected data alone."""
import json
from collections import Counter
from urllib.parse import urlsplit

from ..acquire import triage
from ..core import db
from ..core.config import Config
from ..core.dashboards import link, plain, table
from ..core.ids import now
from ..wiki import check
from .knowledge import sources

SHOWN = 30  # rows of a table; --json has them all
COLUMNS = {"stored": "Stored", "selected": "Selected", "used": "Used in the wiki", "waiting": "Waiting", "failed": "Failed", "address_only": "Address only"}
WHY = {"asked": "You asked for it, or its text changed after the wiki used it", "chosen": "You chose it with `brain triage set`", "site": "Rule: its address is below one of `queue_sites`", "words": "Rule: its title has one of `queue_words`",
       "wiki": "Rule: a wiki page names its address, but no page quotes it", "links": "Rule: enough other sources link to it"}


def collect(cfg: Config) -> dict:
    quoted = set()
    check.check(cfg, quoted=quoted)
    c = db.open_state(cfg.state)
    try:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")  # all numbers are from one moment
        docs, chosen = sources(c, quoted), triage.records(c)
        used = {r.rpartition(".r")[0] for r in quoted} | {k for k, d in docs.items() if d["state"] == "synthesized"}
        groups = {}
        for r in c.execute("""SELECT collection_id, collection.title, scope_json, COALESCE(d.merged_into, d.doc_id) AS doc_id FROM collection JOIN collection_member USING(collection_id) JOIN document d USING(doc_id)
                              ORDER BY collection_id, position"""):
            g = groups.setdefault(r["collection_id"], {"title": r["title"], "private": json.loads(r["scope_json"]).get("sensitivity") == "private", "docs": {}})
            if r["doc_id"] in docs:
                g["docs"][r["doc_id"]] = docs[r["doc_id"]]
                g["private"] |= docs[r["doc_id"]]["private"]
        c.execute("ROLLBACK")
    finally:
        c.close()
    sites, reasons, why = {}, Counter(), Counter()
    for key, d in docs.items():
        site = None if d["private"] else _site(d)
        sites.setdefault((site, d["private"]), {})[key] = d
        if d["state"] == "failed":
            text = d["last_error"] or "unknown"
            reasons[site, d["private"], text.partition(":")[0] if d["private"] else text.replace(urlsplit(d["canonical_url"] or "").hostname or "\0", "the site")] += 1
        elif d["state"] == "queued":
            mark = chosen.get(key, {})
            why["chosen" if mark.get("by") == "user" else mark["why"] if mark.get("rev") == d["rev_id"] else "asked"] += 1
    return {"at": now(), "total": _count(docs, used), "sites": _largest([{"site": s, "private": p, **_count(x, used)} for (s, p), x in sites.items()], "site"),
            "collections": _largest([{"title": None if g["private"] else g["title"], "private": g["private"], **_count(g["docs"], used)} for g in groups.values() if g["docs"]], "title"),
            "failures": [{"site": s, "private": p, "reason": text, "count": n} for (s, p, text), n in sorted(reasons.items(), key=lambda x: (-x[1], x[0][0] or "", x[0][2]))], "selected_by": {k: why[k] for k in WHY if why[k]}}


def _site(d: dict) -> str | None:
    return (urlsplit(d["canonical_url"] or "").hostname or "").removeprefix("www.") or None


def _count(docs: dict, used: set) -> dict:
    """Each source is in exactly one of: stored, waiting, failed, address only. Selected, used and set aside are parts of stored."""
    n = Counter()
    for key, d in docs.items():
        n["stored" if d["rev_id"] else "failed" if d["state"] == "failed" else "waiting" if d["job"] in ("pending", "running") else "address_only"] += 1
        n["selected"] += d["state"] == "queued"
        n["used"] += bool(d["rev_id"]) and key in used
        n["set_aside"] += d["state"] == "set_aside"
    return {"sources": len(docs), **{k: n[k] for k in (*COLUMNS, "set_aside")}}


def _largest(rows: list[dict], name: str) -> list[dict]:
    return sorted(rows, key=lambda x: (-x["sources"], x[name] or ""))


def attention(d: dict) -> list[dict]:
    n = d["total"]["failed"]
    return [{"what": "failed_downloads", "count": n, "text": f"{n} {'download' if n == 1 else 'downloads'} failed.", "command": "brain work --retry-failed"}] if n else []


def details(d: dict) -> dict:
    return {k: d[k] for k in ("total", "sites", "collections", "failures", "selected_by")}


def _name(x: dict, name: str, none: str) -> str:
    return "(private sources)" if x["private"] else plain(x[name]) or none


def _numbers(title: str, rows: list[dict], name: str, none: str) -> list[str]:
    cells = [[_name(x, name, none), *(x[k] for k in COLUMNS)] for x in rows[:SHOWN]]
    if rest := rows[SHOWN:]:
        cells.append([f"… and {len(rest)} more", *(sum(x[k] for x in rest) for k in COLUMNS)])
    return [*table([title, *COLUMNS.values()], cells)]


def render(d: dict, copies: list[str]) -> list[str]:
    todo, total = attention(d), d["total"]
    out = ["# Coverage", "", f"Made by `brain dashboards` at {d['at'][:10]} {d['at'][11:16]} UTC. It does not update itself. Do not edit it: the next run replaces it, and keeps your version as a copy.", ""]
    out += [f"- {x['text']} See: `{x['command']}`" for x in todo] + [""] * bool(todo)
    if copies:
        out += [f"You changed this page by hand. {'This copy has' if len(copies) == 1 else 'These copies have'} your text. Move what you need to `notes/`, then delete the copy:", *(f"- {link(x, x)}" for x in copies), ""]
    if not total["sources"]:
        return [*out, "There are no sources yet."]
    out += ["## All sources", "", *table(["", "Sources"], [[COLUMNS[k], total[k]] for k in COLUMNS]), "", "Each source is in one of these: stored, waiting, failed, address only. Selected and used are parts of stored."]
    if n := total["set_aside"]:
        out += ["", f"{n} of the stored sources {'has' if n == 1 else 'have'} no useful text and {'is' if n == 1 else 'are'} not in the search."]
    out += ["", "## By site", "", *_numbers("Site", d["sites"], "site", "(your own files and posts without an address)")]
    if d["collections"]:
        out += ["", "## By topic", "", "A topic is a crawl, a course or a folder of an import. A source can be in more than one, or in none. If one source of a topic is private, the topic is not named.", "", *_numbers("Topic", d["collections"], "title", "(no title)")]
    if d["failures"]:
        rows = [[_name(x, "site", "(no site)"), plain(x["reason"], 200), x["count"]] for x in d["failures"][:SHOWN]]
        out += ["", "## Why downloads failed", "", *table(["Site", "Reason", "Sources"], rows)] + (["", f"… and {len(d['failures']) - SHOWN} more. See: `brain dashboards coverage --json`"] if len(d["failures"]) > SHOWN else [])
    if d["selected_by"]:
        out += ["", "## Why sources are selected", "", *table(["Reason", "Sources"], [[WHY[k], n] for k, n in d["selected_by"].items()]), "", "Nothing works them into the wiki by itself. Test the rules with `brain triage run --dry-run`."]
    return out + ["", "## How to read this page", "", "- These numbers count sources. They do not say how much of a subject is covered, or what you know.", "- **Selected:** waits to be worked into the wiki.",
                  "- **Used in the wiki:** a page quotes it, or a wiki run named it as a source. This does not prove that the wiki has everything in it.",
                  "- **Waiting:** `brain work` can download it. **Address only:** `brain` does not download it, for example a post on X."]
