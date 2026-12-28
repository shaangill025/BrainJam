"""Import many items at once from the file or the output of another tool. `brain` reads what the tool produced. It never installs a
tool, never signs in for one, and never asks one for credentials. Each reader gives SourceItem/1 objects, so storage is the same for all."""
import json
import os
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from ..core import db, forgotten
from ..core.config import Config
from ..core.errors import BrainError
from ..core.git import commit_as_brain
from ..core.ids import new_id, now
from ..core.revisions import finish_run, register_revision, scan_raw, sha, start_run
from .address import rule
from .clipper import read_clips
from .local import TEXT
from .store import doc_id_for, find_document, put
from .text import canonical_url, normalize
from .xarchive import read_xarchive

EXTRACTOR = "item@1"
REMOVED = "removed by the user with brain forget"
OTHER_TEXT = "stored before from another place; that text stays"
MAX_FILE = 500_000_000
GROUP = 250  # items in one commit and one transaction; a stop loses at most one group
RELATIONS = {"links_to", "quotes", "replies_to", "part_of"}
KINDS = {"post", "web", "video", "pdf", "book", "repo", "note", "changelog"}
TEXT_FIELDS = ("platform_id", "url", "text", "title", "author", "published_at", "captured_at")


class Skip(Exception):
    """One item that cannot be stored. The message is the reason in the report."""


def import_items(cfg: Config, source: Path | None, *, tool: str | None = None, sensitivity: str = "public", dry_run: bool = False) -> tuple[dict, int]:
    name, records, notes = _read(cfg, source, tool)
    skipped, items, seen = Counter(), [], set()
    for data, item in records:
        try:
            if isinstance(item, Skip):
                raise item
            item = _checked(item)
            key = _name(item), _version(item)
            if key in seen:
                raise Skip("the same item is in the file twice")
            seen.add(key)
            items.append((data, item))
        except Skip as e:
            skipped[str(e)] += 1
    if not items and not skipped:
        raise BrainError("IMPORT_EMPTY", f"{name} gave no items", exit_code=2)
    c = db.open_state(cfg.state)
    try:
        report = _preview(c, items, skipped) if dry_run else _write(cfg, c, name, items, sensitivity, skipped)
    finally:
        c.close()
    return {"contract": "ImportResult/1", "tool": name, "dry_run": dry_run, "items": len(items), **report, "skipped": dict(+skipped), "notes": [] if name == "clipper" and sensitivity == "private" else notes}, 0


# ---- readers

def _read(cfg: Config, source: Path | None, tool: str | None):
    if tool:
        if tool not in cfg.tools:
            raise BrainError("TOOL_UNKNOWN", f"No [tools.{tool}] in brain.toml", f"Known: {', '.join(cfg.tools) or 'none'}. Only the user should add a tool, because it runs with the user's rights.")
        return tool, _lines(_run_tool(tool, cfg.tools[tool], source)), []
    if source is None:
        raise BrainError("USAGE", "Give a file, or --tool with a tool from brain.toml")
    source = source.expanduser()
    if source.is_dir():
        clips, skipped, problems = read_clips(cfg, source, MAX_FILE)
        records = [*clips, *((b"", Skip(why)) for why, n in skipped.items() for _ in range(n))]
        return "clipper", records, [f"Not stored: {x}" for x in problems[:10]] + ([f"Not stored: {len(problems) - 10} more"] if len(problems) > 10 else [])
    if not source.is_file():
        raise BrainError("FILE_NOT_FOUND", f"No file at {source}")
    if source.stat().st_size > MAX_FILE:
        raise BrainError("FILE_TOO_LARGE", f"More than {MAX_FILE} bytes")
    data = source.read_bytes()
    try:
        whole = json.loads(data)
    except (ValueError, RecursionError):
        whole = None
    if isinstance(whole, dict) and "export_metadata" in whole and "bookmarks" in whole:
        records, notes = read_xarchive(whole, Skip)
        return "xarchive", records, notes
    if b"SourceItem/1" not in data.lstrip()[:2_000_000].split(b"\n")[0]:
        raise BrainError("FORMAT_UNSUPPORTED", f"{source.name} is not a known export", "Supported: an xarchive JSON export, or SourceItem/1 lines. For another format, use --tool with a converter.")
    return "source-items", _lines(data), []


def _lines(data: bytes):
    for line in data.split(b"\n"):
        if line.strip():
            try:
                yield line, json.loads(line)
            except (ValueError, RecursionError):
                yield line, Skip("not valid JSON")


