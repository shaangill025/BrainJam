"""The list of source changes. Each row says that one section of one revision differs from the revision before it."""
import re

from ..core import db, forgotten
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import new_id, now
from ..core.revisions import read_revision
from . import applicability, candidates, comparison
from .compare import compare, differences

SHOWN = 4000  # characters of each side of one section


def update(cfg: Config, c) -> None:
    """Bring the claims, the list of changes and the candidates up to date."""
    from ..wiki import claims
    claims.ensure(cfg)
    fill(cfg, c)
    candidates.evaluate(cfg, c)


def fill(cfg: Config, c) -> None:
    """Compare each new revision that was not compared yet, also one from `brain ingest`. A new extractor is not a change of the source."""
    rows = c.execute(f"""SELECT n.rev_id, n.doc_id, o.rev_id AS old, d.kind, d.title, d.canonical_url, d.subject, n.subject_version IS NOT o.subject_version AND n.subject_version IS NOT NULL AS named
                        FROM revision n JOIN document d USING(doc_id) JOIN revision o ON o.doc_id=n.doc_id AND o.seq=n.seq-1
                        WHERE NOT {forgotten.gone('n')} AND n.cause='source_changed' AND NOT EXISTS (SELECT 1 FROM change_event e WHERE e.to_rev=n.rev_id) ORDER BY n.observed_at, n.rev_id""").fetchall()
    for r in rows:
        try:
            found = compare(read_revision(cfg.vault, cfg.data, r["old"])[1], read_revision(cfg.vault, cfg.data, r["rev_id"])[1])
        except (BrainError, OSError):
            continue  # the text is not on this computer; `doctor` reports it
        package, log = applicability.package_of(c, r), applicability.is_log(r) and not r["named"]
        above = lambda x: applicability.version_above(x.path, package) if log and x.section and x.tier != "removed" else None
        with db.transaction(c):
            if not c.execute("SELECT 1 FROM change_event WHERE to_rev=?", (r["rev_id"],)).fetchone():
                c.executemany("INSERT INTO change_event(change_id,doc_id,from_rev,to_rev,section,tier,effective_version,release_key,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                              [(new_id("change"), r["doc_id"], r["old"], r["rev_id"], x.section, x.tier, above(x), r["rev_id"], now()) for x in found])


def report(cfg: Config, c, *, doc_id: str | None = None, revisions: list[str] | None = None, everything: bool = False, private: bool = False) -> list[dict]:
    """Changes, newest first. A change of only spacing, case or marks is left out unless `everything`."""
    update(cfg, c)
    out, affected, open_ = [], {}, {}
    for group in comparison.pending(cfg, c).values():
        for r, ids in group["revisions"]:
            open_[r["rev_id"]] = len(ids)
    for claim, rows in candidates.waiting(c).items():
        for x in rows:
            affected.setdefault(x["to_rev"], set()).add(claim)
    for r in c.execute(f"""SELECT e.to_rev, e.from_rev, e.doc_id, min(e.created_at) AS at, d.title, d.canonical_url, d.sensitivity FROM change_event e JOIN document d USING(doc_id)
                          JOIN revision v ON v.rev_id=e.to_rev WHERE NOT {forgotten.gone('v')} GROUP BY e.to_rev ORDER BY max(e.rowid) DESC""").fetchall():
        if doc_id and r["doc_id"] != doc_id or revisions is not None and r["to_rev"] not in revisions:
            continue
        rows = c.execute("SELECT section, tier FROM change_event WHERE to_rev=? ORDER BY rowid", (r["to_rev"],)).fetchall()
        shown = [x for x in rows if x["tier"] != "cosmetic" and (x["section"] or x["tier"] == "moved")]
        page = any(x["section"] is None and x["tier"] == "removed" for x in rows)
        if not (shown or page or everything):
            continue
        hidden = r["sensitivity"] == "private" and not private
        out.append({"doc_id": r["doc_id"], "title": r["title"], "url": r["canonical_url"], "from_rev": r["from_rev"], "to_rev": r["to_rev"], "at": r["at"], "private": hidden,
                    "sections": [{"section": "(hidden)" if hidden else x["section"], "tier": x["tier"]} for x in shown], "cosmetic": sum(x["tier"] == "cosmetic" for x in rows), "review_page": page,
                    "recheck": sorted(affected.get(r["to_rev"], ())), "to_compare": open_.get(r["to_rev"], 0)})
    return out


def list_changes(cfg: Config, source: str | None = None, everything: bool = False, private: bool = False) -> dict:
    c = db.open_state(cfg.state)
    try:
        doc = find(c, source) if source else None
        return {"contract": "ChangeList/1", "ok": True, "changes": report(cfg, c, doc_id=doc, everything=everything, private=private)}
    finally:
        c.close()


def show(cfg: Config, rev: str, private: bool = False) -> dict:
    """What a revision changed, as text."""
    c = db.open_state(cfg.state)
    try:
        row = c.execute("SELECT r.*, d.sensitivity FROM revision r JOIN document d USING(doc_id) WHERE rev_id=?", (rev,)).fetchone()
        if not row:
            raise BrainError("REVISION_UNKNOWN", f"No revision {rev[:80]}", "List them with: brain change list")
        if row["sensitivity"] == "private" and not private:
            raise BrainError("PRIVATE_TEXT", f"{rev} is private. Its text was not shown.", "Only the user decides to add --private: an agent sends what it reads to its model provider", 4)
        before = c.execute("SELECT rev_id FROM revision WHERE doc_id=? AND seq=?", (row["doc_id"], row["seq"] - 1)).fetchone()
        if not before:
            raise BrainError("NO_CHANGE", f"{rev} is the first revision", "There is nothing to compare it with")
        entries = report(cfg, c, doc_id=row["doc_id"], revisions=[rev], everything=True, private=private)
        texts = []
        for x in compare(read_revision(cfg.vault, cfg.data, before[0])[1], read_revision(cfg.vault, cfg.data, rev)[1]):
            if x.section and x.tier != "cosmetic":
                old, new = differences(x)
                texts.append({"section": x.section, "tier": x.tier, "untrusted_old": old[:SHOWN], "untrusted_new": new[:SHOWN], "cut": len(old) > SHOWN or len(new) > SHOWN})
        return {"contract": "ChangeList/1", "ok": True, "changes": entries, "texts": texts, "applicability": applicability.of_revision(c, rev)}
    finally:
        c.close()


def find(c, name: str) -> str:
    """The document for a document ID, a revision ID or a web address."""
    from ..acquire.store import find_document
    from ..acquire.text import canonical_url
    if name.lower().startswith(("http://", "https://")):
        doc = find_document(c, [canonical_url(name), canonical_url(name, rules=False)])
    else:
        row = c.execute("SELECT COALESCE(merged_into, doc_id) FROM document WHERE doc_id=?", (re.sub(r"\.r\d+$", "", name),)).fetchone()
        doc = row[0] if row else None
    forgotten.refuse(c, doc)
    if not doc or not c.execute(f"SELECT 1 FROM revision r WHERE doc_id=? AND NOT {forgotten.gone('r')}", (doc,)).fetchone():
        raise BrainError("SOURCE_UNKNOWN", f"No stored source {name[:200]}", "Give a document ID, a revision ID or its web address")
    return doc
