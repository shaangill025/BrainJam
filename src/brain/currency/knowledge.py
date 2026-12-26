"""dashboards/knowledge.md: what the stored data says about sources, pages, claims and backups.

`collect` only reads. It does not bring claims or changes up to date, as other commands do; it says that they are not checked. `render` makes
the page from the collected data alone, so equal data gives an equal page."""
import json
from collections import Counter
from datetime import datetime

from ..acquire import schedule
from ..core import db, forgotten
from ..core.config import Config
from ..core.dashboards import link, plain, table
from ..core.doctor import backup_age
from ..core.ids import now
from ..wiki import check, claims
from . import candidates, comparison, coverage, review

SHOWN = 10  # entries of each list; --json has them all
STATES = {"captured": "Only the address is known. No text is stored.", "failed": "The download failed. No text is stored.",
          "indexed": "Stored and in the search, not worked into the wiki", "queued": "Stored, waits to be worked into the wiki",
          "synthesized": "A page quotes its newest text, or a wiki run recorded it", "set_aside": "Stored without useful text, not in the search"}
NAMES = {"indexed": "indexed only", "set_aside": "set aside"}
STATUSES = ("draft", "active", "disputed", "archived")
CLAIM_STATES = ("current", "under_review", "superseded", "retired")
WHY = {"no_schedule": "no source has a schedule", "overdue": "the last check of its source is too old", "no_web_source": "it has no source that `brain` can fetch"}


def sources(c, quoted: set = frozenset()) -> dict[str, dict]:
    """Every source that counts, each in exactly one state. All numbers about sources come from here.
    A removed source has a mark and no revision that is left. After it came back, it has a new one and counts again.
    `quoted`: revisions that a page quotes. Somebody can write a page without the record of a run. A quote of an older revision proves nothing about the newest one."""
    out = {}
    for r in c.execute(f"""WITH newest AS (SELECT doc_id, rev_id, md_path, max(seq) FROM revision r WHERE NOT {forgotten.gone('r')} GROUP BY doc_id),
                            fetch AS (SELECT target_id, status, last_error, max(job_id) FROM job WHERE stage='fetch' GROUP BY target_id)
                          SELECT d.*, n.rev_id, n.md_path, f.status AS job, f.last_error FROM document d LEFT JOIN newest n USING(doc_id) LEFT JOIN fetch f ON f.target_id=d.doc_id
                          WHERE d.merged_into IS NULL AND (n.rev_id IS NOT NULL OR NOT EXISTS (SELECT 1 FROM meta WHERE key='{forgotten.KEY}'||d.doc_id)) ORDER BY d.captured_at DESC, d.doc_id"""):
        state = ("set_aside" if r["triage"] == "skipped" else "synthesized" if r["rev_id"] in quoted else r["triage"]) if r["rev_id"] else "failed" if r["job"] == "dead" else "captured"
        out[r["doc_id"]] = {**dict(r), "state": state, "private": r["sensitivity"] == "private"}
    return out


def collect(cfg: Config) -> dict:
    found, pages, quoted = [], {}, set()
    report, _ = check.check(cfg, claims=found, pages=pages, quoted=quoted)
    c = db.open_state(cfg.state)
    try:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")  # all numbers are from one moment
        docs = sources(c, quoted)
        old = claims.behind(cfg, c)
        rests = coverage.tracked(c)
        known = {r["claim_id"]: r["state"] for r in c.execute("SELECT claim_id, state FROM claim ORDER BY claim_id")}
        places = {f["claim_id"]: f["page"] for f in found}
        changed = candidates.waiting(c)
        compare = None if old or not claims.synced(c) else sorted({i for g in comparison.pending(cfg, c).values() for i in g["claims"]})
        later = {k for k, rows in changed.items() if candidates.only_words(rows) and known.get(k) == "current" and k not in (compare or ())}
        data = {"at": now(), "sources": docs, "due": _due(docs), "pages": pages, "check": report, "old_claims": old,
                "claims": known, "places": places, "monitoring": coverage.monitoring(c, {k: d for k, d in docs.items() if d["rev_id"]}, rests),
                "decide": sorted({k for k, s in known.items() if s == "under_review"} | changed.keys() - later), "later": sorted(later), "changed": sorted(changed),
                "removed": [] if old else [k for k in rests if k not in places],
                "compare": compare,
                "unread": _unread(c), **_findings(c, docs), "review": review.open_ones(cfg, c), "backup": _backup(c)}
        c.execute("ROLLBACK")
    finally:
        c.close()
    return data