def _run_tool(name: str, command: list[str], source: Path | None) -> bytes:
    wants = any("{file}" in part for part in command)
    if wants != (source is not None):
        raise BrainError("USAGE", f"{name} {'needs a file' if wants else 'does not take a file'}", "The command in brain.toml shows this with {file}")
    if source is not None:
        source = source.expanduser().absolute()
        if not source.is_file():
            raise BrainError("FILE_NOT_FOUND", f"No file at {source}")
        command = [part.replace("{file}", str(source)) for part in command]
    # The tool gets no other variables, so keys in the shell do not reach it by accident
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR") if k in os.environ}
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            code = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err, env=env, timeout=900).returncode
        except subprocess.TimeoutExpired:
            raise BrainError("TOOL_FAILED", f"{name} did not finish in 15 minutes", "Nothing was stored", 3)
        except OSError as e:
            raise BrainError("TOOL_FAILED", f"{name} cannot start: {e.strerror}", f"Command: {command[0]}", 3)
        if code:
            err.seek(0)
            last = err.read().decode(errors="replace").strip().splitlines()[-1:] or ["no message"]
            raise BrainError("TOOL_FAILED", f"{name} stopped with code {code}: {last[0][:300]}", "Nothing was stored", 3)
        if out.seek(0, 2) > MAX_FILE:
            raise BrainError("FILE_TOO_LARGE", f"{name} gave more than {MAX_FILE} bytes", exit_code=3)
        out.seek(0)
        return out.read()


# ---- one item

def _checked(item) -> dict:
    if not isinstance(item, dict) or item.get("contract") != "SourceItem/1":
        raise Skip("not a SourceItem/1 object")
    if any(not isinstance(item.get(k) or "", str) for k in TEXT_FIELDS):
        raise Skip("a field has the wrong type")
    if not re.fullmatch(r"[a-z]{1,16}", str(item.get("origin"))) or item["origin"] in ("res", "file"):
        raise Skip("origin is missing or not valid")
    if not item.get("captured_at"):
        raise Skip("captured_at is missing")
    lists = {k: item.get(k) if isinstance(item.get(k), list) else [] for k in ("links", "collections")}
    item = {**item, **lists, "extractor": TEXT if item["origin"] == "clipper" else EXTRACTOR, "kind": item.get("kind") or ("post" if item.get("platform_id") else "web"), "address": None}
    if item["kind"] not in KINDS:
        raise Skip("kind is not known")
    if item.get("url"):
        try:
            item["address"] = canonical_url(item["url"])
        except BrainError:
            raise Skip("url is not a web address")
    elif not (item.get("platform_id") and (item.get("text") or "").strip()):
        raise Skip("no url, and no platform_id with text")
    return item


def _name(item: dict) -> str:
    number = item.get("platform_id")
    if not number:
        return doc_id_for(item["address"])
    return f"{item['origin']}_{number if re.fullmatch(r'[A-Za-z0-9]{1,64}', number) else sha(number)[:12]}"


def _version(item: dict) -> str | None:
    found = rule(item["url"]) if item["address"] else None
    return found.version if found else None


def _links(item: dict):
    """Give (canonical address, relation, context). A bad link is left out; the item keeps its text."""
    for link in item["links"]:
        if isinstance(link, dict) and isinstance(link.get("url"), str) and link.get("relation") in RELATIONS:
            try:
                address = canonical_url(link["url"])
            except BrainError:
                continue
            if address != item["address"]:
                yield address, link["relation"], str(link.get("context") or item.get("text") or "")[:300]


# ---- database

def _preview(c, items, skipped: Counter) -> dict:
    removed = [x for x in items if forgotten.blocked(forgotten.mark(c, _find(c, x[1])))]
    if removed:
        skipped[REMOVED] += len(removed)
        items = [x for x in items if x not in removed]
    links = {address for _, item in items for address, _, _ in _links(item)}
    same = [x for x in items if not _other_text(c, x[1])]
    items, skipped[OTHER_TEXT] = same, skipped[OTHER_TEXT] + len(items) - len(same)
    known = sum(bool(c.execute(f"SELECT 1 FROM revision r WHERE doc_id=? AND NOT {forgotten.gone('r')}", (_find(c, item),)).fetchone()) for _, item in items)
    sites = Counter(urlsplit(a).hostname for a in links)
    return {"already_stored": known, "links": len(links), "new_links": sum(find_document(c, [a]) is None for a in links), "top_sites": dict(sites.most_common(10))}


def _other_text(c, item: dict) -> bool:
    """A clip is only a part of a page, as the user saw it. It must not become the newest text of a page that `brain` downloaded or that the user saved."""
    if item["origin"] != "clipper":
        return False
    row = c.execute(f"""SELECT d.origin, r.extractor, r.body_sha256 AS body FROM document d JOIN revision r USING(doc_id) WHERE doc_id=? AND NOT {forgotten.gone('r')} ORDER BY seq DESC LIMIT 1""", (_find(c, item),)).fetchone()
    return bool(row) and (row["origin"], row["extractor"]) != ("clipper", TEXT) and (row["extractor"], row["body"]) != (TEXT, sha(normalize(item["text"])))


