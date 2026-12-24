"""Store one extracted source. Order: blob, raw file, Git commit, SQLite. A stop at any point is repaired by `doctor --repair` or a second run."""
import re
from pathlib import Path

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.git import commit_as_brain
from ..core.ids import new_id, now
from ..core.paths import write_atomic
from ..core.revisions import finish_run, register_revision, render_raw, scan_raw, sha, start_run
from .text import normalize, outline


def doc_id_for(url: str) -> str:
    """`url` is canonical."""
    if url.startswith("https://x.com/i/status/"):
        return "x_" + url.rsplit("/", 1)[1]
    return f"res_{sha(url)[:12]}"


def find_document(c, urls: list[str]) -> str | None:
    """The document that owns one of these canonical addresses. The last address is the most important."""
    for url in reversed(urls):
        row = c.execute("""SELECT COALESCE(d.merged_into, d.doc_id) FROM document d WHERE canonical_url=?1
                           UNION ALL SELECT doc_id FROM document_alias WHERE alias=?1 LIMIT 1""", (url,)).fetchone()
        if row:
            return row[0]
    return None


def store(cfg: Config, data: bytes, body: str, meta: dict, *, sensitivity: str, steps: tuple = (), etag=None, last_modified=None, triage: str = "queued", contents: list[str] | None = None) -> dict:
    """Store one source in one commit. A source that the user asked for enters the synthesis queue."""
    c = db.open_state(cfg.state)
    try:
        run = new_id("run")
        with db.transaction(c):  # one writer: the comparison and the insert cannot be separated
            done = put(cfg, c, data, body, meta, sensitivity=sensitivity, steps=steps, etag=etag, last_modified=last_modified, triage=triage)
            commit = commit_as_brain(cfg.vault, [done["path"]], f"acquire: {' '.join(meta['title'].split())[:80]}", run, "acquire")
            if commit:
                start_run(c, run, "acquire")
                finish_run(c, run, commit)
    finally:
        c.close()
    return {"contract": "IngestResult/1", "doc_id": done["doc_id"], "rev_id": done["rev_id"], "status": done["status"], "outline": contents or outline(done["body"]),
            "related_pages": _related_pages(cfg.vault, done["doc_id"], meta.get("subject")), "path": done["path"], "title": meta["title"]}


