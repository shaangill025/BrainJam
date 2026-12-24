import re
import sqlite3
from contextlib import contextmanager
from importlib import resources
from pathlib import Path

from .errors import BrainError
from .ids import now


def migrations() -> list[tuple[int, str]]:
    files = [f for f in resources.files("brain.core.migrations").iterdir() if re.match(r"\d{4}_.*\.sql$", f.name)]
    return sorted((int(f.name[:4]), f.read_text()) for f in files)


SCHEMA_VERSION = migrations()[-1][0]


def connect(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(path, isolation_level=None, timeout=5)
    c.row_factory = sqlite3.Row
    for pragma in ("busy_timeout=5000", "journal_mode=WAL", "foreign_keys=ON", "recursive_triggers=ON"):
        c.execute(f"PRAGMA {pragma}")
    return c


def version(c: sqlite3.Connection) -> int:
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone():
        return 0
    row = c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    return int(row[0]) if row else 0


def migrate(path: Path) -> dict:
    """Forward only. A database with data is copied before the first change. Each step is one transaction."""
    path.parent.mkdir(parents=True, exist_ok=True)
    c = connect(path)
    try:
        start, backup = version(c), None
        _refuse_newer(start)
        pending = [m for m in migrations() if m[0] > start]
        if pending and start:
            backup = path.parent / "backups" / f"state-v{start}-{now().replace(':', '')}.sqlite"
            backup.parent.mkdir(exist_ok=True)
            copy = sqlite3.connect(backup)
            c.backup(copy)
            copy.close()
        for number, sql in pending:
            body = "\n".join(line for line in sql.splitlines() if not line.startswith("PRAGMA"))
            try:
                c.executescript(f"BEGIN IMMEDIATE;\n{body}\n;COMMIT;")
            except sqlite3.Error as e:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                raise BrainError("MIGRATION_FAILED", f"Migration {number}: {e}", f"Nothing changed. Backup: {backup}", 4)
        return {"from": start, "to": version(c), "backup": str(backup) if backup else None}
    finally:
        c.close()


def _refuse_newer(found: int) -> None:
    if found > SCHEMA_VERSION:
        raise BrainError("SCHEMA_NEWER", f"The database has schema {found}; this program knows {SCHEMA_VERSION}", "Install a newer brain", 4)


def open_state(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise BrainError("STATE_MISSING", f"No database at {path}", "Run: brain init, or restore a backup", 4)
    c = connect(path)
    found = version(c)
    if found != SCHEMA_VERSION:
        c.close()
        _refuse_newer(found)
        raise BrainError("SCHEMA_OLD", f"The database has schema {found}", "Run: brain migrate", 4)
    return c


@contextmanager
def transaction(c: sqlite3.Connection):
    c.execute("BEGIN IMMEDIATE")
    try:
        yield c
    except BaseException:
        c.execute("ROLLBACK")
        raise
    c.execute("COMMIT")
