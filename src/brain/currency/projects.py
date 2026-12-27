"""dashboards/project-<name>-<id>.md: one page for each registered project (docs/15 section 5).

The user writes the decisions in wiki/projects/. This page only reads them, and the words here never say that one is wrong. It has no folder, no source
code and no text of a private source. `collect` only reads, and `render` makes the page from the collected data alone."""
import re
from datetime import UTC, datetime

from ..core import db, forgotten
from ..core.config import Config
from ..core.dashboards import link, plain, table
from ..core.ids import now
from ..core.markdown import CODE_SPAN, fences
from ..learner.dashboard import PRIVATE
from ..project import locks, registry
from ..project.versions import within
from ..wiki import claims
from ..wiki.check import SECRET, WIKILINK, claim_text
from . import applicability, candidates, comparison, coverage
from .knowledge import _unread
from .recheck import AFTER, BEFORE, release_of

SHOWN, ROWS = 10, 100  # entries of a list, and rows of the table of packages; --json has them all
DECISION = re.compile(r"\[decision::\s*([^\]]*)\]")
NAMES = re.compile(r"\[\[[^\]|]*#\^(clm-[a-z2-7]{8})(?:\|[^\]]*)?\]\]")
WHY = {"no_source": "no stored source is about it", "no_schedule": "its sources have no schedule", "overdue": "the check of its source is too old", "no_web_source": "`brain` cannot fetch its source"}
RESULTS = {"affects_now": "affected now", "affects_upgrade": "with a later upgrade", "unknown": "not known", "not_relevant": "this project does not use the package"}
FITS = {True: "yes", False: "no", None: "not clear"}
FILES = {"damaged": "damaged", "unknown_format": "its format is not known", "too_large": "too large", "link": "a link, not followed", "unreadable": "cannot be read", "partial": "read in part", "read": "read",
         "not_used": "not used, because there is a lock file"}
LINES = {"other_file": "names another file", "address": "an address or a folder", "no_exact_version": "no exact version", "not_understood": "not understood"}


def decisions(cfg: Config) -> list[dict]:
    """The lines of wiki/projects/ with `[decision:: DATE]`, from the files as they are now. A page that is a link is not read."""
    out, root = [], cfg.vault.resolve()
    for p in sorted((root / "wiki/projects").rglob("*.md")):
        if p.resolve() != p or not p.is_file():
            continue
        text, page = p.read_bytes().decode(errors="replace").replace("\r\n", "\n"), p.relative_to(root).as_posix()
        head = re.match(r"---\n(.*?)\n---\n", text, re.S)
        title = (re.search(r"(?m)^title:[ \t]*(.*)$", head[1]) or ["", ""])[1].strip().strip("\"'") if head else ""
        for i, (line, code) in enumerate(fences(text), 1):
            if not code and (found := DECISION.search(bare := CODE_SPAN.sub("", line))):
                since, problem = _moment(found[1])
                words = WIKILINK.sub(lambda m: m[0].partition("|")[2][:-2] or (m[2] or "")[2:] or m[1], claim_text(line))
                words = re.sub(r"(?:\s+clm-[a-z2-7]{8})+$", "", words)  # links at the end only name the claims, and these are shown apart
                out.append({"page": page, "title": title or p.stem, "names": {p.stem.casefold(), title.casefold()}, "line": i, "text": None if SECRET.search(line) else words, "date": found[1].strip()[:20],
                            "since": since, "problem": problem, "claims": list(dict.fromkeys(NAMES.findall(bare)))})
    return out


def _moment(text: str) -> tuple[str, str | None]:
    """The start of this day or minute, by the clock of this computer. Without a clear date, each verdict counts: a change must not be hidden."""
    try:
        at = datetime.fromisoformat(text.strip()).astimezone(UTC) if re.fullmatch(r"\s*\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d)?\s*", text, re.A) else None
    except (ValueError, OverflowError, OSError):
        at = None
    if not at or at > datetime.now(UTC):
        return "", "its date is in the future" if at else "it has no date such as 2026-12-27"
    return at.strftime("%Y-%m-%dT%H:%M:%S.%fZ"), None