def put(cfg: Config, c, data: bytes, body: str, meta: dict, *, sensitivity: str, doc_id: str | None = None, steps: tuple = (), etag=None, last_modified=None,
        triage: str = "queued", scan: bool = True) -> dict:
    """Write files and rows for one source, inside the caller's transaction. The caller commits `path` to Git before the transaction ends.
    `meta` needs kind, origin, canonical_url, title and extractor. `steps` are addresses that led to the final one."""
    body = normalize(body)
    if not body.strip():
        raise BrainError("FILE_EMPTY", "The source has no text", exit_code=2)
    address, blob, version = meta.get("canonical_url"), sha(data), meta.get("subject_version")
    names = [*dict.fromkeys([*steps, address])] if address else []
    doc_id = doc_id or find_document(c, names) or (doc_id_for(address) if address else f"file_{blob[:12]}")
    meta = {"author": None, "published_at": None, "subject": None, "subject_version": None, **meta, "doc_id": doc_id, "observed_at": now(),
            "body_sha256": sha(body), "blob_sha256": blob, "sensitivity": sensitivity}
    if scan:
        missing, bad = scan_raw(c, cfg.vault, f"*/{doc_id}.r*.md")
        if bad:
            raise BrainError(bad[0]["code"], bad[0]["detail"], bad[0]["target"], 2)
        for m, path in missing:  # an earlier run stopped before the SQLite step
            register_revision(c, m, path)
    last = c.execute("""SELECT r.*, d.sensitivity, d.kind, d.canonical_url FROM revision r JOIN document d USING(doc_id)
                        WHERE doc_id=? ORDER BY seq DESC LIMIT 1""", (doc_id,)).fetchone()
    if last and last["sensitivity"] != sensitivity:
        raise BrainError("SENSITIVITY_DIFFERS", f"{doc_id} is stored as {last['sensitivity']}", f"Use --sensitivity {last['sensitivity']}", 4)
    same = bool(last) and (last["body_sha256"], last["extractor"]) == (meta["body_sha256"], meta["extractor"]) and version in (None, last["subject_version"])
    if same:
        rev_id, path = last["rev_id"], last["md_path"]
    else:
        seq = last["seq"] + 1 if last else 1
        if last:
            meta |= {"kind": last["kind"], "canonical_url": last["canonical_url"]}
        rev_id, path = f"{doc_id}.r{seq}", f"raw/{meta['kind']}/{doc_id}.r{seq}.md"
        cause = "first_capture" if not last else "reextracted" if last["blob_sha256"] == blob and last["extractor"] != meta["extractor"] else "source_changed"
        meta |= {"rev_id": rev_id, "seq": seq, "cause": cause}
        write_atomic(cfg.data, f"blobs/{blob[:2]}/{blob}", data)
        stored = body
        if sensitivity != "public":
            write_atomic(cfg.data, f"restricted/{rev_id}.md", render_raw(meta, body)).chmod(0o600)
            stored = f"The text of this {sensitivity} document is not in the vault.\n"
        write_atomic(cfg.vault, path, render_raw(meta, stored))
        register_revision(c, meta, path)
        c.execute("UPDATE document SET triage=? WHERE doc_id=?", (triage, doc_id))
    c.execute("UPDATE document SET triage=? WHERE doc_id=? AND triage='skipped'", (triage, doc_id))  # it is wanted after all
    c.execute("UPDATE document SET last_checked_at=?, etag=?, last_modified=? WHERE doc_id=?", (now(), etag, last_modified, doc_id))
    for name in names:
        # a linked page that was known only by an address that leads here
        c.execute("UPDATE document SET merged_into=?1 WHERE canonical_url=?2 AND doc_id<>?1 AND kind IS NULL AND merged_into IS NULL", (doc_id, name))
        c.execute("""INSERT INTO document_alias SELECT ?1, ?2, 'url', ?3 WHERE NOT EXISTS (SELECT 1 FROM document WHERE canonical_url=?1)
                     ON CONFLICT(alias) DO NOTHING""", (name, doc_id, now()))
        c.execute("UPDATE finding SET status='fixed', decided_by='brain', decided_at=? WHERE rule='fetch' AND target=? AND status='open'", (now(), name))
    c.execute("""UPDATE job SET status='done', updated_at=?1 WHERE stage='fetch' AND status<>'done'
                 AND (target_id=?2 OR target_id IN (SELECT doc_id FROM document WHERE merged_into=?2))""", (now(), doc_id))
    return {"doc_id": doc_id, "rev_id": rev_id, "path": path, "body": body, "status": "unchanged" if same else "new_revision" if last else "new_document"}


def refuse(cfg: Config, url: str, status: str, reason: str) -> dict:
    """Record why a page was not stored. No document and no revision."""
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            c.execute("""INSERT INTO finding(finding_id,rule,target,severity,basis,detail,created_at) VALUES(?,'fetch',?,'warn','deterministic',?,?)
                         ON CONFLICT(rule,target,detail) DO UPDATE SET status='open', decided_by=NULL, decided_at=NULL""", (new_id("finding"), url, f"{status}: {reason}", now()))
            doc_id = find_document(c, [url]) or doc_id_for(url)
    finally:
        c.close()
    return {"contract": "IngestResult/1", "doc_id": doc_id, "rev_id": None, "status": status, "reason": reason}


def _related_pages(vault: Path, doc_id: str, subject: str | None) -> list[str]:
    hits = []
    for p in sorted((vault / "wiki").glob("*/*.md")):
        text = p.read_text(errors="replace")
        if doc_id in text or subject and re.search(re.escape(subject) + r"(?![\w.-])", text):
            hits.append(p.relative_to(vault).as_posix())
    return hits


