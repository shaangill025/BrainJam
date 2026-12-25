"""Does a source change matter for the projects of the user? This connects the changes with the module `project` (docs/15 section 4).

A project sets only the urgency of a check. It never opens or closes one, and it never changes a level."""
import re

from ..core import db
from ..core.config import Config
from ..project import locks, registry
from ..project.versions import Change

LOG = re.compile(r"change-?log|release|history|changes|what.?s.?new", re.I)
HEADING = re.compile(r"\W*v?(\d+(?:\.\d+)+[^\s\])(,:]*)\W*(\w*)", re.I)
EARLY = re.compile(r"rc|alpha|beta|pre|preview|dev|candidate|snapshot", re.I)  # "2.0.0 beta 1": the number alone is not the version
URGENCY = {"affects_now": "now", "affects_upgrade": "before_migration"}


def event(c, change_id: str):
    return c.execute("""SELECT e.*, d.subject, d.kind, d.title, d.canonical_url, n.subject_version AS new, o.subject_version AS old FROM change_event e JOIN document d USING(doc_id)
                        JOIN revision n ON n.rev_id=e.to_rev LEFT JOIN revision o ON o.rev_id=e.from_rev WHERE change_id=?""", (change_id,)).fetchone()


def is_log(r) -> bool:
    return r["kind"] == "changelog" or bool(LOG.search(f"{r['title'] or ''} {r['canonical_url'] or ''}"))


def change_of(c, change_id: str) -> Change:
    """The package and the version of one changed section. The same sources as `recheck.release_of`, but nothing is rounded: a check needs
    one name for a release, and a project needs to know if the version is exact."""
    r = event(c, change_id)
    said = registry.mappings(c)
    package = said.get(r["doc_id"]) or said.get(r["subject"]) or locks.address(r["subject"])
    if not package:
        return Change(None, problem=f"brain has no reader for the subject {r['subject'][:80]}" if r["subject"] else "the source does not name a package")
    if r["effective_version"]:
        return Change(package, r["effective_version"])
    if r["new"] and r["new"] != r["old"]:
        return Change(package, r["new"], r["old"], snapshots=True)
    if is_log(r) and r["tier"] != "removed":  # an old entry that is gone is not a change in that version
        found = HEADING.match(r["section"] or "")
        if found and not EARLY.fullmatch(found[2]):
            return Change(package, found[1].rstrip(".*_`"))
    return Change(package, problem="the source does not say in which version this changed")


def answers(c, change: Change) -> list[dict]:
    return registry.applicability(c, change)


def of_revision(c, rev: str) -> list[dict]:
    """The changed sections of a revision, one entry for each version."""
    groups = {}
    for r in c.execute("SELECT change_id, section FROM change_event WHERE to_rev=? AND section IS NOT NULL AND tier NOT IN ('cosmetic','moved') ORDER BY rowid", (rev,)).fetchall():
        groups.setdefault(change_of(c, r["change_id"]), []).append(r["section"])
    return [{"package": x.package, "version": x.since, "sections": sections, "projects": answers(c, x)} for x, sections in groups.items()]


def _open(c) -> list:
    return c.execute("SELECT * FROM reassessment WHERE status='open' AND reason='external_change' AND change_id IS NOT NULL").fetchall()


def set_urgency(c) -> None:
    """The most urgent project decides. Without a version, the new text is the only one, so the check stays urgent."""
    for r in _open(c):
        if r["target_version"]:
            results = {x["result"] for x in answers(c, change_of(c, r["change_id"]))}
            urgency = next((u for k, u in URGENCY.items() if k in results), "when_relevant")
            if urgency != r["urgency"]:
                c.execute("UPDATE reassessment SET urgency=? WHERE reassessment_id=?", (urgency, r["reassessment_id"]))


def notes(cfg: Config) -> dict[str, str]:
    """For each open check, one sentence about the projects."""
    names = {"affects_now": "affects now", "affects_upgrade": "affects a later upgrade", "unknown": "not clear for"}
    c = db.open_state(cfg.state)
    try:
        out = {}
        for r in _open(c):
            found = answers(c, change_of(c, r["change_id"]))
            parts = [f"{text} {', '.join(x['name'] + (' (' + ' and '.join(x['versions']) + ')' if k != 'unknown' else '') for x in mine)}" for k, text in names.items() if (mine := [x for x in found if x["result"] == k])]
            if found:
                out[r["reassessment_id"]] = "; ".join(parts) or "no registered project uses it"
        return out
    finally:
        c.close()


def map_source(cfg: Config, name: str, package: str | None) -> None:
    """The user says which package a source is about. `name` is a subject, or one document."""
    from .changes import find
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            known = c.execute("SELECT 1 FROM document WHERE subject=?", (name,)).fetchone() or package is None and name in registry.mappings(c)
            registry.set_mapping(c, name if known else find(c, name), package)
    finally:
        c.close()