def _due(docs: dict) -> dict:
    out = {"due": [], "overdue": [], "waiting": 0, "no_schedule": 0, "not_fetchable": 0}
    for d in docs.values():
        if not d["rev_id"]:
            continue
        status, at = schedule.standing(d)
        if status in ("due", "overdue"):
            out[status].append((at or "", d["doc_id"]))
        else:
            out[status if schedule.fetchable(d) else "not_fetchable"] += 1
    return out | {k: [i for _, i in sorted(out[k])] for k in ("due", "overdue")}


def _unread(c) -> int:
    """New versions of sources that can matter for a claim, and that no command compared with the claims since the last change of the wiki."""
    row = c.execute("SELECT value FROM meta WHERE key=?", (candidates.KEY,)).fetchone()
    done, commit = json.loads(row[0]) if row else {}, claims.synced(c)
    return sum((r["cited"] or r["about"]) if not r["listed"] else r["cited"] and done.get(r["rev_id"]) != commit for r in c.execute(f"""
        WITH active AS (SELECT * FROM claim WHERE state IN ('current','under_review')),
             used AS (SELECT v.doc_id, min(v.seq) AS seq FROM active JOIN claim_evidence USING(claim_id) JOIN revision v USING(rev_id) GROUP BY v.doc_id)
        SELECT n.rev_id, EXISTS (SELECT 1 FROM change_event e WHERE e.to_rev=n.rev_id) AS listed, EXISTS (SELECT 1 FROM used u WHERE u.doc_id=n.doc_id AND u.seq<n.seq) AS cited,
               EXISTS (SELECT 1 FROM active a WHERE a.subject=d.subject) AS about
        FROM revision n JOIN document d USING(doc_id) WHERE n.cause='source_changed' AND d.merged_into IS NULL AND NOT {forgotten.gone('n')}"""))


def _findings(c, docs: dict) -> dict:
    """The open findings in the database. An address is shown only if it belongs to a public source: a page that was refused has no other record."""
    by_url = {d["canonical_url"]: d for d in docs.values() if d["canonical_url"]}
    refused, twins = [], []
    for f in c.execute("SELECT rule, target, detail, created_at FROM finding WHERE status='open' ORDER BY created_at DESC, target, detail"):
        if f["rule"] == "possible_duplicate":
            pair = [docs.get(f["target"]), docs.get(f["detail"].rpartition(" ")[2])]
            if all(pair):
                twins.append([d["doc_id"] for d in pair])
        elif f["rule"] == "fetch":
            d = by_url.get(f["target"])
            if not d or d["state"] not in ("failed", "set_aside"):  # those are counted as sources
                public = bool(d) and not d["private"]
                refused.append({"doc_id": d["doc_id"] if public else None, "reason": f["detail"] if public else f["detail"].partition(":")[0]})
    return {"refused": refused, "twins": twins}


def _backup(c) -> dict:
    row, warnings = c.execute("SELECT value FROM meta WHERE key='last_backup'").fetchone(), []
    backup_age(c, lambda severity, code, *rest: warnings.append(code))
    last = json.loads(row[0]) if row else {}
    return {"at": last.get("at"), "same_disk": last.get("same_disk"), "old": "BACKUP_OLD" in warnings}


