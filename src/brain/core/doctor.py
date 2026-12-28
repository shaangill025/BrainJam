"""Compare program, configuration, files, Git and SQLite. Changes something only with repair=True."""
import json
import os
import shutil
import sqlite3
import sys
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

from . import db, forgotten
from .config import Config, resolve
from .errors import BrainError
from .git import git
from .revisions import fill_closed, register_revision, scan_raw

CHECKS = []  # other modules add checks here: function(cfg, c, add, repair) -> list of repairs
FOLDERS = ("raw", "wiki", "notes", "learning")


def diagnose(repair: bool = False, cfg: Config | None = None) -> dict:
    findings, done = [], []

    def add(severity, code, detail, target=""):
        findings.append({"severity": severity, "code": code, "target": target, "detail": detail})

    if sys.version_info < (3, 12):
        add("error", "PYTHON_OLD", f"Python {sys.version.split()[0]}; 3.12 or later is required")
    if not hasattr(sqlite3.Connection, "enable_load_extension"):
        add("warn", "PYTHON_NO_EXTENSIONS", "This Python cannot load SQLite extensions. Vectors will not work. Use the Python from uv or Homebrew.")
    if not shutil.which("git"):
        add("error", "GIT_MISSING", "Git is not installed. Vault writes are not possible.")
    cfg = cfg or resolve()
    if not (cfg.data / "brain.toml").exists():
        add("error", "NOT_INITIALIZED", "Run: brain init --vault <folder>", str(cfg.data))
    else:
        _vault(cfg, add)
        _state(cfg, add, findings, done, repair)
    return {"ok": not any(f["severity"] == "error" for f in findings), "vault": str(cfg.vault), "data": str(cfg.data),
            "schema": db.SCHEMA_VERSION, "python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version, "findings": findings, "repaired": done}


def _vault(cfg: Config, add) -> None:
    v = cfg.vault
    if not (v / "SCHEMA.md").exists():
        return add("error", "VAULT_MISSING", "No SCHEMA.md in the vault folder", str(v))
    for name in FOLDERS:
        if not (v / name).is_dir():
            add("error", "FOLDER_MISSING", "Required folder is missing", name)
    root = v.resolve()
    for folder, dirs, files in os.walk(v):
        dirs[:] = [d for d in dirs if d not in (".git", ".obsidian")]
        for name in dirs + files:
            p = os.path.join(folder, name)
            if os.path.islink(p) and not str(os.path.realpath(p)).startswith(str(root) + os.sep):
                add("error", "PATH_OUTSIDE_ROOT", "A symbolic link leaves the vault", os.path.relpath(p, v))
    if not (v / ".git").exists():
        add("error", "GIT_NO_REPOSITORY", "The vault is not a Git repository", str(v))
    elif shutil.which("git") and git(v, "config", "--get", "core.hooksPath", check=False) != ".githooks":
        add("warn", "HOOK_NOT_SET", "The Git hook is not active. Run: brain init --existing")
    if cfg.data.resolve().is_relative_to(root):
        add("error", "DATA_IN_VAULT", "The data folder must be outside the vault", str(cfg.data))


def _state(cfg: Config, add, findings, done, repair) -> None:
    try:
        c = db.open_state(cfg.state)
    except BrainError as e:
        return add("error", e.code.removeprefix("BRAIN_E_"), f"{e.message}. {e.hint}", str(cfg.state))
    except sqlite3.DatabaseError as e:
        return add("error", "STATE_DAMAGED", f"{e}. Restore a backup.", str(cfg.state))
    try:
        result = c.execute("PRAGMA quick_check").fetchone()[0]
        if result != "ok":
            return add("error", "STATE_DAMAGED", result, str(cfg.state))
        for row in c.execute("PRAGMA foreign_key_check"):
            add("error", "STATE_BROKEN_REFERENCE", f"Row {row[1]} points to a missing {row[2]}", row[0])
        missing, raw_findings = scan_raw(c, cfg.vault, cfg.data)
        findings.extend(raw_findings)
        if missing and repair:
            with db.transaction(c):
                for meta, path in missing:
                    register_revision(c, meta, path)
            done += [f"registered {meta['rev_id']}" for meta, _ in missing]
        else:
            for _, path in missing:
                add("error", "RAW_NOT_REGISTERED", "The file is not in the database. Run: brain doctor --repair", path)
        with db.transaction(c) if repair else nullcontext():
            unnamed = fill_closed(c, cfg.data, repair=repair)
        for doc_id in unnamed:
            if repair:
                done.append(f"read the title and address of {doc_id}")
            else:
                add("warn", "TITLE_NOT_REGISTERED", "The title and address of this source are in restricted/, but not in the database. Run: brain doctor --repair", doc_id)
        for extra in CHECKS:
            done += extra(cfg, c, add, repair)
        backup_age(c, add)
        elsewhere = None
        for r in c.execute(f"SELECT rev_id, r.doc_id, md_path, blob_sha256, sensitivity FROM revision r JOIN document USING(doc_id) WHERE NOT {forgotten.gone('r')}").fetchall():
            if r["sensitivity"] != "public" and not (cfg.data / "restricted" / f"{r['rev_id']}.md").exists():
                add("warn", "TEXT_NOT_HERE", "The private text is not present. Restore restricted/ from backup, or ingest the source again.", r["rev_id"])
            if not (cfg.vault / r["md_path"]).exists():
                if elsewhere is None:  # this database can be from a backup that is older than the vault
                    elsewhere = set(git(cfg.vault, "log", "--format=%(trailers:key=Brain-Forgets,valueonly)", check=False).split())
                if r["doc_id"] in elsewhere:
                    add("error", "FORGOTTEN_IN_GIT", f"The history of the vault says that the user removed this source, but this database still has it. Ask the user to run: brain forget {r['doc_id']}", r["rev_id"])
                    continue
                add("error", "RAW_MISSING", "The file is recorded but not present. Restore it from Git.", r["md_path"])
            if not (cfg.data / "blobs" / r["blob_sha256"][:2] / r["blob_sha256"]).exists():
                add("warn", "BLOB_MISSING", "The original bytes are not present. Restore blobs/ from backup.", r["rev_id"])
    finally:
        c.close()


def backup_age(c, add) -> None:
    """Warn when 7 days of work have no copy. A new vault gets no warning."""
    row = c.execute("SELECT value FROM meta WHERE key='last_backup'").fetchone()
    last = json.loads(row[0]) if row else None
    since = last["at"] if last else c.execute("SELECT min(observed_at) FROM revision").fetchone()[0]
    if since and since < (datetime.now(UTC) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ"):
        add("warn", "BACKUP_OLD", f"The last backup is from {since[:10]}. Run: brain backup" if last else "There is no backup. Run: brain backup FOLDER, on another disk")
    if last and last["same_disk"]:
        add("info", "BACKUP_SAME_DISK", "The last backup is on the same disk as your data", last["folder"])
