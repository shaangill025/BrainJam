"""The folders that the user registered, and the package versions of the last scan. No other folder is ever read.

One row of `project_dependency` holds all versions of a package and the lock files that have it, with a space between them. The result of the last scan is one row in `meta`:
`project:<id>`. A scan replaces everything, so a lock file that cannot be read now leaves no old versions."""
import json
import os
import re
from pathlib import Path

from ..core import dashboards, db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import new_id, now
from . import locks
from .versions import Change, classify

STATUS, MAP = "project:", "package:"


def add(cfg: Config, folder: Path, name: str | None = None) -> dict:
    folder = folder.expanduser()
    if not folder.is_dir():
        raise BrainError("FOLDER_MISSING", f"No folder {folder}", "Name the folder that has the lock file")
    root = os.path.realpath(folder)
    name = os.path.basename(root) if name is None else name
    if not re.fullmatch(r"\S(.{0,78}\S)?", name) or not name.isprintable() or re.fullmatch(r"prj-[a-z2-7]{8}", name):
        raise BrainError("USAGE", "This name is not usable: 1 to 80 characters on one line, and not like an ID", "Give another one with --name")
    c = db.open_state(cfg.state)
    try:
        found = locks.scan(root)
        with db.transaction(c):
            for r in c.execute("SELECT * FROM project").fetchall():
                if r["name"] == name or r["root_ref"] == root or os.path.exists(r["root_ref"]) and os.path.samefile(r["root_ref"], root):
                    raise BrainError("PROJECT_EXISTS", f"{r['name']} is registered already", "Read it again with: brain project scan. Another folder with the same name needs --name", 4)
            key = new_id("project")
            c.execute("INSERT INTO project(project_id,name,root_ref) VALUES(?,?,?)", (key, name, root))
            _store(c, key, found)
    finally:
        c.close()
    return report(cfg, [key])


def scan(cfg: Config, names: list[str]) -> dict:
    c = db.open_state(cfg.state)
    try:
        for r in _named(c, names):
            found = locks.scan(r["root_ref"])
            with db.transaction(c):
                if c.execute("SELECT 1 FROM project WHERE project_id=?", (r["project_id"],)).fetchone():  # not removed in the meantime
                    _store(c, r["project_id"], found)
    finally:
        c.close()
    return report(cfg, names)


def _store(c, key: str, found: tuple) -> None:
    folder, files, rows, direct, unread = found
    c.execute("DELETE FROM project_dependency WHERE project_id=?", (key,))
    c.executemany("INSERT INTO project_dependency(project_id,subject,version,source_file) VALUES(?,?,?,?)", [(key, *r) for r in rows])
    c.execute("UPDATE project SET scanned_at=? WHERE project_id=?", (now(), key))
    c.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (STATUS + key, json.dumps({"folder": folder, "files": files, "direct": direct, "unread": unread})))


def _named(c, names: list[str]) -> list:
    rows = c.execute("SELECT * FROM project ORDER BY name").fetchall()
    for name in names:
        if not any(name in (r["project_id"], r["name"]) for r in rows):
            raise BrainError("PROJECT_UNKNOWN", f"No project {name[:80]}", "List them with: brain project list")
    return [r for r in rows if not names or r["project_id"] in names or r["name"] in names]


def _status(c, key: str) -> dict:
    return json.loads(c.execute("SELECT value FROM meta WHERE key=?", (STATUS + key,)).fetchone()[0])


def report(cfg: Config, names: list[str] = (), packages: bool = False) -> dict:
    c = db.open_state(cfg.state)
    try:
        out = []
        for r in _named(c, list(names)):
            last = _status(c, r["project_id"])
            found = c.execute("SELECT * FROM project_dependency WHERE project_id=? ORDER BY subject", (r["project_id"],)).fetchall()
            out.append({"project_id": r["project_id"], "name": r["name"], "folder": r["root_ref"], "folder_status": last["folder"], "scanned_at": r["scanned_at"],
                        "files": [{"file": f, "status": s, "packages": sum(f in x["source_file"].split() for x in found), **({"not_read": last["unread"]} if f == locks.WEAK and last.get("unread") else {})} for f, s in last["files"].items()],
                        **({"packages": [{"package": x["subject"], "versions": x["version"].split(), "file": x["source_file"].split()[0], "files": x["source_file"].split()} for x in found]} if packages else {})})
        return {"contract": "ProjectList/1", "ok": True, "projects": out, "mappings": [{"source": k, "package": v} for k, v in sorted(mappings(c).items())]}
    finally:
        c.close()