def attention(d: dict) -> list[dict]:
    """What asks for work, the most important first. `command` shows the details."""
    errors, count = sum(f["severity"] == "error" for f in d["check"]["findings"]), Counter(x["state"] for x in d["sources"].values())
    waiting = sum(x["state"] == "captured" and x["job"] in ("pending", "running") for x in d["sources"].values())
    rows = [("page_errors", errors, "{} in the wiki or the stored sources", ("error", "errors"), "brain wiki check"),
            ("removed_claims", len(d["removed"]), "{} by hand from the pages", ("claim was removed", "claims were removed"), "brain doctor"),
            ("decide_claims", len(d["decide"]), "{} for your decision: under review, or a source change can matter", ("claim waits", "claims wait"), "brain claim list --recheck"),
            ("review_findings", sum(x["status"] == "open" for x in d["review"]), "{} for your decision: a model found it in the pages", ("finding waits", "findings wait"), "brain review list"),
            ("accepted_findings", sum(x["status"] == "accepted" for x in d["review"]), "{} for the correction that you agreed to", ("finding waits", "findings wait"), "brain review list"),
            ("old_claims", int(d["old_claims"]), "The pages changed after the list of claims was made. The numbers about claims can be wrong.", None, "brain claim list"),
            ("unread_versions", d["unread"], "{} not checked against the claims", ("new version of a source is", "new versions of sources are"), "brain change list"),
            ("compare_claims", len(d["compare"] or []), "{} not compared with the new text of a source", ("claim is", "claims are"), "brain change compare"),
            ("due_sources", len(d["due"]["due"]) + len(d["due"]["overdue"]), "{} due for a check", ("source is", "sources are"), "brain schedule list --due"),
            ("later_claims", len(d["later"]), "{} for a short look: only the words of a quote are gone, and a model says that the claim is still correct", ("claim waits", "claims wait"), "brain claim list --recheck"),
            ("backup", int(d["backup"]["old"]), f"The last backup is from {d['backup']['at'][:10]}." if d["backup"]["at"] else "There is no backup.", None, "brain backup"),
            ("queued_sources", count["queued"], "{} to be worked into the wiki", ("source waits", "sources wait"), "brain dashboards --json"),
            ("downloads", waiting, "{} for the download", ("address waits", "addresses wait"), "brain work")]
    return [{"what": what, "count": n, "text": text.format(f"{n} {words[n != 1]}") + "." if words else text, "command": command} for what, n, text, words, command in rows if n]


def details(d: dict) -> dict:
    """The complete lists behind the page, for --json. A private source has no title and no address; the ID of a post is its address."""
    def one(key):
        s = d["sources"][key]
        return {"doc_id": None if s["private"] and not key.startswith(("res_", "file_")) else key, "rev_id": None if s["private"] else s["rev_id"], "title": None if s["private"] else s["title"], "private": s["private"]}
    pick = lambda state: [one(k) for k, s in d["sources"].items() if s["state"] == state]
    return {"queued": pick("queued"), "failed": [one(k) | {"reason": _reason(s)} for k, s in d["sources"].items() if s["state"] == "failed"], "refused": d["refused"], "same_text": [[one(k) for k in pair] for pair in d["twins"]]}


def _reason(s: dict) -> str:
    """A reason can name an address, so of a private source only its first word is shown."""
    return (s["last_error"] or "unknown").partition(":")[0] if s["private"] else s["last_error"] or "unknown"


def _source(s: dict) -> str:
    if s["private"]:
        return "(private source)"
    name = s["title"] or s["canonical_url"] or s["doc_id"]
    return link(s["md_path"], name) if s["md_path"] else plain(name)


def _some(items: list, show) -> list[str]:
    return [f"- {show(x)}" for x in items[:SHOWN]] + ([f"- … and {len(items) - SHOWN} more"] if len(items) > SHOWN else [])


