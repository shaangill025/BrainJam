"""Store one extracted source. Order: blob, raw file, Git commit, SQLite. A stop at any point is repaired by `doctor --repair` or a second run."""
import re
from pathlib import Path

from ..core import db, forgotten
from ..core.config import Config
from ..core.errors import BrainError
from ..core.git import commit_as_brain
from ..core.ids import new_id, now
from ..core.paths import write_atomic
from ..core.revisions import CLOSED, fill_closed, finish_run, parse_raw, read_revision, register_revision, render_raw, scan_raw, sha, start_run
from .address import paper_version, rule, video
from .convert import convert_html
from .fetch import Refused
from .text import canonical_url, normalize, outline


ASKED = "asked"  # the user named this source: it is queued, and no rule of `brain triage` changes that


def doc_id_for(url: str) -> str:
    """`url` is canonical."""
    if url.startswith("https://x.com/i/status/"):
        return "x_" + url.rsplit("/", 1)[1]
    return f"res_{sha(url)[:12]}"


def find_document(c, urls: list[str]) -> str | None:
    """The document that owns one of these addresses. The last address is the most important."""
    for url in reversed(urls):
        row = c.execute("""SELECT COALESCE(d.merged_into, d.doc_id) FROM document d WHERE canonical_url=?1
                           UNION ALL SELECT doc_id FROM document_alias WHERE alias IN (?1, ?2) LIMIT 1""", (url, forgotten.alias(url))).fetchone()
        same = same_source(c, url)
        if row and (not same or c.execute("SELECT kind FROM document WHERE doc_id=?", row[:1]).fetchone()[0]):
            return row[0]
        if same:
            return same[0][0]
    return None


def same_source(c, url: str) -> list[tuple[str, str]]:
    """(document, its address) for each document that is the source at this address by an arXiv or GitHub rule. Documents from before the
    rules keep their address and their ID, so an equal address is not enough. First the ones with text, then the one with the right name."""
    if not (source := rule(url)):
        return []
    rows = c.execute("""SELECT d.canonical_url, t.doc_id, t.kind FROM document d JOIN document t ON t.doc_id=COALESCE(d.merged_into, d.doc_id)
                        WHERE instr(lower(d.canonical_url), ?) ORDER BY t.kind IS NULL, d.canonical_url<>?, d.captured_at, d.rowid""", (source.key, source.name)).fetchall()
    return [(r["doc_id"], r["canonical_url"]) for r in rows if (other := rule(r["canonical_url"])) and other.name == source.name]


def store(cfg: Config, data: bytes, body: str, meta: dict, *, sensitivity: str, steps: tuple = (), etag=None, last_modified=None, triage: str = ASKED, contents: list[str] | None = None,
          asked: str | None = None, doc_id: str | None = None) -> dict:
    """Store one source in one commit. A source that the user asked for enters the synthesis queue."""
    c = db.open_state(cfg.state)
    try:
        run = new_id("run")
        with db.transaction(c):  # one writer: the comparison and the insert cannot be separated
            done = put(cfg, c, data, body, meta, sensitivity=sensitivity, steps=steps, etag=etag, last_modified=last_modified, triage=triage, asked=asked, doc_id=doc_id)
            name = " ".join(meta["title"].split())[:80] if sensitivity == "public" else done["rev_id"]  # the log goes to each remote and is hard to change
            commit = commit_as_brain(cfg.vault, done["paths"], f"acquire: {name}", run, "acquire")
            if commit:
                start_run(c, run, "acquire")
                finish_run(c, run, commit)
    finally:
        c.close()
    return {"contract": "IngestResult/1", "doc_id": done["doc_id"], "rev_id": done["rev_id"], "status": done["status"], "outline": contents or outline(done["body"]),
            "related_pages": _related_pages(cfg.vault, done["doc_id"], meta.get("subject")), "path": done["path"], "title": meta["title"],
            "subject_version": done["subject_version"], "newest_rev": done["newest_rev"], "same_text_as": done["same_text_as"]}


