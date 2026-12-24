"""Copy the vault and the data folder, check a copy, and restore it.

FOLDER/files/<aa>/<sha256>      each file once, shared by all snapshots
FOLDER/snapshots/<time>/        state.sqlite, vault.bundle (all Git history), brain.toml, manifest.json, SHA256SUMS

A snapshot gets its name only when it is complete. A restore writes only to new or empty folders. Copies are not encrypted."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from . import db
from .config import Config
from .doctor import diagnose
from .errors import BrainError
from .git import activate, git
from .ids import now
from .paths import safe_path, write_atomic
from .revisions import sha

SINGLE = ("state.sqlite", "vault.bundle", "brain.toml", "manifest.json")
NAME = re.compile(r"\d{8}T\d{6}Z(-\d+)?")


def backup(cfg: Config, folder: Path | None = None) -> tuple[dict, int]:
    target = _target(cfg, folder)
    findings, cache, added = [], {}, [0, 0]
    with _one_backup(cfg):
        c = _open(cfg)
        partial = None
        try:
            (target / "snapshots").mkdir(parents=True, exist_ok=True)
            _private(target, 0o700)
            for old in (target / "snapshots").glob(".partial-*"):
                if time.time() - old.stat().st_mtime > 86400:  # left by a stop; a younger one can belong to another computer
                    shutil.rmtree(old)
            _collect(cfg, target, cache, added, [])  # most of the copying, while other commands can still write
            partial = Path(tempfile.mkdtemp(dir=target / "snapshots", prefix=".partial-"))
            _begin(c)  # now no brain command can write, so the database, Git and the files agree
            try:
                at = now()
                _copy_state(cfg.state, partial / "state.sqlite")
                head = git(cfg.vault, "rev-parse", "HEAD")
                branch = git(cfg.vault, "symbolic-ref", "--quiet", "--short", "HEAD", check=False) or None
                git(cfg.vault, "bundle", "create", "--quiet", str(partial / "vault.bundle"), "HEAD", "--all")
                files = _collect(cfg, target, cache, added, findings)
            finally:
                c.execute("ROLLBACK")
            shutil.copyfile(cfg.data / "brain.toml", partial / "brain.toml")
            manifest = {"contract": "BackupManifest/1", "created_at": at, "schema": db.SCHEMA_VERSION, "vault": str(cfg.vault), "head": head, "branch": branch, "files": files}
            (partial / "manifest.json").write_text(json.dumps(manifest, indent=0))
            (partial / "SHA256SUMS").write_text("".join(f"{_hash(partial / n)[0]}  {n}\n" for n in SINGLE))
            for p in partial.iterdir():
                _private(p, 0o600)
                _sync(p)
            name = _publish(partial, target / "snapshots", at)
            partial = None
            same_disk = os.stat(target).st_dev == os.stat(cfg.data).st_dev
            c.execute("INSERT INTO meta VALUES('last_backup',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (json.dumps({"at": at, "folder": str(target), "snapshot": name, "same_disk": same_disk}),))
        finally:
            c.close()
            if partial:
                shutil.rmtree(partial, ignore_errors=True)
    if same_disk:
        findings.append(_finding("warn", "BACKUP_SAME_DISK", str(target), "This copy is on the same disk as your data. It does not help if the disk fails."))
    bad = any(f["severity"] == "error" for f in findings)
    return {"contract": "BackupResult/1", "ok": not bad, "folder": str(target), "snapshot": name, "files": len(files), "files_added": added[0], "bytes_added": added[1], "findings": findings}, 2 if bad else 0


def verify(cfg: Config, folder: Path | None = None, snapshot: str | None = None) -> tuple[dict, int]:
    """Read every byte of one snapshot. Changes nothing."""
    target = _target(cfg, folder, new=False)
    name = _choose(target, snapshot)
    manifest, findings = _inspect(target, name)
    return {"contract": "BackupResult/1", "ok": not findings, "folder": str(target), "snapshot": name, "files": len(manifest["files"]) if manifest else 0, "findings": findings}, 2 if findings else 0


def list_snapshots(cfg: Config, folder: Path | None = None) -> dict:
    target = _target(cfg, folder, new=False)
    return {"contract": "BackupList/1", "folder": str(target), "snapshots": _names(target)}


def restore(folder: Path, cfg: Config, *, vault_given: bool, snapshot: str | None = None, keep_vault: bool = False) -> tuple[dict, int]:
    """Check the whole snapshot, build the folders beside their final place, then rename them."""
    folder = folder.expanduser().absolute()
    name = _choose(folder, snapshot)
    manifest, findings = _inspect(folder, name)
    if findings:
        raise BrainError("BACKUP_DAMAGED", f"{name}: {findings[0]['target']}: {findings[0]['detail']}", "Nothing was changed. Use --snapshot with another name from: brain backup FOLDER --list", 2)
    vault = cfg.vault if vault_given else Path(manifest["vault"])
    a, b = cfg.data.resolve(), vault.resolve()
    if a.is_relative_to(b) or b.is_relative_to(a):
        raise BrainError("DATA_IN_VAULT", "The data folder and the vault must be separate folders")
    if keep_vault and not ((vault / "SCHEMA.md").exists() and (vault / ".git").exists()):
        raise BrainError("VAULT_MISSING", f"{vault} has no SCHEMA.md and Git repository", "Clone the vault first, or omit --keep-vault")
    for path in [cfg.data] if keep_vault else [cfg.data, vault]:
        if path.is_symlink() or path.exists() and (not path.is_dir() or any(path.iterdir())):
            raise BrainError("RESTORE_NOT_EMPTY", f"{path} is not empty. Nothing was changed.", "Rename that folder first, or choose others with --vault and --data-dir. Add --keep-vault to restore only the data folder.", 4)
    snap, made = folder / "snapshots" / name, []
    try:
        data_new = _beside(cfg.data, made)
        data_new.chmod(0o700)
        shutil.copyfile(snap / "state.sqlite", data_new / "state.sqlite")
        write_atomic(data_new, "brain.toml", _settings((snap / "brain.toml").read_text(), vault))
        _put(folder, manifest, "data", data_new)
        db.migrate(data_new / "state.sqlite")
        if not keep_vault:
            vault_new = _beside(vault, made)
            _git_history(snap / "vault.bundle", vault_new, manifest)
            _put(folder, manifest, "vault", vault_new)
            os.replace(vault_new, vault)
            made.remove(vault_new)
        try:
            os.replace(data_new, cfg.data)
            made.remove(data_new)
        except OSError:
            if not keep_vault:
                os.replace(vault, vault_new)  # both folders or none
                made.append(vault_new)
            raise
    finally:
        for p in made:
            shutil.rmtree(p, ignore_errors=True)
    kept = _missing_personal(folder, manifest, vault) if keep_vault else []
    cfg = Config(vault, cfg.data)
    for private in ("personal/sessions", "dashboards"):
        (vault / private).mkdir(parents=True, exist_ok=True)
    activate(cfg.vault, cfg.data)
    report = diagnose(repair=True, cfg=cfg)
    return {"contract": "RestoreResult/1", "ok": report["ok"], "snapshot": name, "restored_to": manifest["created_at"], "vault": str(vault), "data": str(cfg.data), "files": len(manifest["files"]),
            "registered": len(report["repaired"]), "kept": kept, "note": f"Database records made after {manifest['created_at']} are not in this backup.", "findings": report["findings"]}, 0 if report["ok"] else 2


# ---- places

def _target(cfg: Config, folder: Path | None, new: bool = True) -> Path:
    default = cfg.data / "backups" / "full"
    target = (folder or (Path(cfg.backup) if cfg.backup else default)).expanduser().absolute()
    if new:
        if target == default:
            default.parent.mkdir(parents=True, exist_ok=True)
        real = target.resolve()
        if real.is_relative_to(cfg.vault.resolve()) or real != default.resolve() and real.is_relative_to(cfg.data.resolve()):
            raise BrainError("BACKUP_FOLDER", f"{target} is inside the vault or the data folder", "Choose a folder on another disk")
        if not target.parent.is_dir():
            raise BrainError("BACKUP_FOLDER", f"{target.parent} does not exist", "Connect the disk, or make the folder first")
        if target.exists() and not (target / "snapshots").is_dir() and (not target.is_dir() or any(target.iterdir())):
            raise BrainError("BACKUP_FOLDER", f"{target} holds other files. Nothing was changed.", f"Use a new folder, for example {target / 'brain-backup'}", 4)
    return target


def _names(folder: Path) -> list[str]:
    root = folder / "snapshots"
    if not root.is_dir():
        raise BrainError("BACKUP_NOT_FOUND", f"No backup in {folder}", "Connect the disk, or give the folder that you used for: brain backup FOLDER")
    names = [p.name for p in root.iterdir() if NAME.fullmatch(p.name)]
    return sorted(names, key=lambda n: (n[:16], int(n[17:] or 0)))


def _choose(folder: Path, snapshot: str | None) -> str:
    names = _names(folder)
    if not names or snapshot and snapshot not in names:
        raise BrainError("BACKUP_NOT_FOUND", f"No complete snapshot {snapshot or ''} in {folder}".replace("  ", " "), f"Available: {', '.join(names[-5:]) or 'none'}")
    return snapshot or names[-1]


def _publish(partial: Path, root: Path, at: str) -> str:
    base = datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y%m%dT%H%M%SZ")
    n, name = 1, base
    while (root / name).exists():
        n, name = n + 1, f"{base}-{n}"
    os.rename(partial, root / name)
    return name


def _beside(path: Path, made: list) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    made.append(Path(tempfile.mkdtemp(dir=path.parent, prefix=".brain-restore-")))
    made[-1].chmod(0o755)
    return made[-1]


# ---- make a snapshot

@contextmanager
def _one_backup(cfg: Config):
    (cfg.data / "locks").mkdir(exist_ok=True)
    with open(cfg.data / "locks" / "backup", "a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise BrainError("BACKUP_RUNNING", "Another backup is running", exit_code=4, retryable=True)
        yield


def _open(cfg: Config) -> sqlite3.Connection:
    try:
        c = db.open_state(cfg.state)
        c.execute("PRAGMA busy_timeout=60000")  # a large import can hold the database for some time
        return c
    except sqlite3.DatabaseError as e:
        raise BrainError("STATE_DAMAGED", f"{e}", "Older snapshots are unchanged. Restore one of them.", 2)


def _begin(c) -> None:
    try:
        c.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as e:
        raise BrainError("STATE_BUSY", f"Another command uses the database: {e}", "Try again later", 4, True)


def _copy_state(source: Path, to: Path) -> None:
    """The copy must be sound, or there is no snapshot."""
    old, new = sqlite3.connect(source), sqlite3.connect(to)
    try:
        old.backup(new)
        new.execute("PRAGMA journal_mode=DELETE")  # one complete file, without -wal
        result = new.execute("PRAGMA integrity_check").fetchone()[0]
    except sqlite3.DatabaseError as e:
        result = str(e)
    finally:
        old.close()
        new.close()
    if result != "ok":
        raise BrainError("STATE_DAMAGED", result, "Older snapshots are unchanged. Restore one of them.", 2)


def _collect(cfg: Config, target: Path, cache: dict, added: list, findings: list) -> list[dict]:
    """Copy new files and return the list of all files. `cache` avoids a second read of a file that did not change."""
    rows = []
    for area, root, tops in (("vault", cfg.vault, None), ("data", cfg.data, ("blobs", "restricted"))):
        def unreadable(e, root=root):
            findings.append(_finding("error", "FILE_NOT_COPIED", os.path.relpath(e.filename, root), f"The folder cannot be read: {e.strerror}"))

        for path in _walk(root, tops, unreadable):
            rel = path.relative_to(root).as_posix()
            try:
                if path.is_symlink():
                    findings.append(_finding("warn", "LINK_NOT_COPIED", rel, "Symbolic links are not in the backup"))
                    continue
                s = path.stat()
                key = (str(path), s.st_mtime_ns, s.st_size, s.st_ino)
                if key not in cache:
                    cache[key] = _save(path, target, path.name if rel.startswith("blobs/") else None, added)
                digest, size = cache[key]
            except FileNotFoundError:
                continue  # deleted a moment ago
            except (OSError, ValueError) as e:
                findings.append(_finding("error", "FILE_NOT_COPIED", rel, str(e) if isinstance(e, ValueError) else e.strerror or "cannot be read"))
                continue
            rows.append({"area": area, "path": rel, "sha256": digest, "size": size, "mode": s.st_mode & 0o777, "mtime_ns": s.st_mtime_ns})
    return rows


def _walk(root: Path, tops: tuple | None, unreadable):
    for top in [root / t for t in tops if (root / t).exists()] if tops else [root]:
        for folder, dirs, files in os.walk(top, onerror=unreadable):
            here = Path(folder)
            if here == root:
                dirs[:] = [d for d in dirs if d not in (".git", "dashboards")]  # Git is in the bundle; dashboards are made again
            yield from (here / d for d in dirs if (here / d).is_symlink())
            yield from (here / f for f in sorted(files) if not f.startswith(".tmp-") and f != ".DS_Store")


def _save(path: Path, target: Path, expected: str | None, added: list) -> tuple[str, int]:
    """Copy a file under the name of its content. `expected` is the hash that a stored original must have."""
    size = path.stat().st_size
    if expected and _has(target, expected, size):
        return expected, size
    digest, size = _hash(path)
    if expected and digest != expected:
        raise ValueError("The stored original is damaged: its content does not match its name")
    if _has(target, digest, size):
        return digest, size
    folder = target / "files" / digest[:2]
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-")
    os.close(fd)
    try:
        digest, size = _hash(path, Path(tmp))  # the file can change between two reads; the name must fit the copy
        final = target / "files" / digest[:2] / digest
        final.parent.mkdir(exist_ok=True)
        os.replace(tmp, final)
    finally:
        Path(tmp).unlink(missing_ok=True)
    added[0] += 1
    added[1] += size
    return digest, size


def _has(target: Path, digest: str, size: int) -> bool:
    p = target / "files" / digest[:2] / digest
    return p.is_file() and p.stat().st_size == size


def _hash(path: Path, copy: Path | None = None) -> tuple[str, int]:
    h, size = hashlib.sha256(), 0
    with open(path, "rb") as f, open(copy or os.devnull, "wb") as out:
        while part := f.read(1 << 20):
            h.update(part)
            size += len(part)
            if copy:
                out.write(part)
        if copy:
            out.flush()
            os.fsync(out.fileno())
    return h.hexdigest(), size


def _sync(path: Path) -> None:
    with open(path, "rb") as f:
        os.fsync(f.fileno())


def _private(path: Path, mode: int) -> None:
    try:
        path.chmod(mode)
    except OSError:
        pass  # some external disks have no permissions


def _finding(severity: str, code: str, target: str, detail: str) -> dict:
    return {"severity": severity, "code": code, "target": target, "detail": detail}


# ---- read a snapshot

def _inspect(folder: Path, name: str) -> tuple[dict | None, list[dict]]:
    snap, findings = folder / "snapshots" / name, []

    def damaged(target, detail):
        findings.append(_finding("error", "BACKUP_DAMAGED", target, detail))

    try:
        sums = dict(reversed(line.split("  ", 1)) for line in (snap / "SHA256SUMS").read_text().splitlines())
    except (OSError, ValueError):
        sums = {}
    for part in SINGLE:
        try:
            if _hash(snap / part)[0] != sums.get(part):
                damaged(f"snapshots/{name}/{part}", "The content changed after the backup")
        except OSError:
            damaged(f"snapshots/{name}/{part}", "The file is missing or cannot be read")
    if findings:
        return None, findings
    manifest = json.loads((snap / "manifest.json").read_text())
    if manifest["schema"] > db.SCHEMA_VERSION or manifest["contract"] != "BackupManifest/1":
        raise BrainError("SCHEMA_NEWER", "This backup was made by a newer brain", "Install a newer brain", 4)
    for digest in sorted({f["sha256"] for f in manifest["files"]}):
        path = folder / "files" / digest[:2] / digest
        try:
            if _hash(path)[0] != digest:
                damaged(f"files/{digest[:2]}/{digest}", "The content changed after the backup. Delete this file, then run brain backup again.")
        except OSError:
            damaged(f"files/{digest[:2]}/{digest}", "The file is missing or cannot be read. Run brain backup again.")
    return manifest, findings


# ---- restore

def _settings(text: str, vault: Path) -> bytes:
    line = f"vault_path = {json.dumps(str(vault))}"
    changed, n = re.subn(r"(?m)^\s*vault_path\s*=.*$", lambda _: line, text, count=1)
    return (changed if n else f"{line}\n{text}").encode()


def _git_history(bundle: Path, to: Path, manifest: dict) -> None:
    git(to, "init", "--quiet", "-b", manifest["branch"] or "main")
    git(to, "fetch", "--quiet", "--update-head-ok", str(bundle), "+refs/*:refs/*", *([] if manifest["branch"] else ["HEAD"]))
    if not manifest["branch"]:
        git(to, "update-ref", "--no-deref", "HEAD", manifest["head"])
    if git(to, "rev-parse", "HEAD") != manifest["head"]:
        raise BrainError("BACKUP_DAMAGED", "The Git history does not contain the recorded commit", exit_code=2)
    git(to, "read-tree", "HEAD")  # changes that were not committed stay visible as changes


def _put(folder: Path, manifest: dict, area: str, root: Path) -> None:
    for f in manifest["files"]:
        if f["area"] == area:
            _put_one(folder, f, root)


def _put_one(folder: Path, f: dict, root: Path) -> None:
    if f["path"].split("/")[0].lower() == ".git":
        raise BrainError("PATH_OUTSIDE_ROOT", f"{f['path']} is not permitted in a backup")
    path = safe_path(root, f["path"])
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(folder / "files" / f["sha256"][:2] / f["sha256"], path)
    path.chmod(f["mode"])
    os.utime(path, ns=(f["mtime_ns"], f["mtime_ns"]))


def _missing_personal(folder: Path, manifest: dict, vault: Path) -> list[str]:
    """personal/ is not in Git, so a clone does not have it. Add absent files and keep present ones. Return the present ones that differ."""
    differ = []
    for f in manifest["files"]:
        if f["area"] == "vault" and f["path"].startswith("personal/"):
            path = safe_path(vault, f["path"])
            if not path.exists():
                _put_one(folder, f, vault)
            elif sha(path.read_bytes()) != f["sha256"]:
                differ.append(f["path"])
    return differ