def collect(cfg: Config) -> tuple[dict[str, dict], list[dict]]:
    """(name of the file -> data of one project, findings about pages of the user without a registered project)"""
    written = decisions(cfg)
    c = db.open_state(cfg.state)
    try:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")  # all numbers are from one moment
        projects = c.execute("SELECT * FROM project ORDER BY name").fetchall()
        known = {r["name"].casefold() for r in projects}
        lost = {d["page"]: sum(x["page"] == d["page"] for x in written) for d in written if not d["names"] & known}
        shared = _shared(cfg, c) if projects else None
        out = {_file(r): _one(c, r, shared, [d for d in written if r["name"].casefold() in d["names"]]) for r in projects}
        c.execute("ROLLBACK")
    finally:
        c.close()
    return out, [{"severity": "warn", "code": "PROJECT_PAGE_UNKNOWN", "target": page, "detail": f"It has {n} {'decision' if n == 1 else 'decisions'}, but no registered project has the name of this file or its title. See: brain project list"} for page, n in lost.items()]


def _file(r) -> str:
    return "-".join(x for x in ("project", re.sub(r"[^a-z0-9]+", "-", r["name"].lower())[:40].strip("-"), r["project_id"][4:]) if x)


def _shared(cfg: Config, c) -> dict:
    """What is the same for all projects."""
    commit, docs = claims.synced(c), coverage._stored(c)
    old = claims.behind(cfg, c)
    here = {f["claim_id"]: f for f in claims.read(cfg, commit, quotes=False)} if commit and claims._exists(cfg, commit) else {}
    about, tracked = coverage.by_package(c, docs), coverage.tracked(c)
    waiting, confirmed = {}, {}
    for key, rows in candidates.waiting(c).items():
        for x in rows:
            waiting.setdefault(x["change_id"], set()).add(key)
    for r in c.execute("SELECT change_id, claim_id FROM claim_impact_effective JOIN claim USING(claim_id) WHERE basis='human' AND verdict='affected' AND state='under_review'"):
        confirmed.setdefault(r["change_id"], set()).add(r["claim_id"])
    packages, listed = {d["doc_id"]: package for package, mine in about.items() for d in mine}, {}
    for r in c.execute(f"""SELECT e.change_id, e.section, e.to_rev, e.doc_id, v.md_path, d.title, d.sensitivity FROM change_event e JOIN document d USING(doc_id) JOIN revision v ON v.rev_id=e.to_rev
                           WHERE e.section IS NOT NULL AND e.tier NOT IN ('cosmetic','moved') AND NOT {forgotten.gone('v')} ORDER BY e.rowid DESC""").fetchall():
        if package := packages.get(r["doc_id"]):
            listed.setdefault(package, []).append((applicability.change_of(c, r["change_id"]), r))
    private = {r[0] for r in c.execute("SELECT DISTINCT claim_id FROM claim_evidence JOIN revision USING(rev_id) JOIN document USING(doc_id) WHERE sensitivity='private'")}
    claim_packages = {}
    for r in c.execute("SELECT * FROM claim ORDER BY claim_id").fetchall():
        mine = {locks.address(r["subject"])} if r["subject"] else {packages.get(doc) for doc in tracked.get(r["claim_id"], ())}
        claim_packages[r["claim_id"]] = (r, mine - {None})
    return {"at": now(), "old_claims": old, "here": here, "about": about, "waiting": waiting, "confirmed": confirmed, "changes": listed, "private_claims": private, "claims": claim_packages,
            "not_monitored": {x["claim_id"] for x in coverage.monitoring(c, docs, tracked)["not_monitored"]}, "in_use": registry.in_use(c), "private_skills": {r[0] for r in c.execute(PRIVATE)},
            "compare": 0 if old or not commit else len({i for g in comparison.pending(cfg, c).values() for i in g["claims"]}), "unread": _unread(c)}


