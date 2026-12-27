"""index.sqlite is a copy that can always be deleted. `ready` brings it up to date before each search."""
import json
import os
import re
import sqlite3
import tempfile
from importlib import resources
from pathlib import Path

from ..core import db, forgotten
from ..core.config import Config
from ..core.errors import BrainError
from ..core.revisions import read_revision
from .chunks import chunks

RULES = "1"  # change this when the rules for passages, words or tables change; each index is then made again


def ready(cfg: Config, progress=lambda text: None) -> tuple[sqlite3.Connection, list[dict]]:
    path = cfg.data / "index.sqlite"
    for last in (False, True):
        try:
            if not _usable(path):
                rebuild(cfg, progress)
            c = _connect(path)
            return c, _update(cfg, c, progress)
        except sqlite3.DatabaseError as e:
            if isinstance(e, sqlite3.OperationalError) and "locked" in str(e):
                raise BrainError("INDEX_BUSY", "Another command updates the index", "Try again in a minute", 4, True)
            if last:
                raise BrainError("INDEX_FAILED", f"The index cannot be made: {e}", "Use wiki/index.md and file search", 3)
            path.unlink(missing_ok=True)  # damaged; it holds nothing that is not elsewhere


def rebuild(cfg: Config, progress=lambda text: None) -> dict:
    """Build beside the old index, then replace it. Searches use the old one until then."""
    fd, name = tempfile.mkstemp(dir=cfg.data, prefix=".index-")  # only the user can read it: it contains private text
    os.close(fd)
    tmp = Path(name)
    try:
        c = _connect(tmp)
        try:
            c.executescript(resources.files("brain.retrieve").joinpath("index.sql").read_text())
            c.execute("INSERT INTO index_meta VALUES('rules',?)", (RULES,))
            skipped = _update(cfg, c, progress)
            pages, sources = (c.execute("SELECT count(*) FROM owner WHERE layer=?", (x,)).fetchone()[0] for x in ("wiki", "evidence"))
            passages = c.execute("SELECT count(*) FROM chunk").fetchone()[0]
        finally:
            c.close()
        os.replace(tmp, cfg.data / "index.sqlite")
    finally:
        tmp.unlink(missing_ok=True)
        Path(name + "-journal").unlink(missing_ok=True)
    return {"contract": "RebuildResult/1", "pages": pages, "sources": sources, "passages": passages, "findings": skipped}