def put(cfg: Config, c, data: bytes, body: str, meta: dict, *, sensitivity: str, doc_id: str | None = None, steps: tuple = (), etag=None, last_modified=None,
        triage: str = ASKED, scan: bool = True, asked: str | None = None) -> dict:
    """Write files and rows for one source, inside the caller's transaction. The caller commits `paths` to Git before the transaction ends.
    `meta` needs kind, origin, canonical_url, title and extractor. `steps` are addresses that led to the final one. `asked` is the
    address as the user gave it: a document from before the arXiv and GitHub rules can have it."""
    body = normalize(body)
    if not body.strip():
        raise BrainError("FILE_EMPTY", "The source has no text", exit_code=2)
    address, blob, version = meta.get("canonical_url"), sha(data), meta.get("subject_version")
    names = [*dict.fromkeys([*steps, address])] if address else []
    asked = [canonical_url(asked, rules=False)] if asked and address and rule(address) and canonical_url(asked) == address else []
    doc_id = doc_id or find_document(c, names + asked) or (doc_id_for(address) if address else f"file_{blob[:12]}")
    forgotten.refuse(c, doc_id)
    meta = {"author": None, "published_at": None, "subject": None, "subject_version": None, **meta, "doc_id": doc_id, "observed_at": now(),
            "body_sha256": sha(body), "blob_sha256": blob, "sensitivity": sensitivity}
    if scan:
        missing, bad = scan_raw(c, cfg.vault, cfg.data, f"*/{doc_id}.r*.md")
        if bad:
            raise BrainError(bad[0]["code"], bad[0]["detail"], bad[0]["target"], 2)
        for m, path in missing:  # an earlier run stopped before the SQLite step
            register_revision(c, m, path)
    last = c.execute("""SELECT r.*, d.sensitivity, d.kind, d.canonical_url FROM revision r JOIN document d USING(doc_id)
                        WHERE doc_id=? ORDER BY seq DESC LIMIT 1""", (doc_id,)).fetchone()
    seq, through = last["seq"] if last else 0, (forgotten.mark(c, doc_id) or {"through": 0})["through"]
    last = last if seq > through else None  # a removed text is not compared with anything, and its number is not used again
    if last and last["sensitivity"] != sensitivity:
        raise BrainError("SENSITIVITY_DIFFERS", f"{doc_id} is stored as {last['sensitivity']}", f"Use --sensitivity {last['sensitivity']}", 4)
    number, before = paper_version(address, version), paper_version(address, last and (last["subject_version"] or _version_in(last["canonical_url"])))
    older = bool(number and before and number < before)
    same = last if last and (last["body_sha256"], last["extractor"]) == (meta["body_sha256"], meta["extractor"]) and (
        version in (None, last["subject_version"]) or number and not last["subject_version"] and before in (None, number)) else None
    if number and not same:  # a version of a paper does not change, so an earlier revision can already have it
        same = c.execute("SELECT * FROM revision WHERE doc_id=? AND subject_version=? AND body_sha256=? AND extractor=? AND seq>? ORDER BY seq DESC", (doc_id, version, meta["body_sha256"], meta["extractor"], through)).fetchone()
    if triage == ASKED:
        c.execute("DELETE FROM job WHERE stage='triage' AND target_id=?", (doc_id,))
        triage = "queued"
    paths = []
    if same:
        rev_id, path, version = same["rev_id"], same["md_path"], same["subject_version"]
        paths.append(path)
        if sensitivity != "public" and not (cfg.data / f"restricted/{rev_id}.md").exists():  # a clone has only the file without text and title
            _write_copy(cfg, {**parse_raw(cfg.vault / path)[0], **{k: meta.get(k) for k in CLOSED}}, body)
    else:
        if last:
            meta |= {"kind": last["kind"], "canonical_url": last["canonical_url"] or (address if sensitivity != "public" else None)}
        other_format = last and rule(address or "") and last["extractor"].split("@")[0] != meta["extractor"].split("@")[0]
        cause = ("first_capture" if not last or older else "reextracted" if other_format or last["blob_sha256"] == blob and last["extractor"] != meta["extractor"] else "source_changed")
        # The newer text first: after a stop between the two files, the last one is still the newer text
        after = [_newest_again(cfg, last, meta["observed_at"])] if older else []
        again = _read_again(cfg, last, meta) if cause == "source_changed" else []
        revisions = [*again, _write_revision(cfg, {**meta, "seq": seq + 1 + len(again), "cause": cause}, body, data), *after]
        for m, p in revisions:
            register_revision(c, m, p)
            paths.append(p)
        rev_id, path = revisions[len(again)][0]["rev_id"], paths[len(again)]
        c.execute("UPDATE document SET triage=?1 WHERE doc_id=?2 AND NOT (?1='indexed' AND triage='queued')", (triage, doc_id))  # an import does not end a choice
    if sensitivity != "public":
        fill_closed(c, cfg.data, doc_id)
    c.execute("UPDATE document SET triage=? WHERE doc_id=? AND triage='skipped'", (triage, doc_id))  # it is wanted after all
    if not older:
        c.execute("UPDATE document SET last_checked_at=?, etag=?, last_modified=? WHERE doc_id=?", (now(), etag, last_modified, doc_id))
    if address:  # also the addresses of linked pages from before the rules
        names = [*dict.fromkeys([*names, *(url for _, url in same_source(c, address))])]
    for name in names:
        # a linked page that was known only by an address that leads here
        c.execute("UPDATE document SET merged_into=?1 WHERE canonical_url=?2 AND doc_id<>?1 AND kind IS NULL AND merged_into IS NULL", (doc_id, name))
        c.execute("""INSERT INTO document_alias SELECT ?1, ?2, 'url', ?3 WHERE NOT EXISTS (SELECT 1 FROM document WHERE canonical_url=?1)
                     ON CONFLICT(alias) DO NOTHING""", (name, doc_id, now()))
        c.execute("UPDATE finding SET status='fixed', decided_by='brain', decided_at=? WHERE rule='fetch' AND target=? AND status='open'", (now(), name))
    # The job of a crawl also collects the links of the page, so it stays until `work` did that. A video has no links, and `work` never requests it.
    c.execute("""UPDATE job SET status='done', updated_at=?1 WHERE stage='fetch' AND status<>'done' AND (input_key='first' OR status='dead' OR ?3)
                 AND (target_id=?2 OR target_id IN (SELECT doc_id FROM document WHERE merged_into=?2))""", (now(), doc_id, bool(address and video(address))))
    newest = c.execute("SELECT rev_id FROM revision WHERE doc_id=? ORDER BY seq DESC LIMIT 1", (doc_id,)).fetchone()[0]
    return {"doc_id": doc_id, "rev_id": rev_id, "path": path, "paths": paths, "body": body, "status": "unchanged" if same else "new_revision" if last else "new_document",
            "subject_version": version, "newest_rev": newest, "same_text_as": _same_text(c, doc_id)}