def _one(c, r, s: dict, written: list[dict]) -> dict:
    last, (named, _, old, unclear) = registry._status(c, r["project_id"]), s["in_use"]
    versions = {x["subject"]: x["version"].split() for x in c.execute("SELECT * FROM project_dependency WHERE project_id=? ORDER BY subject", (r["project_id"],))}
    packages = [{"package": k, "versions": v, "named": None if r["name"] in old + unclear else r["name"] in named.get(k, ()), **{x: y for x, y in coverage.watching(s["about"].get(k, [])).items() if x != "last_checked_at"}} for k, v in versions.items()]
    done = [_decision(c, r, s, d) for d in written]
    keys = [k for k, (x, mine) in s["claims"].items() if x["state"] in claims.ACTIVE and mine & versions.keys()]
    keys += [k for k in dict.fromkeys(k for d in written for k in d["claims"]) if k in s["claims"] and k not in keys]
    return {"at": s["at"], "name": r["name"], "scanned_at": r["scanned_at"], "folder_status": last["folder"], "files": [{"file": f, "status": x} for f, x in last["files"].items() if x != "missing"],
            "not_read": last.get("unread") or {"complete": True, "count": 0, "first": []}, "scan_again": bool(locks.LOCKS.keys() - last["files"].keys()) or r["name"] in old, "packages": packages,
            "changes": _changes(c, r, s, versions), "claims": [_claim(s, k, versions) for k in keys], "skills": _skills(c, r, s, keys), "decisions": done,
            "old_claims": s["old_claims"], "unread": s["unread"], "compare": s["compare"]}


def _name(s: dict, key: str) -> dict:
    """A claim with its place. Its words are left out if one of its sources is private."""
    f = s["here"].get(key)
    return {"claim_id": key, "page": f["page"] if f else None, "text": f["text"] if f and key not in s["private_claims"] and not SECRET.search(f["text"]) else None}


def _claim(s: dict, key: str, versions: dict) -> dict:
    r, mine = s["claims"][key]
    used = [within(p, r["applies"], v) for p in mine & versions.keys() for v in versions[p]] if r["applies"] else []
    fits = None if not used or None in used or len(set(used)) > 1 else used[0]
    return {**_name(s, key), "state": r["state"], "applies": r["applies"], "fits": fits, "monitored": key not in s["not_monitored"] if r["state"] in claims.ACTIVE else None}


def _skills(c, r, s: dict, keys: list[str]) -> list[dict]:
    """The skills that require one of these claims, also in an older form, or that have a question about the code of the project."""
    found = {x[0] for key in keys for x in c.execute(f"{BEFORE} SELECT competency_id FROM f JOIN competency_claim k ON k.claim_id=f.id WHERE k.role='required'", (key,))}
    found |= {x[0] for x in c.execute("SELECT competency_id FROM item WHERE json_extract(rubric,'$.code.project_id')=?", (r["project_id"],))}
    changed = {x[0] for x in c.execute("SELECT competency_id FROM reassessment WHERE status='open' AND reason='external_change'")}
    return [{"competency_id": x["competency_id"], "statement": None if x["competency_id"] in s["private_skills"] else x["statement"], "source_changed": x["competency_id"] in changed}
            for x in c.execute("SELECT competency_id, statement FROM competency WHERE active=1 ORDER BY statement COLLATE NOCASE, competency_id") if x["competency_id"] in found]


def _changes(c, r, s: dict, versions: dict) -> dict:
    """Now: only what a claim still waits for. Later: everything that an upgrade brings. The rest is a number, because nothing in the database says that the user saw it."""
    groups, quiet, answers = {}, {"affects_now": 0, "unknown": 0}, {}
    for package in versions:
        for change, e in s["changes"].get(package, []):
            result = answers[change] = answers.get(change) or registry.answer(c, r, change)
            asks, agreed = s["waiting"].get(e["change_id"], set()), s["confirmed"].get(e["change_id"], set())
            if result["result"] != "affects_upgrade" and not asks | agreed:
                quiet[result["result"]] += 1
                continue
            private = e["sensitivity"] == "private"
            x = groups.setdefault((change, e["to_rev"]), {"package": package, "version": change.since, "result": result["result"], "why": result["why"], "private": private, "rev_id": None if private else e["to_rev"],
                                                          "title": None if private else e["title"], "path": None if private else e["md_path"], "sections": [], "to_decide": set(), "confirmed": set()})
            x["sections"].append(None if private else e["section"])
            x["to_decide"] |= asks
            x["confirmed"] |= agreed
    rows = [x | {k: [_name(s, i) for i in sorted(x[k])] for k in ("to_decide", "confirmed")} for x in groups.values()]
    return {k: [x for x in rows if x["result"] == k] for k in ("affects_now", "affects_upgrade", "unknown")} | {"without_claim": quiet}


