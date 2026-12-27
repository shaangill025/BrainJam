"""Which sources are checked on a schedule, and which tracked claims rest on one of them."""
from ..acquire import schedule
from ..core import db, forgotten
from ..core.config import Config
from ..project import registry
from . import applicability, changes


def set_policy(cfg: Config, policy: str, sources: list[str]) -> dict:
    c = db.open_state(cfg.state)
    try:
        docs = list(dict.fromkeys(changes.find(c, s) for s in sources))
    finally:
        c.close()
    schedule.set_policy(cfg, policy, docs)
    return report(cfg, docs)


def report(cfg: Config, sources: list[str] = (), *, due: bool = False, private: bool = False) -> dict:
    """The named sources, or all that have a policy. The longest overdue first."""
    from ..wiki import claims
    claims.ensure(cfg)
    c = db.open_state(cfg.state)
    try:
        named = {changes.find(c, s) for s in sources}
        docs = _stored(c)
        rests = tracked(c)
        rows, next_due = [], []
        for d in docs.values():
            status, at = schedule.standing(d)
            if status == "waiting":
                next_due.append(at)
            if (d["doc_id"] not in named if named else d["refresh_policy"] == "never") or due and status not in ("due", "overdue"):
                continue
            hidden = d["sensitivity"] == "private" and not private
            rows.append({"doc_id": d["doc_id"], "title": None if hidden else d["title"], "url": None if hidden else d["canonical_url"], "private": hidden, "policy": d["refresh_policy"], "status": status,
                         "last_checked_at": d["last_checked_at"], "due_at": at, "claims": [k for k, on in rests.items() if d["doc_id"] in on]})
        rows.sort(key=lambda x: (x["status"] == "no_schedule", x["due_at"] or "", x["doc_id"]))
        return {"contract": "ScheduleList/1", "ok": True, "sources": rows, "next_due_at": min(next_due, default=None), "claims": monitoring(c, docs, rests)}
    finally:
        c.close()


def gaps(cfg: Config, private: bool = False) -> dict:
    """What nobody watches: packages that the projects name themselves, skills, and claims. `suggest` has stored sources that would close a gap."""
    from ..wiki import claims
    claims.ensure(cfg)
    c = db.open_state(cfg.state)
    try:
        docs = _stored(c)
        about = by_package(c, docs)
        named, others, old, unclear = registry.in_use(c)
        packages, suggest = [], {}
        for name, projects in named.items():
            mine = about.get(name, [])
            state = watching(mine)
            packages.append({"package": name, "projects": projects, **state, "sources": [d["doc_id"] for d in mine]})
            for d in mine if state["why"] == "no_schedule" else ():
                if schedule.fetchable(d):
                    suggest.setdefault(d["doc_id"], {"claims": [], "packages": []})["packages"].append(name)
        state = monitoring(c, docs, tracked(c))
        for x in state["not_monitored"]:
            for doc in x["sources"] if x["why"] == "no_schedule" else ():
                suggest.setdefault(doc, {"claims": [], "packages": []})["claims"].append(x["claim_id"])
        late, skills = {x["claim_id"] for x in state["not_monitored"]}, []
        for r in c.execute("SELECT competency_id, statement FROM competency WHERE active=1 ORDER BY statement COLLATE NOCASE").fetchall():
            needs = [x[0] for x in c.execute("SELECT claim_id FROM competency_claim WHERE competency_id=? AND role='required' ORDER BY claim_id", (r["competency_id"],))]
            open_ = [x for x in needs if x in late]
            skills.append({**dict(r), "watched": bool(needs) and not open_, "why": "no_claims" if not needs else "claims_not_monitored" if open_ else None, "claims": open_})
        hidden = lambda d: d["sensitivity"] == "private" and not private
        return {"contract": "CoverageReport/1", "ok": True, "packages": packages, "other_packages": others, "scan_again": old, "not_clear": unclear, "skills": skills, "claims": state,
                "suggest": [{"doc_id": k, "title": None if hidden(docs[k]) else docs[k]["title"], "url": None if hidden(docs[k]) else docs[k]["canonical_url"], "private": hidden(docs[k]), **v} for k, v in sorted(suggest.items())]}
    finally:
        c.close()


def by_package(c, docs: dict) -> dict[str | None, list]:
    """The stored sources about each package."""
    about, said = {}, registry.mappings(c)
    for d in docs.values():
        if d["subject"] or d["doc_id"] in said:
            about.setdefault(applicability.package_of(c, d), []).append(d)
    return about


def watching(mine: list) -> dict:
    """Does somebody look for changes of a package with these sources? `why` says why not."""
    on = [d for d in mine if schedule.standing(d)[0] in ("waiting", "due")]
    why = None if on else "no_source" if not mine else "overdue" if any(schedule.standing(d)[0] == "overdue" for d in mine) else "no_schedule" if any(map(schedule.fetchable, mine)) else "no_web_source"
    return {"watched": bool(on), "why": why, "changelog": any(applicability.is_log(d) for d in on), "last_checked_at": max((d["last_checked_at"] for d in on or mine if d["last_checked_at"]), default=None)}


def _stored(c) -> dict:
    return {d["doc_id"]: d for d in c.execute(f"SELECT * FROM document d WHERE merged_into IS NULL AND EXISTS (SELECT 1 FROM revision r WHERE r.doc_id=d.doc_id AND NOT {forgotten.gone('r')})")}


def tracked(c) -> dict[str, dict]:
    """Each active claim, and the documents that it rests on."""
    rests = {}
    for r in c.execute("""SELECT cl.claim_id, v.doc_id FROM claim cl LEFT JOIN claim_evidence e USING(claim_id) LEFT JOIN revision v USING(rev_id)
                          WHERE cl.state IN ('current','under_review') ORDER BY cl.claim_id, v.doc_id"""):
        rests.setdefault(r["claim_id"], {})[r["doc_id"]] = True
    return rests


def monitoring(c, docs: dict, rests: dict[str, dict]) -> dict:
    """The view decides, and not the policy: a schedule that nobody follows monitors nothing."""
    late = [r["claim_id"] for r in c.execute("SELECT claim_id FROM claim_monitoring WHERE monitored=0 ORDER BY claim_id") if r["claim_id"] in rests]
    missing = []
    for key in late:
        on = [docs[i] for i in rests[key] if i in docs]
        missing.append({"claim_id": key, "why": "overdue" if any(d["refresh_policy"] in schedule.DAYS for d in on) else "no_schedule" if any(map(schedule.fetchable, on)) else "no_web_source",
                        "sources": [d["doc_id"] for d in on if schedule.fetchable(d)]})
    return {"tracked": len(rests), "monitored": len(rests) - len(late), "not_monitored": missing}