def _find(c, item: dict) -> str:
    if not item.get("platform_id"):
        return find_document(c, [item["address"], canonical_url(item["url"], rules=False)]) or _name(item)
    row = c.execute("SELECT COALESCE(merged_into, doc_id) FROM document WHERE doc_id=?", (_name(item),)).fetchone()
    return row[0] if row else item["address"] and find_document(c, [item["address"]]) or _name(item)


def _write(cfg: Config, c, tool: str, items, sensitivity: str, skipped: Counter) -> dict:
    counts, twins = Counter(), []
    for start in range(0, len(items), GROUP):
        run, paths = new_id("run"), []
        with db.transaction(c):
            if start == 0:  # files from a run that stopped before its SQLite step
                missing, bad = scan_raw(c, cfg.vault, cfg.data)
                if bad:
                    raise BrainError(bad[0]["code"], f"{bad[0]['target']}: {bad[0]['detail']}", "Run: brain doctor", 2)
                for m, path in missing:
                    register_revision(c, m, path)
            for data, item in items[start:start + GROUP]:
                try:
                    doc_id, status, stored, same = _one(cfg, c, data, item, sensitivity)
                except BrainError as e:
                    skipped[{"BRAIN_E_SENSITIVITY_DIFFERS": "stored before with another sensitivity", "BRAIN_E_SOURCE_FORGOTTEN": REMOVED}.get(e.code, e.message)] += 1
                    continue
                counts[status] += 1
                twins += [{"doc_id": doc_id, "same_as": same[0]["doc_id"]}] if same and status != "unchanged" else []
                paths += stored  # also an unchanged file: a stopped run can leave it outside Git
                for address, relation, context in _links(item):
                    target, new = link_document(c, address, sensitivity)
                    counts["new_links"] += new
                    if target != doc_id:
                        c.execute("INSERT INTO document_link VALUES(?,?,?,?) ON CONFLICT DO NOTHING", (doc_id, target, relation, context))
                _collect(c, item, doc_id)
            commit = commit_as_brain(cfg.vault, paths, f"acquire: import from {tool}, items {start + 1} to {min(start + GROUP, len(items))}", run, "acquire") if paths else None
            if commit:
                start_run(c, run, "acquire")
                finish_run(c, run, commit)
    waiting = c.execute("SELECT count(*) FROM job WHERE stage='fetch' AND status='pending'").fetchone()[0]
    return {**{k: counts[k] for k in ("new_document", "new_revision", "unchanged", "link_only", "new_links")}, "links_waiting": waiting, "same_text": twins}


def _one(cfg, c, data, item, sensitivity) -> tuple[str, str, list[str], list[dict]]:
    if not (item.get("text") or "").strip():
        forgotten.refuse(c, _find(c, item))
        doc_id, new = link_document(c, item["address"], sensitivity)
        return doc_id, "link_only" if new else "unchanged", [], []
    if _other_text(c, item):
        raise BrainError("STORED_BEFORE", OTHER_TEXT, exit_code=4)
    title = " ".join((item.get("title") or item["text"]).split())[:80]
    meta = {"kind": item["kind"], "origin": item["origin"], "canonical_url": item["address"], "author": item.get("author"), "published_at": item.get("published_at"),
            "title": title if sensitivity == "public" else _name(item), "extractor": item["extractor"], "subject_version": _version(item)}
    done = put(cfg, c, data, item["text"], meta, sensitivity=sensitivity, doc_id=_find(c, item), steps=(item["url"],) if item["address"] and not rule(item["url"]) else (), triage="indexed", scan=False)
    return done["doc_id"], done["status"], done["paths"], done["same_text_as"]


def link_document(c, address: str, sensitivity: str, job: bool = True) -> tuple[str, bool]:
    """A linked page is a document from the start. It has no kind and no revision until it is fetched."""
    found = find_document(c, [address])
    if found:
        return found, False
    doc_id = doc_id_for(address)
    c.execute("INSERT INTO document(doc_id,origin,canonical_url,sensitivity,captured_at) VALUES(?,'link',?,?,?)", (doc_id, address, sensitivity, now()))
    if job and not doc_id.startswith("x_"):  # X does not permit automatic requests, so such a job could never succeed
        c.execute("INSERT INTO job(stage,target_id,input_key,updated_at) VALUES('fetch',?,'first',?) ON CONFLICT DO NOTHING", (doc_id, now()))
    return doc_id, True


def _collect(c, item: dict, doc_id: str) -> None:
    """Folders of the other tool become collections."""
    for folder in item["collections"]:
        if isinstance(folder, dict) and isinstance(folder.get("id"), str) and isinstance(folder.get("title"), str):
            key = f"{item['origin']}_{sha(folder['id'])[:12]}"
            c.execute("INSERT INTO collection VALUES(?,?,NULL,'{}',?) ON CONFLICT(collection_id) DO UPDATE SET title=excluded.title", (key, folder["title"], now()))
            c.execute("INSERT INTO collection_member(collection_id,doc_id) VALUES(?,?) ON CONFLICT DO NOTHING", (key, doc_id))