def _decision(c, r, s: dict, d: dict) -> dict:
    """A decision needs a new look if the user confirmed a change of one of its claims, or of a newer form of it, after the date of the decision."""
    because, notes, waits = [], [d["problem"]] if d["problem"] else [], {k for v in s["waiting"].values() for k in v}
    for key in d["claims"]:
        if key not in s["claims"]:
            notes.append(f"{key} is not in the list of claims")
            continue
        for x in c.execute(f"""{AFTER} SELECT i.change_id, i.claim_id, i.rationale, i.decided_at, d.sensitivity FROM f JOIN claim_impact_effective i ON i.claim_id=f.id JOIN change_event e USING(change_id) JOIN document d USING(doc_id)
                               WHERE i.basis='human' AND i.verdict='affected' AND i.decided_at>=? ORDER BY i.decided_at""", (key, d["since"])).fetchall():
            answer, private = registry.answer(c, r, applicability.change_of(c, x["change_id"])), x["sensitivity"] == "private" or x["claim_id"] in s["private_claims"]
            because.append({**_name(s, key), "at": x["decided_at"], "release": None if private else release_of(c, x["change_id"])[0], "reason": None if private or SECRET.search(x["rationale"]) else x["rationale"], "result": answer["result"]})
        state = s["claims"][key][0]["state"]
        notes += [f"a source change waits for your verdict on {key}"] if key in waits else []
        notes += [f"{key} is {state}"] if state in ("superseded", "retired") else []
    if not d["claims"]:
        notes.append("it names no claim, so `brain` cannot see a change")
    return {k: d[k] for k in ("page", "title", "line", "text", "date", "claims")} | {"examine_again": because, "notes": notes}


def attention(d: dict) -> list[dict]:
    """What asks for work, the most important first."""
    again, ask = sum(bool(x["examine_again"]) for x in d["decisions"]), {k["claim_id"] for part in ("affects_now", "affects_upgrade", "unknown") for x in d["changes"][part] for k in x["to_decide"]}
    rows = [("decisions", again, "{} to examine again, because you confirmed a change of a claim", ("decision is", "decisions are"), "brain dashboards projects --json"),
            ("changes_now", sum(bool(x["confirmed"]) for x in d["changes"]["affects_now"]), "{} that you confirmed and that this project has now", ("change is there", "changes are there"), "brain change effect"),
            ("to_decide", len(ask), "{} for your verdict on a source change", ("claim waits", "claims wait"), "brain claim list --recheck"),
            ("skills", sum(x["source_changed"] for x in d["skills"]), "{} a new check, because a source changed", ("skill needs", "skills need"), "brain learner recheck list"),
            ("not_read", sum(x["status"] not in ("read", "not_used") for x in d["files"]) + (d["folder_status"] != "found"), "{} not read completely", ("lock file or folder was", "lock files or folders were"), "brain project list")]
    return [{"what": what, "count": n, "text": f"{d['name']}: " + text.format(f"{n} {words[n != 1]}") + ".", "command": command} for what, n, text, words, command in rows if n]


def details(d: dict) -> dict:
    """The complete lists. The headings of a source are only counted here; the page has them as words."""
    short = lambda x: {k: v for k, v in x.items() if k not in ("sections", "path", "result")} | {"sections": len(x["sections"])}
    return {k: d[k] for k in ("name", "scanned_at", "files", "not_read", "packages", "claims", "skills", "decisions")} | {"changes": {k: v if k == "without_claim" else [short(x) for x in v] for k, v in d["changes"].items()}}


def _some(items: list, show, limit: int = SHOWN) -> list[str]:
    return [f"- {show(x)}" for x in items[:limit]] + ([f"- … and {len(items) - limit} more"] if len(items) > limit else [])


def _code(package: str) -> str:
    return f"`{package.removeprefix('pkg:')}`"


def _used(versions: list[str]) -> str:
    return ", ".join("not clear" if v == locks.UNCLEAR else f"`{v}`" for v in versions)


