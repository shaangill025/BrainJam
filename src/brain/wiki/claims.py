"""The registry of tracked claims. The text of a claim lives in the wiki. SQLite holds its state, history and evidence.

The registry is always computed from the pages of one commit, never from the steps that led to it. So a commit, an undo, a hand edit, a
replay after a stop and a restore all use `sync`, and a repeated `sync` changes nothing."""
import re
from datetime import UTC, datetime

from ..core import db, forgotten
from ..core.config import Config
from ..core.errors import BrainError
from ..core.git import git, separate_index
from ..core.quotes import Source
from ..core.revisions import read_revision
from .check import read_claims

ACTIVE = ("current", "under_review")
KEY = "claims_commit"  # the commit that the registry describes


def sync(cfg: Config, c, commit: str, run_id: str | None = None, found: list[dict] | None = None, force: bool = False) -> dict:
    """Make the registry equal to the pages of this commit. A claim that a run removed is retired; one that a person removed is only reported."""
    before = synced(c)
    if before == commit and not force:
        return {}
    if force or found is not None or not before or not _exists(cfg, before) or git(cfg.vault, "diff", "--name-only", before, commit, "--", "wiki"):
        found = read(cfg, commit) if found is None else found
        steps, summary = _steps(c, commit, found, _removed(cfg, commit) if run_id else set(), run_id)
        for sql, args in steps:
            c.execute(sql, args)
    else:
        summary = {}
    c.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (KEY, commit))
    return {k: sorted(v) for k, v in summary.items() if v}


def synced(c) -> str | None:
    row = c.execute("SELECT value FROM meta WHERE key=?", (KEY,)).fetchone()
    return row[0] if row else None


def read(cfg: Config, commit: str, quotes: bool = True) -> list[dict]:
    with separate_index(cfg.vault, commit):
        return read_claims(cfg, quotes)


