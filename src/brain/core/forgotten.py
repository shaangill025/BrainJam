"""Sources that the user removed on purpose. `brain forget` writes the mark, and every command that stores or reads a source respects it.

The mark is one row in `meta`: `forgotten:<doc_id>` with the time, the last revision that was removed (`through`) and a state:
`open` (the removal was confirmed and is not complete), `done`, or `allowed` (the user wants the source again). Revisions up to `through` stay
removed for ever, also after the source came back: a new text gets a new number."""
import hashlib
import json
import re
import sqlite3
from pathlib import Path

from . import db
from .errors import BrainError

KEY = "forgotten:"


def gone(table: str) -> str:
    """An SQL condition: this row of `revision` was removed."""
    return f"EXISTS (SELECT 1 FROM meta mark WHERE mark.key='{KEY}'||{table}.doc_id AND {table}.seq<=json_extract(mark.value,'$.through'))"


def marks(c) -> dict[str, dict]:
    return {r[0].removeprefix(KEY): json.loads(r[1]) for r in c.execute("SELECT key, value FROM meta WHERE key GLOB ?", (KEY + "*",))}


def mark(c, doc_id: str) -> dict | None:
    row = c.execute("SELECT value FROM meta WHERE key=?", (KEY + doc_id,)).fetchone()
    return json.loads(row[0]) if row else None


def write(c, doc_id: str, value: dict) -> None:
    c.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (KEY + doc_id, json.dumps(value)))


def blocked(found: dict | None) -> bool:
    return bool(found) and found["state"] != "allowed"


def alias(address: str) -> str:
    """The address itself is removed. Its hash is sufficient to know it again."""
    return "sha256:" + hashlib.sha256(address.encode()).hexdigest()


def error(doc_id: str, found: dict) -> BrainError:
    if found["state"] == "open":
        return BrainError("FORGET_UNFINISHED", f"The removal of {doc_id} is not complete", "Run: brain doctor --repair", 4)
    return BrainError("SOURCE_FORGOTTEN", f"The user removed {doc_id} on {found['at'][:10]}",
                      f"Only the user decides to take it back: brain forget {doc_id} --allow. Then ingest or import it again.", 4)


def refuse(c, doc_id: str | None) -> None:
    """Stop if this source must not come back."""
    if doc_id and blocked(found := mark(c, doc_id)):
        raise error(doc_id, found)


def from_file(state: Path) -> dict[str, dict]:
    """For commands that read only files. Without a usable database nobody knows, and the other messages of these commands remain."""
    if not state.exists():
        return {}
    try:
        c = db.connect(state)
        try:
            return marks(c)
        finally:
            c.close()
    except sqlite3.Error:
        return {}


def when(found: dict[str, dict], rev_id: str) -> str | None:
    """The date on which this revision was removed."""
    m = re.fullmatch(r"(.+)\.r(\d+)", rev_id)
    x = found.get(m[1]) if m else None
    return x["at"][:10] if x and (int(m[2]) <= x["through"] or blocked(x)) else None
