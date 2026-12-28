"""Registry of documents and revisions. raw/ frontmatter holds every field, so the registry can be filled again from files.
Of a private or licensed source, the CLOSED fields are only in the copy in restricted/, because the vault can be shared."""
import hashlib
import json
import re
import sqlite3
from pathlib import Path

from . import forgotten
from .errors import BrainError
from .ids import now

FIELDS = ("rev_id doc_id kind title author canonical_url published_at observed_at subject subject_version extractor "
          "body_sha256 sensitivity seq cause origin blob_sha256").split()
REQUIRED = "rev_id doc_id kind observed_at extractor body_sha256 sensitivity seq cause origin blob_sha256".split()

CLOSED = ("title", "author", "canonical_url")

FREE_TEXT = {"title", "author", "published_at", "subject", "subject_version", "canonical_url"}  # always quoted, so no value can break the file


def sha(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def render_raw(meta: dict, body: str) -> bytes:
    def show(key):
        value = meta.get(key)
        return "" if value is None else json.dumps(value, ensure_ascii=False) if key in FREE_TEXT else str(value)

    lines = [f"{k}: {show(k)}".rstrip() for k in FIELDS]
    return ("---\n" + "\n".join(lines) + "\n---\n" + body).encode()


def parse_raw(path: Path) -> tuple[dict, str]:
    return parse_text(path.read_bytes().decode(), path.name)


def parse_text(text: str, name: str) -> tuple[dict, str]:
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        raise BrainError("RAW_INVALID", f"{name} has no frontmatter", exit_code=2)
    meta = {}
    for line in m.group(1).splitlines():
        key, _, value = line.partition(":")
        value = value.strip()
        try:
            meta[key] = json.loads(value) if value.startswith('"') else int(value) if key == "seq" else value or None
        except ValueError:
            raise BrainError("RAW_INVALID", f"{name}: {key} cannot be read", exit_code=2)
    return meta, text[m.end():]


def read_revision(vault: Path, data: Path, rev_id: str) -> tuple[dict, str]:
    """The provenance and the full text. Refuses a text that differs from its recorded hash."""
    path = next((vault / "raw").glob(f"*/{rev_id}.md"), None)
    if not path:
        if at := forgotten.when(forgotten.from_file(data / "state.sqlite"), rev_id):
            raise BrainError("SOURCE_FORGOTTEN", f"The user removed {rev_id} on {at}", "Its text is not here any more", 4)
        raise BrainError("REVISION_UNKNOWN", f"No revision {rev_id} in raw/")
    meta, body = parse_raw(path)
    if meta.get("sensitivity") != "public":
        hidden = data / "restricted" / f"{rev_id}.md"
        if not hidden.exists():
            raise BrainError("TEXT_NOT_HERE", f"The text of {rev_id} is not on this computer", exit_code=2)
        meta, body = with_closed(data, meta), parse_raw(hidden)[1]
    if sha(body) != meta.get("body_sha256"):
        raise BrainError("RAW_CHANGED", f"The text of {rev_id} differs from its recorded hash", "Restore the file from Git", 2)
    return meta, body


def with_closed(data: Path, meta: dict) -> dict:
    """The fields of a private or licensed source that its file in the vault does not have. Without the copy they stay empty."""
    copy = data / "restricted" / f"{meta.get('rev_id')}.md"
    if meta.get("sensitivity") == "public" or not copy.is_file():
        return meta
    try:
        full = parse_raw(copy)[0]
    except (BrainError, UnicodeDecodeError):
        return meta  # a damaged copy must not stop the check of the others
    return {**meta, **{k: full.get(k) for k in CLOSED if meta.get(k) is None}}


def fill_closed(c: sqlite3.Connection, data: Path, doc_id: str | None = None, repair: bool = True) -> list[str]:
    """Documents that were registered while their copy was away, for example from a clone. Returns their IDs."""
    found = {}
    for r in c.execute(f"""SELECT r.rev_id, r.doc_id, d.sensitivity FROM revision r JOIN document d USING(doc_id) WHERE d.sensitivity<>'public' AND d.kind IS NOT NULL
                           AND d.title IS NULL AND d.canonical_url IS NULL AND d.doc_id=COALESCE(?, d.doc_id) AND NOT {forgotten.gone('r')} ORDER BY r.seq""", (doc_id,)).fetchall():
        full = with_closed(data, {"rev_id": r["rev_id"], "sensitivity": r["sensitivity"]})
        if any(full.get(k) for k in ("title", "canonical_url")):
            found[r["doc_id"]] = full
    for doc_id, full in found.items() if repair else ():
        c.execute("""UPDATE document SET title=:title, author=:author, canonical_url=(SELECT :canonical_url WHERE NOT EXISTS (SELECT 1 FROM document WHERE canonical_url=:canonical_url))
                     WHERE doc_id=:doc_id""", {**full, "doc_id": doc_id})
    return list(found)


def register_revision(c: sqlite3.Connection, meta: dict, md_path: str) -> None:
    c.execute("""INSERT INTO document(doc_id,kind,origin,canonical_url,title,author,published_at,sensitivity,subject,captured_at)
        VALUES(:doc_id,:kind,:origin,:canonical_url,:title,:author,:published_at,:sensitivity,:subject,:observed_at)
        ON CONFLICT(doc_id) DO UPDATE SET kind=excluded.kind, origin=excluded.origin, canonical_url=excluded.canonical_url, title=excluded.title, author=excluded.author,
        published_at=excluded.published_at, sensitivity=excluded.sensitivity, subject=COALESCE(excluded.subject, document.subject) WHERE document.kind IS NULL""", meta)  # a linked page gets its details
    c.execute("""INSERT INTO revision(rev_id,doc_id,seq,cause,blob_sha256,body_sha256,extractor,md_path,subject_version,observed_at)
        VALUES(:rev_id,:doc_id,:seq,:cause,:blob_sha256,:body_sha256,:extractor,:md_path,:subject_version,:observed_at)""", {**meta, "md_path": md_path})


def scan_raw(c: sqlite3.Connection, vault: Path, data: Path, pattern: str = "*/*.md") -> tuple[list[tuple[dict, str]], list[dict]]:
    """Return (files that are not registered yet, findings)."""
    known = {r["rev_id"]: r["body_sha256"] for r in c.execute("SELECT rev_id, body_sha256 FROM revision")}
    missing, findings, removed = [], [], forgotten.marks(c)
    for p in sorted((vault / "raw").glob(pattern)):
        rel = p.relative_to(vault).as_posix()
        if p.name == "NOTICE.md":
            continue
        try:
            meta, body = parse_raw(p)
        except (BrainError, UnicodeDecodeError):
            findings.append({"severity": "error", "code": "RAW_INVALID", "target": rel, "detail": "No readable provenance fields"})
            continue
        if (mark := removed.get(p.stem.rpartition(".r")[0])) and forgotten.when(removed, p.stem):
            if mark["state"] != "open":  # `doctor` reports an open one
                findings.append({"severity": "error", "code": "RAW_FORGOTTEN", "target": rel, "detail": f"The user removed this source, but its file is here again, for example from Git. Ask the user to run: brain forget {p.stem.rpartition('.r')[0]}"})
            continue
        absent = [k for k in REQUIRED if meta.get(k) in (None, "")]
        if absent or p.stem != meta["rev_id"]:
            findings.append({"severity": "error", "code": "RAW_INVALID", "target": rel, "detail": f"Missing {absent}" if absent else "File name differs from rev_id"})
        elif meta["sensitivity"] == "public" and sha(body) != meta["body_sha256"] or known.get(meta["rev_id"], meta["body_sha256"]) != meta["body_sha256"]:
            findings.append({"severity": "error", "code": "RAW_CHANGED", "target": rel, "detail": "The text differs from its recorded hash. Restore the file from Git."})
        elif meta["rev_id"] not in known:
            missing.append((with_closed(data, {k: meta.get(k) for k in FIELDS}), rel))
    missing.sort(key=lambda x: (x[0]["doc_id"], x[0]["seq"]))
    return missing, findings


def start_run(c: sqlite3.Connection, run_id: str, op: str) -> None:
    c.execute("INSERT INTO run(run_id,op,actor,started_at) VALUES(?,?,'brain',?)", (run_id, op, now()))


def finish_run(c: sqlite3.Connection, run_id: str, commit: str | None) -> None:
    c.execute("UPDATE run SET status='committed', ended_at=?, result_commit=? WHERE run_id=?", (now(), commit, run_id))