def _exists(cfg: Config, commit: str) -> bool:
    return bool(git(cfg.vault, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}", check=False))


def _removed(cfg: Config, commit: str) -> set[str]:
    return set(re.findall(r"(?m)^-.*\^(clm-[a-z2-7]{8})\s*$", git(cfg.vault, "diff", "-U0", "--no-color", "--no-ext-diff", "--no-renames", f"{commit}^", commit, "--", "wiki")))


def _steps(c, commit: str, found: list[dict], removed: set[str], run_id: str | None) -> tuple[list, dict]:
    """The database changes that are necessary, and the claims that they are about."""
    known = {r["claim_id"]: r for r in c.execute("SELECT * FROM claim")}
    revisions = {r[0] for r in c.execute(f"SELECT rev_id FROM revision r WHERE NOT {forgotten.gone('r')}")}
    here = {f["claim_id"]: f for f in found}
    successor = {}
    for f in found:
        for old in f["supersedes"]:
            if old != f["claim_id"]:
                successor.setdefault(old, f["claim_id"])
    steps, about = [], {k: [] for k in ("added", "reworded", "superseded", "retired", "restored")}
    stamp = lambda: datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")  # two changes in one second must stay two events

    for key, f in here.items():
        values = tuple(f[k] for k in ("page_id", "text_sha256", "class", "subject", "applies"))
        if key not in known:
            steps.append(("INSERT INTO claim(claim_id,page_id,text_sha256,class,subject,applies,first_seen_commit,updated_at) VALUES(?,?,?,?,?,?,?,?)", (key, *values, commit, stamp())))
            steps.append(_event(key, stamp(), None, "current", run_id))
            about["added"].append(key)
        elif values != tuple(known[key][k] for k in ("page_id", "text_sha256", "class", "subject", "applies")):
            steps.append(("UPDATE claim SET page_id=?, text_sha256=?, class=?, subject=?, applies=?, updated_at=? WHERE claim_id=?", (*values, stamp(), key)))
            if f["text_sha256"] != known[key]["text_sha256"]:
                about["reworded"].append(key)
        stored = {(r["rev_id"], r["quote"]): r["verified_at"] for r in c.execute("SELECT * FROM claim_evidence WHERE claim_id=?", (key,))}
        wanted = {(rev, quote): proved for rev, quote, proved in f["evidence"] if rev in revisions}
        for gone in stored.keys() - wanted.keys():
            steps.append(("DELETE FROM claim_evidence WHERE claim_id=? AND rev_id=? AND quote=?", (key, *gone)))
        for pair, proved in wanted.items():
            if pair not in stored:
                steps.append(("INSERT INTO claim_evidence(claim_id,rev_id,quote,verified_at) VALUES(?,?,?,?)", (key, *pair, stamp() if proved else None)))
            elif proved and not stored[pair]:
                steps.append(("UPDATE claim_evidence SET verified_at=? WHERE claim_id=? AND rev_id=? AND quote=?", (stamp(), key, *pair)))

    for key in sorted(known.keys() | here.keys()):
        old = known[key]["state"] if key in known else "current"
        after = known[key]["successor_id"] if key in known else None
        new, name = old, None
        if key in successor:
            new, name, after = "superseded", "superseded", successor[key]
        elif key in here and old not in ACTIVE:
            last = c.execute("SELECT new_state FROM claim_state_event WHERE claim_id=? AND new_state IN ('current','under_review') ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
            new, name, after = last[0] if last else "current", "restored", None
        elif key not in here and key in removed and old in ACTIVE:
            new, name = "retired", "retired"
        if (new, after) != (old, known[key]["successor_id"] if key in known else None):
            steps.append(("UPDATE claim SET state=?, successor_id=?, updated_at=? WHERE claim_id=?", (new, after, stamp(), key)))
        if new != old:
            steps.append(_event(key, stamp(), old, new, run_id))
            about[name].append(key)
    return steps, about


def _event(key: str, at: str, old: str | None, new: str, run_id: str | None, by: str | None = None) -> tuple:
    return "INSERT INTO claim_state_event(claim_id,at,old_state,new_state,run_id,by) VALUES(?,?,?,?,?,?)", (key, at, old, new, run_id, by or ("agent" if run_id else "human"))


def diagnose(cfg: Config, c, add, repair: bool) -> list[str]:
    head = git(cfg.vault, "rev-parse", "--verify", "--quiet", "HEAD", check=False)
    if not head or not synced(c):  # the first use of the registry fills it
        return []
    found = read(cfg, head, quotes=repair)
    here = {f["claim_id"] for f in found}
    different = synced(c) == head and bool(_steps(c, head, found, set(), None)[0])
    if repair:
        with db.transaction(c):
            sync(cfg, c, head, found=found, force=True)
    elif different:
        add("warn", "CLAIMS_DIFFER", "The claim registry differs from the wiki. Run: brain doctor --repair")
    for (key,) in c.execute("SELECT claim_id FROM claim WHERE state IN ('current','under_review') ORDER BY claim_id").fetchall():
        if key not in here:
            add("warn", "CLAIM_MISSING", f"Someone removed this claim from the wiki by hand. Put it back, or confirm: brain claim set {key} retired", key)
    return ["claim registry"] if repair and different else []


# ---- commands

def report(cfg: Config, *, state: str | None = None, source: str | None = None, recheck: bool = False, only: str | None = None, private: bool = False) -> dict:
    from ..currency import candidates, changes, comparison
    c = db.open_state(cfg.state)
    try:
        changes.update(cfg, c)
        waiting = candidates.waiting(c, private)
        if only and not c.execute("SELECT 1 FROM claim WHERE claim_id=?", (only,)).fetchone():
            raise BrainError("CLAIM_UNKNOWN", f"No claim {only[:40]}", "List them with: brain claim list")
        if source and not c.execute("SELECT 1 FROM document WHERE doc_id=? UNION SELECT 1 FROM revision WHERE rev_id=?", (source, source)).fetchone():
            raise BrainError("REVISION_UNKNOWN", f"No source {source[:80]}", "Give a document or a revision, for example res_d971caabd13a")
        here = {f["claim_id"]: f for f in read(cfg, synced(c), quotes=False)}
        newest = {r[0]: r[1] for r in c.execute("SELECT doc_id, max(seq) FROM revision GROUP BY doc_id")}
        # these claims are not proved to be safe: nobody compared them with a new revision yet
        late = {i for g in comparison.pending(cfg, c).values() for i in g["claims"]}
        texts, claims = {}, []
        for r in c.execute("SELECT * FROM claim ORDER BY claim_id").fetchall():
            if only and r["claim_id"] != only or state and r["state"] != state:
                continue
            rows = c.execute("SELECT * FROM claim_evidence WHERE claim_id=? ORDER BY rev_id, quote", (r["claim_id"],)).fetchall()
            if source and not any(source in (e["rev_id"], e["rev_id"].rpartition(".r")[0]) for e in rows):
                continue
            active, evidence = r["state"] in ACTIVE, []
            for e in rows:
                doc, _, seq = e["rev_id"].rpartition(".r")
                one = {"rev_id": e["rev_id"], "quote": e["quote"], "verified": bool(e["verified_at"])}
                if newest[doc] > int(seq):
                    one |= {"newest_rev": f"{doc}.r{newest[doc]}", "in_newest": _still_there(cfg, f"{doc}.r{newest[doc]}", e["quote"], texts)}
                evidence.append(one)
            f = here.get(r["claim_id"])
            # a lost quote is a candidate; this finds the cases that the rules could not compare
            changed = [e for e in evidence if e.get("in_newest", True) is None or e.get("in_newest") is False and not candidates.judged(c, r["claim_id"], *_place(e["rev_id"]))]
            one = {"claim_id": r["claim_id"], "state": r["state"], "class": r["class"], "text": f["text"] if f else last_text(cfg, r["claim_id"]), "page": f["page"] if f else None, "line": f["line"] if f else None,
                   "subject": r["subject"], "applies": r["applies"], "successor_id": r["successor_id"], "evidence": evidence, "missing": active and not f, "candidates": waiting.get(r["claim_id"], []),
                   "recheck": active and (r["state"] == "under_review" or bool(changed) or r["claim_id"] in waiting)}
            one["read"] = None if not one["recheck"] else "later" if r["state"] == "current" and not changed and r["claim_id"] not in late and candidates.only_words(one["candidates"]) else "first"
            if only:
                one["history"] = [dict(h) for h in c.execute("SELECT at, old_state, new_state, run_id, by FROM claim_state_event WHERE claim_id=? ORDER BY rowid", (only,))]
            if one["recheck"] or not recheck:
                claims.append(one)
        if recheck:
            claims.sort(key=lambda x: x["read"] == "later")
        return {"contract": "ClaimList/1", "ok": True, "commit": synced(c), "claims": claims, "to_compare": len(late)}
    finally:
        c.close()


def set_state(cfg: Config, key: str, new: str) -> dict:
    from .run import writer
    with writer(cfg) as c:
        row = c.execute("SELECT * FROM claim WHERE claim_id=?", (key,)).fetchone()
        if not row:
            raise BrainError("CLAIM_UNKNOWN", f"No claim {key[:40]}", "List them with: brain claim list")
        present, old = any(f["claim_id"] == key for f in read(cfg, synced(c), quotes=False)), row["state"]
        if old not in ACTIVE:
            raise BrainError("CLAIM_STATE", f"{key} is {old}", "Its page decides this. Change the page in a wiki run.", 4)
        if new == "retired" and present:
            raise BrainError("CLAIM_STATE", f"{key} is still in the wiki", "Remove it from its page in a wiki run. The run then retires it.", 4)
        if new != "retired" and not present:
            raise BrainError("CLAIM_STATE", f"{key} is not in the wiki", f"Put it back, or: brain claim set {key} retired", 4)
        if new != old:
            at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            c.execute("UPDATE claim SET state=?, updated_at=? WHERE claim_id=?", (new, at, key))
            c.execute(*_event(key, at, old, new, None, "command"))
    return report(cfg, only=key)


def _place(rev: str) -> tuple[str, int]:
    doc, _, seq = rev.rpartition(".r")
    return doc, int(seq)


def review(c, key: str, change_id: str) -> None:
    """A person said that a source change affects this claim."""
    if c.execute("SELECT state FROM claim WHERE claim_id=?", (key,)).fetchone()[0] == "current":
        at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        c.execute("UPDATE claim SET state='under_review', updated_at=? WHERE claim_id=?", (at, key))
        c.execute("INSERT INTO claim_state_event(claim_id,at,old_state,new_state,change_id,by) VALUES(?,?,'current','under_review',?,'command')", (key, at, change_id))


def ensure(cfg: Config) -> None:
    """Make the registry describe the last commit. Only a commit since the last command needs the writer lock."""
    from .run import writer
    c = db.open_state(cfg.state)
    try:
        old = synced(c) != git(cfg.vault, "rev-parse", "HEAD")
    finally:
        c.close()
    if old:
        with writer(cfg):
            pass


def _still_there(cfg: Config, rev: str, quote: str, texts: dict) -> bool | None:
    """None: the text cannot be read, so nobody knows."""
    if rev not in texts:
        try:
            texts[rev] = Source(read_revision(cfg.vault, cfg.data, rev)[1])
        except (BrainError, OSError):
            texts[rev] = None
    return None if texts[rev] is None else texts[rev].find(quote) is not None


def last_text(cfg: Config, key: str) -> str | None:
    """The line as it was before it was removed."""
    from .check import claim_text
    last = git(cfg.vault, "log", "-1", "--format=%H", f"-S^{key}", "--", "wiki", check=False)
    line = git(cfg.vault, "grep", "-h", "-F", "-e", f"^{key}", f"{last}^", "--", "wiki", check=False) if last else ""
    return claim_text(line.split("\n")[0]) or None


def behind(cfg: Config, c) -> bool:
    """Does the registry describe older pages than the last commit? Commands that write bring it up to date. This only looks."""
    before, head = synced(c), git(cfg.vault, "rev-parse", "--verify", "--quiet", "HEAD", check=False)
    if not head or before == head:
        return False
    if not before or not _exists(cfg, before):
        return bool(before or read(cfg, head, quotes=False))
    return bool(git(cfg.vault, "diff", "--name-only", before, head, "--", "wiki"))
