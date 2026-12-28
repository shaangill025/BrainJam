"""Does a source change matter for the projects of the user? This connects the changes with the module `project` (docs/15 section 4).

A project sets only the urgency of a check. It never opens or closes one, and it never changes a level."""
import re

from ..core import db
from ..core.config import Config
from ..project import locks, registry
from ..project.versions import Change

LOG = re.compile(r"change-?log|release|history|changes|what.?s.?new", re.I)
HEADING = re.compile(r"\W*v?(\d+(?:\.\d+)+[^\s\])(,:]*)\W*(\w*)", re.I)
NAMED = re.compile(r"\W*(?:version\s+|release\s+|(?P<name>[\w.-]+)\s+(?:version\s+)?)(?P<rest>v?\d+(?:\.\d+)+[^\s\])(,:]*\s*(?:$|[^\w\s].*|\d.*))", re.I)  # "pytest 9.2.0 (2026-10-27)"
TAGS = re.compile(r"</?(?:a|b|code|em|i|small|span|strong|sub|sup)\b[^<>]*>", re.I)  # Vite writes "<small>8.4.6 (2026-12-24)</small>"
EARLY = re.compile(r"rc|alpha|beta|pre|preview|dev|candidate|snapshot", re.I)  # "2.0.0 beta 1": the number alone is not the version
URGENCY = {"affects_now": "now", "affects_upgrade": "before_migration"}


def event(c, change_id: str):
    return c.execute("""SELECT e.*, d.subject, d.kind, d.title, d.canonical_url, n.subject_version AS new, o.subject_version AS old FROM change_event e JOIN document d USING(doc_id)
                        JOIN revision n ON n.rev_id=e.to_rev LEFT JOIN revision o ON o.rev_id=e.from_rev WHERE change_id=?""", (change_id,)).fetchone()


def is_log(r) -> bool:
    return r["kind"] == "changelog" or bool(LOG.search(f"{r['title'] or ''} {r['canonical_url'] or ''}"))


def package_of(c, r) -> str | None:
    """The package of a document: the user said it, or its subject is one."""
    said = registry.mappings(c)
    return said.get(r["doc_id"]) or said.get(r["subject"]) or locks.address(r["subject"])


def plain(heading: str | None) -> str:
    """A heading without the HTML tags that only change how it looks. All other tags stay: `<Suspense>` is a part of the text."""
    return TAGS.sub("", heading or "")


def heading_version(heading: str | None, package: str | None) -> str | None:
    """The version that a heading of a changelog names. Before the number it can have only the name of this package, or "Version" or "Release":
    "Python 3.14 support" in the changelog of another package is not a version of that package."""
    heading = plain(heading)
    if named := NAMED.fullmatch(heading):
        if named["name"] and not (package and locks.address(package.rpartition("/")[0] + "/" + named["name"]) == package):
            return None
        heading = named["rest"]
    found = HEADING.match(heading)
    return found[1].rstrip(".*_`") if found and not EARLY.fullmatch(found[2]) else None


def version_above(path: str, package: str | None) -> str | None:
    """For "Bug fixes" below "9.2.0": the version of the nearest heading above that names one. A pre-release is left out: a check has one name for a release."""
    *above, own = path.split(" > ")
    if heading_version(own, package) or HEADING.match(plain(own)):
        return None  # its own heading says it
    found = next((x for title in reversed(above) if (x := heading_version(title, package)) or HEADING.match(plain(title))), None)
    return found if found and re.fullmatch(r"\d+(?:\.\d+)+", found) else None


def change_of(c, change_id: str) -> Change:
    """The package and the version of one changed section. The same sources as `recheck.release_of`, but nothing is rounded: a check needs
    one name for a release, and a project needs to know if the version is exact."""
    r = event(c, change_id)
    package = package_of(c, r)
    if not package:
        return Change(None, problem=f"brain has no reader for the subject {r['subject'][:80]}" if r["subject"] else "the source does not name a package")
    if r["effective_version"]:
        return Change(package, r["effective_version"])
    if r["new"] and r["new"] != r["old"]:
        return Change(package, r["new"], r["old"], snapshots=True)
    if is_log(r) and r["tier"] != "removed":  # an old entry that is gone is not a change in that version
        if version := heading_version(r["section"], package):
            return Change(package, version)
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
