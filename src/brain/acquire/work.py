"""Download the pages that wait in the job table. A run can stop at any time: a finished page is stored completely, and an unfinished
job runs again after its lease ends. Different sites run at the same time. One site gets one request at a time, at its own rate."""
import random
import re
import signal
import sqlite3
import time
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import now
from ..core.revisions import read_revision
from . import crawl
from .fetch import Fetcher, Refused
from .store import refuse
from .useful import problem, video
from .web import fetch_and_store

SITES = 4  # sites at the same time
ATTEMPTS = 4
OFFLINE = 8  # after so many pages in a row without an answer, from any site, check if this computer has the problem
LEASE_MINUTES = 15  # longer than the slowest possible page
READY = "stage='fetch' AND (status='pending' AND COALESCE(not_before,'')<=:now OR status='running' AND lease_until<=:now)"


def work(cfg: Config, *, max_minutes: float = 60, limit: int | None = None, retry_failed: bool = False, progress=lambda text: None) -> tuple[dict, int]:
    end, fetcher, counts, reasons = time.monotonic() + max_minutes * 60, Fetcher(cfg), Counter(), Counter()
    c = db.open_state(cfg.state)
    pool, running, trouble, paused, stopped, streak = ThreadPoolExecutor(SITES), {}, Counter(), set(), "nothing is ready", 0
    twins = []
    claimed, stop = set(), []  # Ctrl-C: finish the pages in progress, start no new ones
    before = {s: signal.signal(s, lambda *_: stop.append(1)) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        if retry_failed:
            c.execute("UPDATE job SET status='pending', attempts=0, not_before=NULL WHERE stage='fetch' AND status='dead'")
        sites = _ready(c)
        started, listed = 0, {j["job_id"] for q in sites.values() for j in q}
        while True:
            while sites and len(running) < SITES and not stop:
                if time.monotonic() >= end or limit is not None and started >= limit:
                    stopped = "time" if time.monotonic() >= end else "limit"
                    sites.clear()
                    break
                host = next((h for h in sites if h not in running.values()), None)
                if host is None:
                    break
                queue = sites.pop(host)
                job = queue.popleft()
                if queue:
                    sites[host] = queue  # at the end, so all sites get a turn
                if _claim(c, job):
                    started += 1
                    claimed.add(job["job_id"])
                    running[pool.submit(_one, cfg, fetcher, job)] = host
            if stop:
                stopped = "interrupted"
                sites.clear()
            if not running:
                break
            for done in wait(running, timeout=0.5, return_when=FIRST_COMPLETED).done:
                host = running.pop(done)
                job, status, reason, again, silent = done.result()  # raises if this computer has a problem; `finally` frees the jobs
                outcome = _record(cfg, c, job, status, reason, again)
                claimed.discard(job["job_id"])
                counts[outcome] += 1
                twins += [{"doc_id": job["stored_as"], "same_as": job["same_text_as"]}] if outcome == "stored" and job.get("same_text_as") else []
                trouble[host] = trouble[host] + 1 if again else 0
                streak = streak + 1 if silent else 0
                if streak >= OFFLINE and stopped != "network problem":
                    if _online(c, fetcher):
                        streak = 0  # the links are bad, not the network
                    else:
                        stopped = "network problem"
                        sites.clear()
                if outcome == "failed":
                    reasons[reason.replace(host, "the site") if status == "failed" else status] += 1
                if trouble[host] >= 3 or again and "429" in reason:  # the site has a problem or asks for less
                    paused.add(host)
                    sites.pop(host, None)
                if crawl.is_crawl(job) and stopped == "nothing is ready" and not stop:  # the page can have links to more pages
                    for name, queue in _ready(c).items():
                        new = [j for j in queue if j["job_id"] not in listed]
                        listed |= {j["job_id"] for j in new}
                        if new and name not in paused:
                            sites.setdefault(name, deque()).extend(new)
                progress(f"{sum(counts.values())} done, {sum(map(len, sites.values()))} to do: {outcome} {job['url'][:100]}")
    finally:
        pool.shutdown(wait=True)
        for job_id in claimed:  # empty after a normal run
            c.execute("UPDATE job SET status='pending', attempts=attempts-1, lease_until=NULL WHERE job_id=? AND status='running'", (job_id,))
        waiting = c.execute("SELECT count(*) FROM job WHERE stage='fetch' AND status IN ('pending','running')").fetchone()[0]
        c.close()
        for number, handler in before.items():
            signal.signal(number, handler)
    return {"contract": "WorkResult/1", **{k: counts[k] for k in ("stored", "already_stored", "failed", "retry_later")}, "failed_by_reason": dict(reasons.most_common()),
            "paused_sites": sorted(paused), "waiting": waiting, "stopped_by": stopped, "same_text": twins}, 0


def recheck(cfg: Config) -> tuple[dict, int]:
    """Use the present rules for useful text on pages that were downloaded before. Nothing is requested or deleted: a page without useful text
    leaves the search. Pages that the user asked for or that the wiki uses are not touched."""
    c, checked, aside = db.open_state(cfg.state), 0, []
    try:
        rows = c.execute("""SELECT d.doc_id, d.title, d.canonical_url AS url, d.sensitivity, r.rev_id FROM document d JOIN revision r USING(doc_id)
                            WHERE d.triage='indexed' AND r.extractor LIKE 'html@%' AND r.seq=(SELECT max(seq) FROM revision x WHERE x.doc_id=d.doc_id)
                            AND EXISTS (SELECT 1 FROM job j JOIN document t ON t.doc_id=j.target_id WHERE j.stage='fetch' AND j.status='done' AND d.doc_id IN (t.doc_id, t.merged_into))
                            ORDER BY r.rowid""").fetchall()
        for r in rows:
            try:
                text = read_revision(cfg.vault, cfg.data, r["rev_id"])[1]
            except (BrainError, OSError):
                continue  # `doctor` reports it
            checked += 1
            if not (reason := video(r["url"]) or problem(r["title"], text)):
                continue
            with db.transaction(c):
                c.execute("UPDATE document SET triage='skipped' WHERE doc_id=?", (r["doc_id"],))
                c.execute("""UPDATE job SET status='dead', last_error=?1, updated_at=?2 WHERE stage='fetch' AND (target_id=?3 OR target_id IN (SELECT doc_id FROM document WHERE merged_into=?3))""",
                          (f"failed: {reason}", now(), r["doc_id"]))
            refuse(cfg, r["url"], "failed", reason)
            aside.append({"doc_id": r["doc_id"], "url": r["url"] if r["sensitivity"] == "public" else None, "reason": reason})
    finally:
        c.close()
    return {"contract": "RecheckResult/1", "checked": checked, "set_aside": aside}, 0


def _ready(c) -> dict[str, deque]:
    sites = {}
    for r in c.execute(f"""SELECT job_id, input_key, doc_id, canonical_url AS url, sensitivity, attempts FROM job JOIN document ON doc_id=target_id
                           WHERE {READY} ORDER BY attempts, job_id""", {"now": now()}):
        sites.setdefault(urlsplit(r["url"]).hostname, deque()).append(dict(r))
    return sites


def _online(c, fetcher: Fetcher) -> bool:
    """Ask up to three sites that gave a page before, the newest first. No other service is contacted. Without such a site the answer is no."""
    origins = {}
    for r in c.execute("SELECT canonical_url AS url FROM job JOIN document ON doc_id=target_id WHERE stage='fetch' AND status='done' ORDER BY job.updated_at DESC, job_id DESC"):
        u = urlsplit(r["url"])
        origins[f"{u.scheme}://{u.netloc}"] = True
        if len(origins) == 3:
            break
    return any(map(fetcher.answers, origins))


def _claim(c, job: dict) -> bool:
    """False if another run has the job, or if a page has stopped the program too many times."""
    lease = (datetime.now(UTC) + timedelta(minutes=LEASE_MINUTES)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if job["attempts"] >= ATTEMPTS:
        c.execute("UPDATE job SET status='dead', last_error='stopped the program each time', updated_at=? WHERE job_id=?", (now(), job["job_id"]))
        return False
    return c.execute(f"UPDATE job SET status='running', attempts=attempts+1, lease_until=:lease, updated_at=:now WHERE job_id=:id AND {READY}",
                     {"lease": lease, "now": now(), "id": job["job_id"]}).rowcount == 1


def _one(cfg: Config, fetcher: Fetcher, job: dict) -> tuple[dict, str, str, bool, bool]:
    """Runs in a thread. Returns (job, status, reason, try again, no answer from the site)."""
    private = job["sensitivity"] != "public"
    try:
        more = crawl.options(cfg, fetcher, job) if crawl.is_crawl(job) else {"triage": "indexed"}
        done = fetch_and_store(cfg, job["url"], fetcher, title=job["doc_id"] if private else None, sensitivity=job["sensitivity"], **more)
        job |= {"stored_as": done["doc_id"], "same_text_as": done["same_text_as"][0]["doc_id"] if done["same_text_as"] else None}
        return job, done["status"], "", False, False
    except Refused as e:
        return job, e.status, e.reason, e.retryable, e.retryable and not e.answered
    except BrainError as e:
        if e.exit_code == 3:  # Git or the file system has a problem, not the page
            raise
        return job, "failed", e.message, e.retryable, False
    except (OSError, sqlite3.Error):
        raise
    except Exception as e:  # one strange page must not stop the others
        return job, "failed", f"Unexpected error: {type(e).__name__}", False, False


def _record(cfg: Config, c, job: dict, status: str, reason: str, again: bool) -> str:
    if not reason:
        c.execute("UPDATE job SET status='done', last_error=NULL, lease_until=NULL, updated_at=? WHERE job_id=?", (now(), job["job_id"]))
        return "stored" if status in ("new_document", "new_revision") else "already_stored"
    attempt = job["attempts"] + 1
    if again and attempt < ATTEMPTS:
        later = datetime.now(UTC) + timedelta(seconds=60 * 4 ** (attempt - 1) * random.uniform(1, 1.5))  # about 1, 5 and 20 minutes
        c.execute("UPDATE job SET status='pending', not_before=?, lease_until=NULL, last_error=?, updated_at=? WHERE job_id=?",
                  (later.strftime("%Y-%m-%dT%H:%M:%SZ"), reason, now(), job["job_id"]))
        return "retry_later"
    there = c.execute("UPDATE job SET status='dead', lease_until=NULL, last_error=?, updated_at=? WHERE job_id=?", (f"{status}: {re.sub(r'\s+', ' ', reason)}", now(), job["job_id"])).rowcount
    if there:  # else the user removed the page during the download, and its address must not be written again
        refuse(cfg, job["url"], status, reason)
    return "failed"