def _connect(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(path, isolation_level=None, timeout=60)
    c.row_factory = sqlite3.Row
    return c


def _usable(path: Path) -> bool:
    if not path.exists():
        return False
    c = _connect(path)
    try:
        row = c.execute("SELECT value FROM index_meta WHERE key='rules'").fetchone()
        return bool(row) and row[0] == RULES
    except sqlite3.OperationalError as e:
        if "locked" in str(e):
            raise
        return False
    finally:
        c.close()


def _update(cfg: Config, c: sqlite3.Connection, progress) -> list[dict]:
    """Read only what is new or changed. Return what cannot be searched, and why."""
    seen = _state_stamp(cfg)  # taken before the database is read, so a later change is never missed
    row = c.execute("SELECT value FROM index_meta WHERE key='state'").fetchone()
    skipped = c.execute("SELECT 1 FROM owner WHERE stamp LIKE 'skipped|%' LIMIT 1").fetchone()
    same = bool(row) and row[0] == seen and not skipped  # no brain command wrote since the last search
    want = _pages(cfg.vault) if same else {**_pages(cfg.vault), **_revisions(cfg)}
    have = dict(c.execute("SELECT owner_id, stamp FROM owner WHERE ? OR layer='wiki'", (not same,)).fetchall())
    gone, new = have.keys() - want.keys(), [k for k in want if have.get(k) != want[k]["stamp"]]
    if gone or new or not same:
        if len(new) > 500:
            progress(f"Preparing {len(new)} texts for search ...")
        c.execute("BEGIN IMMEDIATE")
        try:
            for owner in [*gone, *new]:
                c.execute("DELETE FROM chunk WHERE owner_id=?", (owner,))
                c.execute("DELETE FROM owner WHERE owner_id=?", (owner,))
            for owner in new:
                _add(cfg, c, owner, want[owner])
            c.execute("INSERT INTO index_meta VALUES('state',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (seen,))
            c.execute("COMMIT")
        except BaseException:
            c.execute("ROLLBACK")
            raise
    return [{"severity": "warn", "code": "NOT_SEARCHABLE", "target": r["owner_id"], "detail": r["stamp"].split("|", 1)[1]}
            for r in c.execute("SELECT owner_id, stamp FROM owner WHERE stamp LIKE 'skipped|%' ORDER BY owner_id")]


def _state_stamp(cfg: Config) -> str:
    found = []
    for name in ("state.sqlite", "state.sqlite-wal"):
        try:
            s = (cfg.data / name).stat()
            found.append((s.st_mtime_ns, s.st_size, s.st_ino) if s.st_size else None)
        except FileNotFoundError:
            found.append(None)
    return json.dumps(found)


def _pages(vault: Path) -> dict[str, dict]:
    found = {}
    for p in sorted((vault / "wiki").glob("*/**/*.md")):
        rel = p.relative_to(vault).as_posix()
        if p.is_file() and inside(p, vault) and not rel.startswith(("wiki/index/", "wiki/log/")):
            s = p.stat()
            found[rel] = {"stamp": f"{s.st_mtime_ns}|{s.st_size}|{s.st_ino}"}
    return found


def inside(page: Path, vault: Path) -> bool:
    """A link in wiki/ may not lead out of the vault, or to what the application or the user keeps about the learner."""
    real, root = page.resolve(), vault.resolve()
    return real.is_relative_to(root) and real.relative_to(root).parts[0] not in ("personal", "dashboards")


def _revisions(cfg: Config) -> dict[str, dict]:
    state = db.open_state(cfg.state)
    try:
        rows = state.execute(f"""SELECT r.rev_id, r.doc_id, r.md_path, r.body_sha256, r.observed_at, r.seq=max(r.seq) OVER (PARTITION BY r.doc_id) AS is_latest,
                                d.kind, d.title, d.subject, d.canonical_url, d.sensitivity FROM revision r JOIN document d USING(doc_id) WHERE d.triage<>'skipped' AND NOT {forgotten.gone('r')}""").fetchall()
    finally:
        state.close()
    return {r["rev_id"]: {**dict(r), "stamp": json.dumps([r["body_sha256"], r["is_latest"], r["title"], r["kind"], r["subject"], r["canonical_url"], r["sensitivity"]])} for r in rows}


def _add(cfg: Config, c: sqlite3.Connection, owner: str, row: dict) -> None:
    stamp, context, text = row["stamp"], "", ""
    if "doc_id" in row:
        values = {"layer": "evidence", "group_id": row["doc_id"], "kind": row["kind"] or "web", "title": row["title"] or "", "subject": row["subject"], "dated": row["observed_at"][:10], "status": None,
                  "url": row["canonical_url"], "path": row["md_path"], "sensitivity": row["sensitivity"], "is_latest": row["is_latest"]}
        try:
            text = read_revision(cfg.vault, cfg.data, owner)[1]
        except BrainError as e:
            stamp = f"skipped|{e.message}"  # never equal to the wanted stamp, so the next search tries again
        except (OSError, UnicodeDecodeError):
            stamp = "skipped|The file cannot be read"
    else:
        try:
            meta, text = page(cfg.vault / owner)
        except (OSError, UnicodeDecodeError):
            meta, stamp = {}, "skipped|The file cannot be read"
        context = " ".join(filter(None, (meta.get("summary"), meta.get("aliases"))))
        values = {"layer": "wiki", "group_id": owner, "kind": meta.get("type") or "page", "title": meta.get("title") or Path(owner).stem, "subject": meta.get("subjects"), "dated": meta.get("updated"),
                  "status": meta.get("status"), "url": None, "path": owner, "sensitivity": "public", "is_latest": 1}
    values |= {"owner_id": owner, "stamp": stamp}
    c.execute(f"INSERT INTO owner({','.join(values)}) VALUES({','.join('?' * len(values))})", list(values.values()))
    c.executemany("INSERT INTO chunk(owner_id,seq,title,heading,context,locator,start_char,end_char,body) VALUES(?,?,?,?,?,?,?,?,?)",
                  [(owner, i, values["title"], s.path, context if i == 0 else "", s.locator, a, b, text[a:b]) for i, (s, a, b) in enumerate(chunks(text))])


def page(path: Path) -> tuple[dict, str]:
    """Simple properties and the text of a wiki page."""
    text = path.read_bytes().decode().replace("\r\n", "\n")
    head = re.match(r"---\n(.*?)\n---\n", text, re.S)
    meta = {k: v.strip().strip("\"'") for k, v in re.findall(r"^([\w-]+):[ \t]*(.*)$", head.group(1), re.M)} if head else {}
    return meta, text[head.end():] if head else text