def _version_in(address: str | None) -> str | None:
    return found.version if address and (found := rule(address)) else None


def _write_revision(cfg: Config, meta: dict, body: str, data: bytes) -> tuple[dict, str]:
    """Files only. Returns the fields and the path for the registry."""
    doc_id, seq, blob = meta["doc_id"], meta["seq"], meta["blob_sha256"]
    rev_id, path = f"{doc_id}.r{seq}", f"raw/{meta['kind']}/{doc_id}.r{seq}.md"
    meta = {**meta, "rev_id": rev_id}
    write_atomic(cfg.data, f"blobs/{blob[:2]}/{blob}", data)
    stored = body
    if meta["sensitivity"] != "public":
        _write_copy(cfg, meta, body)
        stored = f"The text, title, author and address of this {meta['sensitivity']} document are not in the vault.\n"
    write_atomic(cfg.vault, path, render_raw(meta if meta["sensitivity"] == "public" else {**meta, **dict.fromkeys(CLOSED)}, stored))
    return meta, path


def _write_copy(cfg: Config, meta: dict, body: str) -> None:
    write_atomic(cfg.data, f"restricted/{meta['rev_id']}.md", render_raw(meta, body)).chmod(0o600)


def _newest_again(cfg: Config, last, at: str) -> tuple[dict, str]:
    """The user stored an old version of a paper after a newer one. The last revision counts as the present text everywhere, so the newer
    text is written once more, after the old one. The cause says that the source did not change."""
    before, body = read_revision(cfg.vault, cfg.data, last["rev_id"])
    data = (cfg.data / f"blobs/{last['blob_sha256'][:2]}/{last['blob_sha256']}").read_bytes()
    return _write_revision(cfg, {**before, "observed_at": at, "seq": last["seq"] + 2, "cause": "reextracted"}, body, data)