def in_use(c) -> tuple[dict[str, list[str]], int, list[str], list[str]]:
    """(package -> the projects that name it themselves, how many other packages come with them, projects that were read before `brain` stored this,
    projects whose lock file does not say it)"""
    named, others, old, unclear = {}, set(), [], []
    for r in _named(c, []):
        last, rows = _status(c, r["project_id"]), c.execute("SELECT subject, source_file FROM project_dependency WHERE project_id=? ORDER BY subject", (r["project_id"],)).fetchall()
        direct, files = last.get("direct", {}), {f for x in rows for f in x["source_file"].split()}
        if files - direct.keys():
            old.append(r["name"])
        elif any(all(direct[f] is None for f in x["source_file"].split()) for x in rows):
            unclear.append(r["name"])
        for x in rows:
            mine = [direct[f] for f in x["source_file"].split() if direct.get(f)]
            if any(x["subject"] in m["named"] for m in mine):
                named.setdefault(x["subject"], []).append(r["name"])
            elif mine and not any(x["subject"] in m["own"] for m in mine):
                others.add(x["subject"])
    return named, len(others - named.keys()), old, unclear


def remove(cfg: Config, name: str) -> dict:
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            r = _named(c, [name])[0]
            left = dashboards.drop(cfg, f"project-*{r['project_id'][4:]}*.md")  # its page has the names of the project and its packages
            c.execute("DELETE FROM project_dependency WHERE project_id=?", (r["project_id"],))
            c.execute("DELETE FROM project WHERE project_id=?", (r["project_id"],))
            c.execute("DELETE FROM meta WHERE key=?", (STATUS + r["project_id"],))
    finally:
        c.close()
    return report(cfg) | {"removed": r["name"], **({"pages_left": left} if left else {})}


def mappings(c) -> dict[str, str]:
    """What the user said: a subject or a document ID, and its package."""
    return {r[0].removeprefix(MAP): r[1] for r in c.execute("SELECT key, value FROM meta WHERE key GLOB ?", (MAP + "*",))}


def set_mapping(c, source: str, package: str | None) -> None:
    if package is None:
        if not c.execute("DELETE FROM meta WHERE key=?", (MAP + source,)).rowcount:
            raise BrainError("MAPPING_UNKNOWN", f"Nothing was said about {source[:80]}", "List them with: brain project list")
        return
    if not (exact := locks.address(package)):
        raise BrainError("PACKAGE_UNKNOWN", f"{package[:80]} is not the name of a package", "Use pkg:pypi/NAME or pkg:npm/NAME")
    c.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (MAP + source, exact))


def applicability(c, change: Change) -> list[dict]:
    """The answer for each registered project, from the last scan."""
    return [answer(c, r, change) for r in c.execute("SELECT * FROM project ORDER BY name").fetchall()]


def answer(c, r, change: Change) -> dict:
    """The answer for one project. `file` is the lock file that it comes from."""
    row = c.execute("SELECT version, source_file FROM project_dependency WHERE project_id=? AND subject=?", (r["project_id"], change.package)).fetchone()
    versions, last, ecosystem = row["version"].split() if row else [], _status(c, r["project_id"]), (change.package or "pkg:")[4:].partition("/")[0]
    files = {f: s for f, s in last["files"].items() if locks.LOCKS[f][0] == ecosystem}
    result, why = classify(change, locks.LANGUAGES.get(ecosystem, ""), files, versions)
    if last["folder"] != "found" and change.package:
        why = f"the folder is {'a link now' if last['folder'] == 'link' else last['folder']}"
    file = row["source_file"].split()[0] if row else next((f for f, s in files.items() if s not in ("missing", "not_used")), None)
    return {"project_id": r["project_id"], "name": r["name"], "result": result, "versions": versions, "file": file, "scanned_at": r["scanned_at"], "why": why}
