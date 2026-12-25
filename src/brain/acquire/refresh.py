"""Fetch stored web pages again. A new revision is stored only if the text changed. The old one always stays. Runs only when the user starts it."""
import re
import signal
import sqlite3
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import now
from ..currency import changes
from .fetch import Fetcher, NotModified, Refused
from .store import refuse
from .web import fetch_and_store
from .work import SITES

RECENT_HOURS = 20  # a daily run at about the same time checks each page once


def refresh(cfg: Config, sources: list[str] = (), *, everything: bool = False, max_minutes: float = 30, private: bool = False, progress=lambda text: None) -> tuple[dict, int]:
    end, stop = time.monotonic() + max_minutes * 60, []
    c = db.open_state(cfg.state)
    before = {s: signal.signal(s, lambda *_: stop.append(1)) for s in (signal.SIGINT, signal.SIGTERM)}  # finish the pages in progress
    try:
        todo, skipped = _choose(cfg, c, sources, everything)
        sites, fetcher, results = {}, Fetcher(cfg), []
        for d in todo:
            sites.setdefault(urlsplit(d["url"]).hostname, deque()).append(d)
        with ThreadPoolExecutor(SITES) as pool:
            jobs = [pool.submit(_site, cfg, fetcher, queue, lambda: bool(stop) or time.monotonic() >= end, stop, progress) for queue in sites.values()]
        for job in jobs:
            results += job.result()  # raises if this computer has a problem, not a page
        new = [r["rev_id"] for _, status, r in results if status == "new_revision"]
        causes = {rev: c.execute("SELECT cause FROM revision WHERE rev_id=?", (rev,)).fetchone()[0] for rev in new}
        changed = changes.report(cfg, c, revisions=new, private=private)
        moved = {r["rev_id"]: r["url"] for d, status, r in results if status in ("new_revision", "unchanged") and r["url"] != d["url"]}
        for x in changed:
            if x["to_rev"] in moved:
                x["now_at"] = moved[x["to_rev"]]
        failed = [{"doc_id": d["doc_id"], "url": d["url"], "status": r["status"], "reason": r["reason"]} for d, status, r in results if status == "not_checked"]
        checked = len(results) - len(failed)
        other = sum(cause == "reextracted" for cause in causes.values())
        return {"contract": "RefreshResult/1", "ok": not failed, "checked": checked, "unchanged": checked - len(new), "cosmetic": len(new) - other - len(changed), "reextracted": other, "changed": changed, "not_checked": failed,
                "skipped": skipped, "left": len(todo) - len(results),
                "same_text": [{"doc_id": r["doc_id"], "same_as": r["same_text_as"][0]["doc_id"]} for _, status, r in results if status == "new_revision" and r["same_text_as"]], "stopped_by": "interrupted" if stop else "time" if len(results) < len(todo) else "done"}, 3 if failed and not checked else 0
    finally:
        c.close()
        for number, handler in before.items():
            signal.signal(number, handler)


def _choose(cfg: Config, c, sources: list[str], everything: bool) -> tuple[list[dict], dict]:
    """Named sources, or all, or by default the ones that the wiki cites. Pages that were checked a short time ago wait."""
    rows = {r["doc_id"]: dict(r) for r in c.execute("""SELECT doc_id, canonical_url AS url, origin, kind, title, sensitivity, subject, triage, etag, last_modified, last_checked_at FROM document d
                                                       WHERE merged_into IS NULL AND EXISTS (SELECT 1 FROM revision r WHERE r.doc_id=d.doc_id) ORDER BY last_checked_at, doc_id""")}
    can = lambda d: d["origin"] == "url" and d["kind"] != "post" and (d["url"] or "").startswith(("http://", "https://"))
    if sources:
        names = list(dict.fromkeys(changes.find(c, s) for s in sources))
        for name in names:
            if not can(rows[name]):
                raise BrainError("NOT_REFRESHABLE", f"{name} was not fetched from the web by brain", "Save or export it again, and use: brain ingest or brain import")
        return [rows[n] for n in names], {}
    cited = {doc for p in (cfg.vault / "wiki").rglob("*.md") for doc in re.findall(r"\b([a-z]+_[A-Za-z0-9]+)\.r\d+", p.read_text(errors="replace"))}
    wanted = [d for key, d in rows.items() if everything or key in cited]
    border = (datetime.now(UTC) - timedelta(hours=RECENT_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    fetched = [d for d in wanted if can(d)]
    todo = [d for d in fetched if (d["last_checked_at"] or "") < border]
    return todo, {"checked_recently": len(fetched) - len(todo), "not_from_the_web": len(wanted) - len(fetched), "not_cited": len(rows) - len(wanted)}


def _site(cfg: Config, fetcher: Fetcher, queue: deque, ended, stop: list, progress) -> list[tuple[dict, str, dict]]:
    """The pages of one site, one after the other."""
    done, trouble = [], 0
    while queue and not ended():
        d = queue.popleft()
        if trouble >= 2:
            done.append((d, "not_checked", {"status": "failed", "reason": "Not requested, because the site has a problem"}))
            continue
        try:
            status, r, again = _one(cfg, fetcher, d)
        except BaseException:
            stop.append(1)
            raise
        trouble = 2 if again and "429" in r["reason"] else trouble + 1 if again else 0
        done.append((d, status, r))
        progress(f"{status.replace('_', ' ')}: {d['url'][:100]}")
    return done


def _one(cfg: Config, fetcher: Fetcher, d: dict) -> tuple[str, dict, bool]:
    """Returns (new_revision, unchanged or not_checked; details; the site has a problem)."""
    try:
        r = fetch_and_store(cfg, d["url"], fetcher, title=d["title"] if d["sensitivity"] != "public" else None, subject=d["subject"], sensitivity=d["sensitivity"],
                            triage={"synthesized": "queued", "skipped": "indexed"}.get(d["triage"], d["triage"]), known=d)
        return r["status"], r, False
    except NotModified:
        c = db.open_state(cfg.state)
        try:
            c.execute("UPDATE document SET last_checked_at=? WHERE doc_id=?", (now(), d["doc_id"]))
            c.execute("UPDATE finding SET status='fixed', decided_by='brain', decided_at=? WHERE rule='fetch' AND target=? AND status='open'", (now(), d["url"]))
        finally:
            c.close()
        return "unchanged", {"rev_id": None, "url": d["url"]}, False
    except Refused as e:
        if not e.retryable:
            refuse(cfg, d["url"], e.status, e.reason)
        return "not_checked", {"status": e.status, "reason": e.reason}, e.retryable
    except BrainError as e:
        if e.exit_code == 3:  # Git or the file system has a problem, not the page
            raise
        return "not_checked", {"status": "failed", "reason": e.message}, False
    except (OSError, sqlite3.Error):
        raise
    except Exception as e:  # one strange page must not stop the others
        return "not_checked", {"status": "failed", "reason": f"Unexpected error: {type(e).__name__}"}, False