def render(d: dict, copies: list[str]) -> list[str]:
    todo, docs = attention(d), d["sources"]
    out = ["# Knowledge", "", f"Made by `brain dashboards` at {d['at'][:10]} {d['at'][11:16]} UTC. It does not update itself. Do not edit it: the next run replaces it, and keeps your version as a copy.", "", "## Needs attention", ""]
    out += [f"- {x['text']} See: `{x['command']}`" for x in todo] or ["Nothing in the stored data asks for work. This does not mean that everything was checked."]
    if copies:
        out += ["", f"You changed this page by hand. {'This copy has' if len(copies) == 1 else 'These copies have'} your text. Move what you need to `notes/`, then delete the copy:", *(f"- {link(x, x)}" for x in copies)]
    return out + ["", *_sources_part(d, docs), "", *_due_part(d, docs), "", *_pages_part(d), "", *_claims_part(d), "", *_findings_part(d, docs), "", *_backup_part(d)]


def _sources_part(d: dict, docs: dict) -> list[str]:
    by = {k: [s for s in docs.values() if s["state"] == k] for k in STATES}
    out = ["## Sources by state", "", *table(["State", "Sources", "Meaning"], [[NAMES.get(k, k), len(by[k]), text] for k, text in STATES.items()])]
    if private := sum(s["private"] for s in docs.values()):
        out += ["", f"{private} of them {'is' if private == 1 else 'are'} private. This page never shows their titles or addresses."]
    if by["queued"]:
        out += ["", "**Waiting for the wiki**, the newest first. Read one with `brain read REVISION`, or see all with `brain dashboards --json`:", "", *_some(by["queued"], _source)]
    if by["failed"]:
        out += ["", "**Failed downloads**, the newest first. Try them again with `brain work --retry-failed`, or see all with `brain dashboards --json`:", "", *_some(by["failed"], lambda s: f"{_source(s)}: {plain(_reason(s))}")]
    return out


def _due_part(d: dict, docs: dict) -> list[str]:
    x = d["due"]
    out = ["## Checks for new versions", "", *table(["Stored sources", "Number"], [["overdue", len(x["overdue"])], ["due", len(x["due"])], ["not due yet", x["waiting"]],
                                                    ["not checked: a web page without a schedule", x["no_schedule"]], ["not checked: `brain` cannot fetch it again", x["not_fetchable"]]])]
    if late := x["overdue"] + x["due"]:
        def one(key):
            last = docs[key]["last_checked_at"]
            return f"{_source(docs[key])}: {'last checked ' + last[:10] if last else 'the date of the last check is not known'}"
        out += ["", "See them with `brain schedule list --due`. Check them with `brain refresh --due`:", "", *_some(late, one)]
    return out


def _pages_part(d: dict) -> list[str]:
    count = Counter((p.get("type") if p.get("type") in check.FOLDERS else "unknown", p.get("status") if p.get("status") in STATUSES else "unknown") for p in d["pages"].values())
    kinds, states = [k for k in (*check.FOLDERS, "unknown") if any(t == k for t, _ in count)], [*STATUSES, *(["unknown"] if any(s == "unknown" for _, s in count) else [])]
    out = ["## Wiki pages", "", *(table(["Type", *states], [[k, *(count[k, s] for s in states)] for k in kinds]) if kinds else ["There are no pages."])]
    found = [f for f in d["check"]["findings"] if f["severity"] != "info"]
    n = Counter(f["severity"] for f in found)
    out += ["", f"Page checks: errors: {n['error']}, warnings: {n['warn']}, quotes that were found in their sources: {d['check']['quotes_verified']}. The checks cannot say if a statement is correct." + (" See: `brain wiki check`" if found else "")]
    here = [f for f in found if f["target"].startswith("wiki/")]
    if found:
        out += ["", *_some(here, lambda f: _finding(f, d["pages"]))]
    if outside := len(found) - len(here):
        out += [f"- {outside} in files outside `wiki/`"]
    return out