def _link(k: dict) -> str:
    return link(k["page"], k["text"] or k["claim_id"], f"^{k['claim_id']}") if k["page"] else f"`{k['claim_id']}`"


def render(d: dict, copies: list[str]) -> list[str]:
    todo, name = attention(d), plain(d["name"])
    out = [f"# Project: {name}", "", f"Made by `brain dashboards` at {d['at'][:10]} {d['at'][11:16]} UTC. It does not update itself. Do not edit it: the next run replaces it, and keeps your version as a copy.", "", "## Needs attention", ""]
    out += [f"- {plain(x['text'].removeprefix(d['name'] + ': '), 200)} See: `{x['command']}`" for x in todo] or ["Nothing in the stored data asks for work. This does not mean that nothing changed: see \"Not known\"."]
    if copies:
        out += ["", f"You changed this page by hand. {'This copy has' if len(copies) == 1 else 'These copies have'} your text. Move what you need to `notes/`, then delete the copy:", *(f"- {link(x, x)}" for x in copies)]
    return out + ["", *_decisions_part(d), "", *_changes_part(d), "", *_packages_part(d), "", *_claims_part(d), "", *_unknown_part(d)]


def _decisions_part(d: dict) -> list[str]:
    again, other = [x for x in d["decisions"] if x["examine_again"]], [x for x in d["decisions"] if not x["examine_again"]]
    place = lambda x: f"{plain(x['text'], 300) if x['text'] else '(not shown: the line looks like it has a key)'} ({plain(x['date']) or 'no date'}, {link(x['page'], x['title'])}, line {x['line']})"
    notes = lambda x: f". Note: {'; '.join(x['notes'])}" if x["notes"] else ""
    out = ["## Decisions to examine again", ""]
    if again:
        out += ["You confirmed that a source change affects a claim that these decisions name. This does not say that a decision is wrong. If you keep or change it, write the new date in its line. Then it is not here any more.", ""]
        for x in again:
            out += [f"- **Examine again:** {place(x)}{notes(x)}"]
            out += [f"  - {_link(k)}: confirmed {k['at'][:10]}, {plain(k['release']) if k['release'] else 'a private source'}. Your reason: {plain(k['reason'], 200) if k['reason'] else '(not shown)'}. This project: {RESULTS[k['result']]}." for k in x["examine_again"]]
    else:
        out += ["None." if d["decisions"] else "No decision is recorded. Write one as a line in a page of `wiki/projects/` that has the name of this project: `- What you decided, and why. [[page#^clm-…]] [decision:: 2026-12-27]`"]
    return out + (["", "## Other decisions", "", *_some(other, lambda x: place(x) + notes(x), ROWS)] if other else [])


def _changes_part(d: dict) -> list[str]:
    def one(x):
        words = [plain(t, 60) for t in dict.fromkeys(x["sections"]) if t]
        parts = f": {', '.join(words[:3])}{f' and {len(words) - 3} more' if len(words) > 3 else ''}" if words else ""
        state = [f"{text}: {', '.join(map(_link, x[k]))}" for k, text in (("confirmed", "you confirmed it for"), ("to_decide", "waits for your verdict")) if x[k]]
        return f"{_code(x['package'])} {plain(x['version']) if x['version'] else '(version not known)'}, {link(x['path'], x['title'] or x['rev_id']) if x['path'] else '(private source)'}{parts}. {plain(x['why'], 300)}{'. ' + '; '.join(state) if state else ''}"
    x, out = d["changes"], ["## Open changes", ""]
    for key, title in (("affects_now", "This project has the change now"), ("unknown", "Not known if this project has the change"), ("affects_upgrade", "Before you upgrade")):
        if x[key]:
            out += [f"**{title}** ({len(x[key])}):", "", *_some(x[key], one), ""]
    if not any(x[k] for k in RESULTS if k in x):
        out += ["None is known.", ""]
    if n := sum(x["without_claim"].values()):
        out += [f"{n} more changed {'section is' if n == 1 else 'sections are'} in sources about these packages, but no claim waits for {'it' if n == 1 else 'them'}. See: `brain change list`", ""]
    return out[:-1]


