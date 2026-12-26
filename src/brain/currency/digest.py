"""One short summary for a week: what needs the user now, what waits, what changed, and what nobody checked.

Nothing is stored, and no source is fetched. Everything that is open is in each digest, also if it is old, so a week without a digest
loses no work. Only the list of changed sources and the number of verdicts are about the period."""
from collections import Counter
from datetime import UTC, datetime, timedelta

from ..acquire import schedule as sources
from ..core import db
from ..core.config import Config
from ..learner import schedule
from ..wiki import claims
from . import applicability, candidates, changes, coverage, recheck, review

GROUPS = {"now": "now", "before_migration": "before_upgrade", "when_relevant": "when_relevant"}
STRONG = ("signal", "added", "removed")


def report(cfg: Config, days: int = 7, private: bool = False) -> dict:
    checks = recheck.waiting(cfg)["rechecks"]  # it also brings the claims and the checks up to date
    found = review.report(cfg)["findings"]
    due = schedule.due(cfg)["due"]
    end = datetime.now(UTC)
    since = (end - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {name: [] for name in GROUPS.values()}
    for r in checks:
        x = r["competency"]
        out[GROUPS[r["urgency"]]].append({"kind": "recheck", "id": x["competency_id"], "text": x["statement"], "why": f"the rule changed: {r['release']}", "projects": _names(r["projects"]), "skills": [], "since": r["opened_at"],
                                          "command": f"brain learner recheck list {x['competency_id']}"})
    c = db.open_state(cfg.state)
    try:
        listed = changes.report(cfg, c, private=private)  # it also looks for new alarms
        texts = {f["claim_id"]: f["text"] for f in claims.read(cfg, claims.synced(c), quotes=False)}
        look = 0
        for key, rows in candidates.waiting(c, private).items():
            if candidates.only_words(rows):
                look += 1
                continue
            answers = [a for change in {applicability.change_of(c, r["change_id"]) for r in rows} for a in applicability.answers(c, change)]
            results = {a["result"] for a in answers}
            # an alarm is not a verdict, so without a project that it touches it does not interrupt
            urgency = next((u for k, u in applicability.URGENCY.items() if k in results), "when_relevant")
            at = min(x[0] for r in rows for x in c.execute("SELECT created_at FROM change_event WHERE change_id=?", (r["change_id"],)))
            out[GROUPS[urgency]].append({"kind": "decide", "id": key, "text": texts.get(key) or "(its text is gone)", "why": "a source changed, and you did not decide yet if this is still correct", "projects": _names(answers), "since": at,
                                         "skills": [s for s, in c.execute(f"{recheck.BEFORE} SELECT DISTINCT k.statement FROM f JOIN competency_claim cc ON cc.claim_id=f.id AND cc.role='required' JOIN competency k USING(competency_id) WHERE k.active=1 ORDER BY 1", (key,))],
                                         "command": f"brain claim show {key}"})
        recent = [x for x in listed if x["at"] >= since]
        docs = coverage._stored(c)
        state, standing = coverage.monitoring(c, docs, coverage.tracked(c)), Counter(sources.standing(d)[0] for d in docs.values() if sources.fetchable(d))
        planned = [d for d in docs.values() if sources.standing(d)[0] != "no_schedule"]
        verdicts = Counter(v for v, in c.execute("SELECT verdict FROM claim_impact WHERE basis='human' AND decided_at>=? GROUP BY claim_id, decided_at, verdict", (since,)))
    finally:
        c.close()
    for rows in out.values():
        rows.sort(key=lambda x: (x["kind"] != "recheck", x["since"], x["id"]))
    work = [("refresh", standing["due"] + standing["overdue"], "brain refresh --due"), ("compare", sum(x["to_compare"] for x in listed), "brain change compare"),
            ("review", len(found), "brain review list"), ("short_look", look, "brain claim list --recheck"), ("learn", len([x for x in due if x["kind"] != "source_changed"]), "brain learner due")]
    return {"contract": "Digest/1", "ok": True, "from": since, "until": end.strftime("%Y-%m-%dT%H:%M:%SZ"), **out, "work": [{"what": k, "count": n, "command": command} for k, n, command in work if n],
            "changed": [{"doc_id": x["doc_id"], "to_rev": x["to_rev"], "title": None if x["private"] else x["title"], "private": x["private"], "at": x["at"], "sections": len(x["sections"]), "strong": sum(s["tier"] in STRONG for s in x["sections"]),
                         "review_page": x["review_page"], "claims": x["recheck"], "to_compare": x["to_compare"]} for x in recent],
            "decided": {k: verdicts[k] for k in ("affected", "unaffected", "uncertain")},
            "checked": {"scheduled": len(planned), "in_period": sum((d["last_checked_at"] or "") >= since for d in planned), "late": standing["overdue"], "no_schedule": standing["no_schedule"], "claims": state["tracked"], "claims_monitored": state["monitored"]}}


def _names(answers: list[dict]) -> list[str]:
    """The projects that the change touches now or with an upgrade."""
    return list(dict.fromkeys(f"{a['name']} ({' and '.join(a['versions'])})" for a in answers if a["result"] in applicability.URGENCY))
