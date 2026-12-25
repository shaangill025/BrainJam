"""Which sources are checked on a schedule, and which tracked claims rest on one of them."""
from ..acquire import schedule
from ..core import db, forgotten
from ..core.config import Config
from . import changes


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
        docs = {d["doc_id"]: d for d in c.execute(f"SELECT * FROM document d WHERE merged_into IS NULL AND EXISTS (SELECT 1 FROM revision r WHERE r.doc_id=d.doc_id AND NOT {forgotten.gone('r')})")}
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