def _packages_part(d: dict) -> list[str]:
    clear = all(x["named"] is not None for x in d["packages"])
    rows = [x for x in d["packages"] if not clear or x["named"] or x["watched"]]
    rows.sort(key=lambda x: (not x["named"], not x["watched"], x["package"]))
    out = ["## Packages", "", f"From the lock files, read {d['scanned_at'][:10]}. A new scan needs `brain project scan`."]
    if not d["packages"]:
        return out + ["", "No package is known."]
    out += ["" if clear else "\nA lock file does not say which packages the project names itself, so all are here.\n", *table(["Package", "Version in use", "Watched"], [[_code(x["package"]), _used(x["versions"]), ("yes" if x["changelog"] else "yes, but no changelog: a removal can be missing") if x["watched"] else f"**no**: {WHY[x['why']]}"] for x in rows[:ROWS]])] if rows else []
    if n := len(rows) - ROWS if len(rows) > ROWS else 0:
        out += ["", f"… and {n} more. See: `brain dashboards projects --json`"]
    if n := len(d["packages"]) - len(rows):
        out += ["", f"{n} more {'package comes' if n == 1 else 'packages come'} with these. Nobody watches {'it' if n == 1 else 'them'}."]
    return out


def _claims_part(d: dict) -> list[str]:
    out = ["## Claims and skills", ""]
    if d["claims"]:
        out += [*table(["Claim", "State", "Its versions", "For your version", "Monitored"], [[_link(x), x["state"].replace("_", " "), plain(x["applies"]) if x["applies"] else "not named", FITS[x["fits"]], "yes" if x["monitored"] else "–" if x["monitored"] is None else "**no**"] for x in d["claims"][:ROWS]]), ""]
        out += [f"… and {len(d['claims']) - ROWS} more. See: `brain dashboards projects --json`", ""] if len(d["claims"]) > ROWS else []
    else:
        out += ["No tracked claim is about these packages.", ""]
    if not d["skills"]:
        return out + ["No skill is connected to these claims or to the code of this project."]
    return out + ["Skills that require one of these claims, or that have a question about the code. What you showed is on the page `dashboards/competency.md`.", "",
                  *_some(d["skills"], lambda x: (plain(x["statement"]) if x["statement"] else f"(private) `{x['competency_id']}`") + (": **a source changed, check again**" if x["source_changed"] else ""), ROWS)]


def _unknown_part(d: dict) -> list[str]:
    out = []
    if d["folder_status"] != "found":
        out.append(f"The folder was not read: {'it is a link now' if d['folder_status'] == 'link' else d['folder_status']}. So no version is known.")
    elif not d["files"]:
        out.append("The folder has no lock file that `brain` can read. So no version is known.")
    out += [f"`{x['file']}`: {FILES[x['status']]}." for x in d["files"] if x["status"] != "read"]
    if n := d["not_read"]["count"]:
        out.append(f"{n} {'line' if n == 1 else 'lines'} of `requirements.txt` without a version that is certain: " + ", ".join(f"line {x['line']} ({LINES[x['why']]})" for x in d["not_read"]["first"][:SHOWN]) + (" …" if n > SHOWN else "") + ".")
    if d["scan_again"]:
        out.append("The last scan is from an older version of `brain`, which did not look for all files. Run `brain project scan`.")
    if n := sum(not x["watched"] for x in d["packages"]):
        out.append(f"{n} of {len(d['packages'])} packages are not watched. A change of {'it' if n == 1 else 'them'} is not seen. See: `brain schedule coverage`")
    if n := sum(x["monitored"] is False for x in d["claims"]):
        out.append(f"{n} of these claims {'is' if n == 1 else 'are'} not monitored.")
    out += ["The pages changed after the list of claims was made. Run `brain claim list`, then `brain dashboards`."] if d["old_claims"] else []
    out += [f"New versions of sources that nobody checked against the claims, for all projects: {d['unread']}. See: `brain change list`"] if d["unread"] else []
    out += [f"Claims that nobody compared with the new text of a source, for all projects: {d['compare']}. See: `brain change compare`"] if d["compare"] else []
    return ["## Not known", "", *(f"- {x}" for x in out), "- A lock file does not show if the project uses the part of a package that changed."]