def _finding(f: dict, pages: dict) -> str:
    """The code only. The detail can contain words of a source."""
    path, _, line = f["target"].partition(".md:")
    path = f"{path}.md" if line else path
    return f"{link(path, pages.get(path, {}).get('title') or path)}{', line ' + line if line else ''}: {f['severity']} `{f['code']}`"


def _claims_part(d: dict) -> list[str]:
    n, m = Counter(d["claims"].values()), d["monitoring"]
    out = ["## Tracked claims", ""]
    if d["old_claims"]:
        out += ["**Not checked:** the pages changed after this list was made. Run `brain claim list`, then `brain dashboards`.", ""]
    if not d["claims"]:
        return out + ["There are no tracked claims in the list."]
    out += table(["State", "Claims"], [[s.replace("_", " "), n[s]] for s in CLAIM_STATES])
    name = lambda key: link(d["places"][key], key, f"^{key}") if key in d["places"] else f"`{key}`"
    if d["decide"]:
        out += ["", "**Your decision is needed.** See the reasons with `brain claim list --recheck`:", "", *_some(d["decide"], lambda k: f"{name(k)}: {'a source change can affect it' if k in d['changed'] else 'under review'}")]
    if d["later"]:
        out += ["", f"**Read later.** Only the words of a quote are gone, and a model says that the claim is still correct ({len(d['later'])}):", "", *_some(d["later"], name)]
    out += ["", f"**Monitored:** {m['monitored']} of {m['tracked']} active claims rest on a source that is checked on schedule. For the others, nobody looks for changes."]
    for why, text in WHY.items():
        if keys := [x["claim_id"] for x in m["not_monitored"] if x["why"] == why]:
            out += ["", f"Not monitored, because {text} ({len(keys)}). See: `brain schedule list`", "", *_some(keys, name)]
    return out


def _findings_part(d: dict, docs: dict) -> list[str]:
    out = ["## Open findings", ""]
    if not d["refused"] and not d["twins"] and not d["review"]:
        return out + ["No open findings are recorded."]
    if d["review"]:
        places = lambda f: ", ".join(link(p, d["pages"].get(p, {}).get("title") or p) for p in dict.fromkeys(f["paths"]))
        out += [f"**Found by a model in the pages** ({len(d['review'])}). It can be wrong. See the reasons with `brain review list`:", "", *_some(d["review"], lambda f: f"{f['rule'].replace('_', ' ')}{', to correct' if f['status'] == 'accepted' else ''}: {places(f)}"), ""]
    if d["refused"]:
        show = lambda f: f"{_source(docs[f['doc_id']]) if f['doc_id'] else '(address not shown: it is private, or nothing says that it is public)'}: {plain(f['reason'])}"
        out += [f"**Pages that could not be read** ({len(d['refused'])}). Try one again with `brain ingest ADDRESS`, or see all with `brain dashboards --json`:", "", *_some(d["refused"], show), ""]
    if d["twins"]:
        def pair(keys):
            two = [docs[k] for k in keys]
            return "two sources, at least one of them private" if any(s["private"] for s in two) else " and ".join(map(_source, two))
        out += [f"**The same text in two sources** ({len(d['twins'])}). Both are kept. If that is right, close one with `brain review decide`. See them with `brain review list`:", "", *_some(d["twins"], pair), ""]
    return out[:-1]


def _backup_part(d: dict) -> list[str]:
    b = d["backup"]
    if not b["at"]:
        return ["## Backup", "", "There is no backup. Make one with: `brain backup FOLDER`, on another disk"]
    days = (datetime.fromisoformat(d["at"]) - datetime.fromisoformat(b["at"])).days
    return ["## Backup", "", f"The last backup is from {b['at'][:10]}, {days} {'day' if days == 1 else 'days'} ago" + (", on the same disk as your data. It does not help if the disk fails." if b["same_disk"] else ", on another disk.") + " This page did not check the copy. Check it with: `brain backup --verify`"]