def _read_again(cfg: Config, last, meta: dict) -> list[tuple[dict, str]]:
    """The page changed, and `brain` also reads it in a better way now. Without the old page in the new form, each part that only the better
    reading adds would look like a change of the source."""
    kept = cfg.data / f"blobs/{last['blob_sha256'][:2]}/{last['blob_sha256']}"
    if last["extractor"] == meta["extractor"] or not (last["extractor"].startswith("html@") and meta["extractor"].startswith("html@")) or not kept.is_file():
        return []
    data = kept.read_bytes()
    try:
        found = convert_html(data, last["canonical_url"] or "")
    except Refused:
        return []
    if found["extractor"] == last["extractor"]:
        return []  # the page itself is different
    before = read_revision(cfg.vault, cfg.data, last["rev_id"])[0]
    body = normalize(found["body"])
    return [_write_revision(cfg, {**before, "observed_at": meta["observed_at"], "seq": last["seq"] + 1, "cause": "reextracted", "extractor": found["extractor"], "body_sha256": sha(body)}, body, data)]


SAME = "The same text as "


def _same_text(c, doc_id: str) -> list[dict]:
    """Other sources whose newest text is equal. They stay separate (ADR-0005), and the user hears about it. Posts are left out: two people
    often write the same few words. The review list gets one entry for each later source, which names the first one."""
    me = c.execute("SELECT d.kind, r.body_sha256 AS body FROM document d JOIN revision r USING(doc_id) WHERE doc_id=? ORDER BY seq DESC LIMIT 1", (doc_id,)).fetchone()
    if me["kind"] == "post":
        return []
    group = c.execute(f"""SELECT d.doc_id, d.canonical_url AS url, d.sensitivity FROM revision r JOIN document d USING(doc_id) WHERE r.body_sha256=? AND d.merged_into IS NULL AND d.kind<>'post'
                         AND NOT {forgotten.gone('r')}
                         AND r.seq=(SELECT max(seq) FROM revision x WHERE x.doc_id=d.doc_id) ORDER BY d.captured_at, d.rowid""", (me["body"],)).fetchall()
    first, ids = group[0]["doc_id"], {r["doc_id"] for r in group}
    for f in c.execute("SELECT finding_id, target, detail FROM finding WHERE rule='possible_duplicate' AND status='open' AND (target=? OR detail=?)", (doc_id, SAME + doc_id)).fetchall():
        if not {f["target"], f["detail"].removeprefix(SAME)} <= ids:
            c.execute("UPDATE finding SET status='fixed', decided_by='brain', decided_at=? WHERE finding_id=?", (now(), f["finding_id"]))
    for later in ids - {first} if first == doc_id else {doc_id}:
        c.execute("""INSERT INTO finding(finding_id,rule,target,severity,basis,detail,created_at) VALUES(?,'possible_duplicate',?,'info','deterministic',?,?)
                     ON CONFLICT(rule,target,detail) DO UPDATE SET status='open', decided_by=NULL, decided_at=NULL WHERE status='fixed'""", (new_id("finding"), later, SAME + first, now()))
    return [{"doc_id": r["doc_id"], "url": r["url"] if r["sensitivity"] == "public" else None} for r in group if r["doc_id"] != doc_id][:10]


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


