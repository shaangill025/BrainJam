"""How often a stored web page is checked. Nothing here starts a check: a page that is due waits until the user or an agent runs `brain refresh --due`."""
from datetime import datetime, timedelta

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import now

# Policy: (days until the next check, days until a check is too old). The view `claim_monitoring` has the second number too.
# 28 and not 30 days: a user who works each Monday, or on the first day of each month, then never misses the limit.
DAYS = {"weekly": (7, 8), "monthly": (28, 32)}
EARLY = timedelta(hours=4)  # a run at about the same time each week finds the page due


def fetchable(d) -> bool:
    return d["origin"] == "url" and d["kind"] != "post" and (d["canonical_url"] or "").startswith(("http://", "https://"))


def refuse_unfetchable(d) -> None:
    if not fetchable(d):
        raise BrainError("NOT_REFRESHABLE", f"{d['doc_id']} was not fetched from the web by brain", "Save or export it again, and use: brain ingest or brain import")


def standing(d) -> tuple[str, str | None]:
    """(no_schedule, waiting, due or overdue; the time of the next check). A page with a schedule and no known check is overdue, with no time."""
    if d["refresh_policy"] not in DAYS or not fetchable(d):
        return "no_schedule", None
    if not d["last_checked_at"]:  # `doctor --repair` cannot restore the date
        return "overdue", None
    today, last = datetime.fromisoformat(now()), datetime.fromisoformat(d["last_checked_at"])
    wait, limit = (timedelta(days=n) for n in DAYS[d["refresh_policy"]])
    due = last + wait - EARLY
    return "overdue" if today > last + limit else "due" if today >= due else "waiting", due.strftime("%Y-%m-%dT%H:%M:%SZ")


def set_policy(cfg: Config, policy: str, docs: list[str]) -> None:
    """All of these documents, or none."""
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            for doc in docs:
                if policy != "never":
                    refuse_unfetchable(c.execute("SELECT * FROM document WHERE doc_id=?", (doc,)).fetchone())
                c.execute("UPDATE document SET refresh_policy=? WHERE doc_id=?", (policy, doc))
    finally:
        c.close()
