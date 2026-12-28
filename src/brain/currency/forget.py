"""Remove one source for ever: its files, its quotes in the database and its search data. What stays is the ID, dates and hashes, so that nothing
stores the source again by accident, and all records of the learner.

Only a person at a terminal can confirm it. The confirmation is recorded first. Each later step can run twice, so after a stop `doctor --repair`,
or the same command again, completes the rest."""
import json
import re
import shlex
import sqlite3
import sys
from pathlib import Path

from ..core import db, forgotten
from ..core.config import Config
from ..core.dashboards import FOLDER, ours, plain
from ..core.errors import BrainError
from ..core.git import git, git_bytes, remove_as_brain
from ..core.ids import new_id, now
from ..core.revisions import finish_run, scan_raw, start_run
from ..core.untrusted import words
from ..wiki.check import CITATION, NOTE

REMOVED = "(removed: the user forgot this source)"
NOTES = ("wiki", "notes", "learning", "personal")


def forget(cfg: Config, name: str, *, private: bool = False, ask: bool = True) -> dict:
    from ..wiki import claims, run
    claims.ensure(cfg)
    person = ask and sys.stdin.isatty() and sys.stdout.isatty()
    c = db.open_state(cfg.state)
    try:
        doc = _find(c, name)
        found = _plan(cfg, c, doc)
    finally:
        c.close()
    shown = _hide(found) if found["private"] and not (private or person) else found
    if found["status"] == "already_forgotten" or not person:
        return shown
    print(text(shown))
    try:
        typed = input("\nThis cannot be undone. Type the word forget to remove the source. Enter: no change. ")
    except EOFError:
        typed = ""
    if typed.strip().lower() != "forget":
        raise BrainError("NOT_FORGOTTEN", "Nothing was changed", exit_code=4)
    with run.writer(cfg) as c:
        run.git_is_idle(cfg.vault)
        if _scope(_plan(cfg, c, doc)) != _scope(found):
            raise BrainError("FORGET_CHANGED", "The source or its use changed after you saw the list. Nothing was removed.", "Run the command again and read the new list", 4)
        last = c.execute("SELECT COALESCE(max(seq), 0) FROM revision WHERE doc_id=?", (doc,)).fetchone()[0]
        forgotten.write(c, doc, {"at": now(), "through": last, "state": "open"})
    _finish(cfg, doc)
    return {**found, "status": "forgotten"}


def allow(cfg: Config, name: str) -> dict:
    """The user wants the source again. Nothing is fetched here, and the removed texts do not return."""
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            doc = _find(c, name)
            mark = forgotten.mark(c, doc)
            if not mark:
                raise BrainError("NOT_FORGOTTEN", f"{doc} was not removed", exit_code=4)
            if mark["state"] == "open":
                raise forgotten.error(doc, mark)
            forgotten.write(c, doc, {**mark, "state": "allowed"})
        return {"contract": "ForgetResult/1", "ok": True, "status": "allowed", "doc_id": doc}
    finally:
        c.close()


def diagnose(cfg: Config, c, add, repair: bool) -> list[str]:
    """Complete a removal that a person confirmed. Nothing else is ever removed here."""
    done = []
    for doc, mark in forgotten.marks(c).items():
        if mark["state"] == "open" and repair:
            try:
                _finish(cfg, doc)
                done.append(f"forgot {doc}")
                continue
            except BrainError as e:
                add("error", "FORGET_UNFINISHED", f"The removal of this source cannot be completed: {e.message}. {e.hint}", doc)
        elif mark["state"] == "open":
            add("error", "FORGET_UNFINISHED", "The user confirmed the removal of this source, but it is not complete. Run: brain doctor --repair", doc)
    return done


# ---- what depends on the source

def _find(c, name: str) -> str:
    """Also a page that was never fetched, and a source that was removed before."""
    from ..acquire.store import find_document
    from ..acquire.text import canonical_url
    if name.lower().startswith(("http://", "https://")):
        doc = find_document(c, [canonical_url(name, rules=False), canonical_url(name)])
    else:
        row = c.execute("SELECT COALESCE(merged_into, doc_id) FROM document WHERE doc_id=?", (re.sub(r"\.r\d+$", "", name),)).fetchone()
        doc = row[0] if row else None
    if not doc:
        raise BrainError("SOURCE_UNKNOWN", f"No source {name[:200]}", "Give a document ID, a revision ID or its web address. After an interrupted ingest, first run: brain doctor --repair")
    return doc


def _group(c, doc: str) -> list[str]:
    return [doc, *(r[0] for r in c.execute("SELECT doc_id FROM document WHERE merged_into=? ORDER BY doc_id", (doc,)))]


def _addresses(c, group: list[str]) -> list[str]:
    from ..acquire.text import canonical_url
    marks = ",".join("?" * len(group))
    rows = [r[0] for r in c.execute(f"SELECT canonical_url FROM document WHERE doc_id IN ({marks}) AND canonical_url IS NOT NULL UNION SELECT alias FROM document_alias WHERE doc_id IN ({marks}) AND alias_kind='url' AND alias NOT LIKE 'sha256:%'", group * 2)]
    return list(dict.fromkeys(rows + [canonical_url(r) for r in rows]))  # also the present name of an older address


def _originals(c, doc: str) -> tuple[list[str], list[dict]]:
    """(originals that nothing else needs, other sources that have the same original or the same text)."""
    alone, others = [], {}
    for blob, body in c.execute("SELECT DISTINCT blob_sha256, body_sha256 FROM revision WHERE doc_id=? ORDER BY 1", (doc,)).fetchall():
        rows = c.execute(f"SELECT DISTINCT r.doc_id, r.blob_sha256=? AS same FROM revision r WHERE (r.blob_sha256=? OR r.body_sha256=?) AND r.doc_id<>? AND NOT {forgotten.gone('r')}", (blob, blob, body, doc)).fetchall()
        for r in rows:
            others[r["doc_id"]] = "original" if r["same"] or others.get(r["doc_id"]) == "original" else "text"
        if not any(r["same"] for r in rows) and blob not in alone:
            alone.append(blob)
    return alone, [{"doc_id": k, "shares": v} for k, v in sorted(others.items())]


def _files(cfg: Config, c, doc: str) -> dict[str, list[Path]]:
    alone, _ = _originals(c, doc)
    blobs = [cfg.data / "blobs" / b[:2] / b for b in alone]
    return {"raw": sorted((cfg.vault / "raw").glob(f"*/{doc}.r*.md")), "restricted": sorted((cfg.data / "restricted").glob(f"{doc}.r*.md")), "originals": [p for p in blobs if p.exists()]}


def _names(doc: str) -> re.Pattern:
    return re.compile(rf"(?<!\w){re.escape(doc)}(?!\w)")


def _long(names: list[str | None]) -> list[str]:
    """A short title can be a common word, so only a longer one shows that a text is about the source."""
    return [x for x in names if x and len(x) > 12]


def _shown(words: list[str]) -> list[str]:
    """Also as a dashboard writes them: some characters are changed, and a long text is cut."""
    return [x for x in dict.fromkeys([*words, *map(plain, words)]) if x]


def _generated(p: Path) -> bool:
    """A dashboard as `brain` wrote it. A page that was changed by hand, and each copy of one, has the user's text."""
    return ".edited-" not in p.name and ours(p.read_bytes())


def _under(root: Path) -> list[Path]:
    return [p for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink()]


def _copies(cfg: Config, doc: str, quotes: list[str], names: list[str | None]) -> dict[str, list[Path]]:
    """Files that only `brain` writes, and that can contain the source: patches of aborted edits, and dashboards."""
    def with_any(files, words):
        return [p for p in files if (t := p.read_bytes().decode(errors="replace")) and (_names(doc).search(t) or any(w in t for w in words))]
    return {"aborted": with_any(_under(cfg.data / "aborted"), quotes + _long(names)),
            "dashboards": with_any(filter(_generated, _under(cfg.vault / FOLDER)), _shown(quotes + [x for x in names if x]))}


def _pages(cfg: Config, doc: str, quotes: list[str], names: list[str | None]) -> list[dict]:
    """Each line of the user's own files that still names or quotes the source. These files are never changed here."""
    out = []
    for folder in (*NOTES, FOLDER):
        words = _shown(quotes + _long(names)) if folder == FOLDER else quotes
        for p in _under(cfg.vault / folder):
            if p.suffix != ".md" or folder == FOLDER and _generated(p):
                continue
            for i, line in enumerate(p.read_bytes().decode(errors="replace").split("\n"), 1):
                if _names(doc).search(line) or any(w in line for w in words):
                    out.append({"file": p.relative_to(cfg.vault).as_posix(), "line": i, "quote": _quote(line) if folder == "wiki" else None})
    return out


def _quote(line: str) -> str | None:
    note = NOTE.match(line.strip())
    m = CITATION.fullmatch(note[2].strip()) if note else None
    return m[2] if m else None


def _history(cfg: Config, doc: str, paths: list[str]) -> dict:
    """What the Git history has: the commits with the files or with lines that name the source, and the quotes in pages."""
    commits, quotes, files = {}, {}, set()
    if paths:
        commits |= dict.fromkeys(git(cfg.vault, "log", "--all", "--format=%h", "--", *paths, check=False).split())
    log = git_bytes(cfg.vault, "log", "--all", "-p", "-U0", "--no-color", "--no-ext-diff", "--no-renames", "--format=%x00%h", f"-G{doc}([^0-9A-Za-z_]|$)", "--extended-regexp", "--", *NOTES, check=False).decode(errors="replace")
    for part in log.split("\0")[1:]:
        head, _, diff = part.partition("\n")
        commits[head.strip()] = None
        name = ""
        for line in diff.split("\n"):
            if line.startswith("+++ b/"):
                name = line[6:]
            elif line.startswith("+") and _names(doc).search(line):
                files.add(name)
                if name.startswith("wiki/") and (q := _quote(line[1:])):
                    quotes[q] = None
    return {"commits": list(commits), "files": sorted(files), "quotes": list(quotes)}


def _plan(cfg: Config, c, doc: str) -> dict:
    """Everything that the removal takes away, and everything that stays. Reads only."""
    from ..acquire import crawl
    group = _group(c, doc)
    crawls = crawl.mentions(c, group, _addresses(c, group))
    d, mark = c.execute("SELECT * FROM document WHERE doc_id=?", (doc,)).fetchone(), forgotten.mark(c, doc)
    missing, _ = scan_raw(c, cfg.vault, cfg.data, f"*/{doc}.r*.md")
    if missing:
        raise BrainError("RAW_NOT_REGISTERED", f"{missing[0][1]} is not in the database", "Run first: brain doctor --repair", 4)
    revisions = [dict(r) for r in c.execute(f"SELECT rev_id, md_path, observed_at FROM revision r WHERE doc_id=? AND NOT {forgotten.gone('r')} ORDER BY seq", (doc,))]
    files, (_, shared) = _files(cfg, c, doc), _originals(c, doc)
    evidence = [dict(r) for r in c.execute("SELECT e.claim_id, e.rev_id, e.quote FROM claim_evidence e JOIN revision v USING(rev_id) WHERE v.doc_id=? ORDER BY 1, 2, 3", (doc,))]
    keys = list(dict.fromkeys(e["claim_id"] for e in evidence))
    claims = [{"claim_id": k, "state": c.execute("SELECT state FROM claim WHERE claim_id=?", (k,)).fetchone()[0],
               "other_sources": c.execute("SELECT count(DISTINCT v.doc_id) FROM claim_evidence e JOIN revision v USING(rev_id) WHERE claim_id=? AND v.doc_id<>?", (k, doc)).fetchone()[0]} for k in keys]
    marks = ",".join("?" * len(keys))
    count = lambda table, column: c.execute(f"SELECT count(DISTINCT {column}) FROM {table} WHERE claim_id IN ({marks})", keys).fetchone()[0]
    quotes = list(dict.fromkeys(e["quote"] for e in evidence))
    names = [d["title"], d["canonical_url"]]
    copies, pages = _copies(cfg, doc, quotes, names), _pages(cfg, doc, quotes, names)
    paths = [r[0] for r in c.execute("SELECT md_path FROM revision WHERE doc_id=? ORDER BY seq", (doc,))]
    nothing = mark and forgotten.blocked(mark) and mark["state"] != "open" and not any(files.values()) and not any(copies.values()) and not crawls
    history = _history(cfg, doc, paths)
    listed = lambda kind, root: [p.relative_to(root).as_posix() for p in kind]
    return {"contract": "ForgetResult/1", "ok": True, "status": "already_forgotten" if nothing else "not_confirmed", "doc_id": doc, "private": d["sensitivity"] == "private", "title": d["title"], "url": d["canonical_url"],
            "removes": {"revisions": [r["rev_id"] for r in revisions], "raw": listed(files["raw"], cfg.vault), "restricted": listed(files["restricted"], cfg.data), "originals": listed(files["originals"], cfg.data),
                        "aborted_edits": listed(copies["aborted"], cfg.data), "dashboards": listed(copies["dashboards"], cfg.vault), "quotes": evidence,
                        "links": c.execute("SELECT count(*) FROM document_link WHERE from_doc=?", (doc,)).fetchone()[0], "crawls": crawls},
            "same_content": shared, "claims": claims, "pages": pages, "history": history,
            "learning": {"skills": count("competency_claim", "competency_id"), "questions": count("item_claim", "item_id"),
                         "verdicts": c.execute("SELECT count(*) FROM claim_impact i JOIN change_event e USING(change_id) WHERE e.doc_id=? AND i.basis='human'", (doc,)).fetchone()[0]},
            "backups": _backups(cfg, c), "next": _next(cfg, doc, paths, {p["file"].startswith(FOLDER + "/") for p in pages}, bool(history["commits"]))}


def _scope(p: dict) -> str:
    """What the person agreed to."""
    return json.dumps([p["removes"], p["same_content"], p["claims"]], sort_keys=True)


def _hide(p: dict) -> dict:
    return {**p, "title": None, "url": None, "removes": {**p["removes"], "quotes": [{**q, "quote": None} for q in p["removes"]["quotes"]]},
            "pages": [{**x, "quote": None} for x in p["pages"]], "history": {**p["history"], "quotes": []}}


def _backups(cfg: Config, c) -> list[str]:
    row = c.execute("SELECT value FROM meta WHERE key='last_backup'").fetchone()
    folders = [json.loads(row[0])["folder"]] if row else []
    folders += [cfg.backup] if cfg.backup else []
    folders += [str(p) for p in [cfg.data / "backups" / "full", *sorted((cfg.data / "backups").glob("state-*.sqlite"))] if p.exists()]
    return list(dict.fromkeys(folders))


def _next(cfg: Config, doc: str, paths: list[str], pages: set[bool], history: bool) -> list[dict]:
    """What is left for the user. `brain` runs none of it. `pages`: True for a dashboard with the user's text, False for another page."""
    vault = shlex.quote(str(cfg.vault))
    out = [{"step": "Edit the pages that still quote the source, in a normal wiki run. brain wiki check lists them.", "command": "brain wiki check"},
           {"step": "After these edits, make the search index again. The old one can still have the words of the old pages.", "command": "brain rebuild"}] if False in pages else []
    if True in pages:
        out.append({"step": "The listed files in dashboards/ have text that you wrote, so brain keeps them. They also name the source. Move what you need to notes/, then delete these files.", "command": None})
    if history:
        lines = f"perl -ni -e {shlex.quote(rf'if (/\b{doc}\b/) {{ $d = 1; next }} next if $d && /^( {{2,}}|\t)\S/; $d = 0; print; $d = 0 if eof')}"
        tree = f"rm -f raw/*/{doc}.r*.md; for d in {' '.join(NOTES)}; do [ ! -d $d ] || find $d -type f -name '*.md' -exec {lines} {{}} +; done"
        titled = [s for s in git(cfg.vault, "log", "--all", "--diff-filter=A", "--format=%H %s", "--", *paths, check=False).split("\n") if " acquire: " in s and " acquire: import from " not in s] if paths else []
        subject = f"case $GIT_COMMIT in {'|'.join(s.split()[0] for s in titled)}) sed '1s/.*/acquire: (removed)/';; *) cat;; esac" if titled else "cat"
        out += [{"step": "Git history still has the text. To remove it there, first commit your other changes and make a copy of the vault. This command writes all commits again, so all commit numbers change. "
                         "It also takes each line that names this source out of all pages. Delete that copy at the end, because it has the text too.",
                 "command": f"FILTER_BRANCH_SQUELCH_WARNING=1 git -C {vault} filter-branch -f --tree-filter {shlex.quote(tree)} --msg-filter {shlex.quote(subject)} --tag-name-filter cat -- --all"},
                {"step": "Then delete the old commits from this copy.",
                 "command": f"git -C {vault} for-each-ref --format='delete %(refname)' refs/original | git -C {vault} update-ref --stdin && git -C {vault} reflog expire --expire=now --all && git -C {vault} gc --quiet --prune=now"},
                {"step": "Connect brain to the new history.", "command": "brain doctor --repair"}]
        if remotes := git(cfg.vault, "remote", check=False).split():
            out.append({"step": f"Your remotes ({', '.join(remotes)}) and each other clone still have the old history. Replace it with git push --force, and delete the other clones. The host can keep old commits for some time.", "command": None})
    out.append({"step": "Existing backups still contain the source, and brain cannot change them. When the steps above are complete, make a new backup in a NEW folder, check it, and delete the old backup folder as a whole. "
                        "One old snapshot is not sufficient, because snapshots share their files.", "command": "brain backup NEW_FOLDER"})
    return out


# ---- the removal

def _finish(cfg: Config, doc: str) -> None:
    """Everything after the confirmation. Rows, Git and files in one step under the lock; the mark becomes `done` as the last thing."""
    from ..wiki import run
    with run.writer(cfg) as c:
        run.git_is_idle(cfg.vault)
        mark, group = forgotten.mark(c, doc), _group(c, doc)
        files = _files(cfg, c, doc)
        evidence = [r[0] for r in c.execute("SELECT quote FROM claim_evidence JOIN revision v USING(rev_id) WHERE v.doc_id=?", (doc,))]
        d = c.execute("SELECT title, canonical_url FROM document WHERE doc_id=?", (doc,)).fetchone()
        copies = _copies(cfg, doc, evidence, list(d))
        paths = {r[0] for r in c.execute("SELECT md_path FROM revision WHERE doc_id=?", (doc,))} | {p.relative_to(cfg.vault).as_posix() for p in files["raw"]}
        _rows(c, doc, group)
        for p in [*files["raw"], *files["restricted"], *files["originals"], *copies["aborted"], *copies["dashboards"], *_leftovers(cfg)]:
            p.unlink(missing_ok=True)
        number = new_id("run")
        commit = remove_as_brain(cfg.vault, sorted(paths), f"forget: {doc}", number, f"Brain-Forgets: {doc}") if paths else None
        if commit:
            start_run(c, number, "acquire")
            finish_run(c, number, commit)
    _compact(cfg)
    c = db.open_state(cfg.state)
    try:
        forgotten.write(c, doc, {**mark, "state": "done"})
    finally:
        c.close()


def _leftovers(cfg: Config) -> list[Path]:
    """The search index is made again by the next search. Unfinished files of a stopped write can contain any text; under the lock nobody writes one."""
    index = [cfg.data / f"index.sqlite{end}" for end in ("", "-journal", "-wal", "-shm")]
    return [*index, *cfg.data.glob(".index-*"), *(cfg.data / "blobs").glob("*/.tmp-*"), *(cfg.data / "restricted").glob(".tmp-*"), *(cfg.data / "aborted").glob(".tmp-*"), *(cfg.vault / "raw").glob("*/.tmp-*")]


def _rows(c, doc: str, group: list[str]) -> None:
    """09 section 6 has the reason for each table."""
    from ..acquire import crawl
    from .recheck import release_of
    addresses, here = _addresses(c, group), ",".join("?" * len(group))
    crawl.forget(c, group, addresses)
    revisions = [r[0] for r in c.execute("SELECT rev_id FROM revision WHERE doc_id=?", (doc,))]
    for r in c.execute("SELECT change_id FROM change_event WHERE doc_id=? AND effective_version IS NULL", (doc,)).fetchall():
        if version := release_of(c, r[0])[1]:  # it can come from a heading that is removed now, and open checks of the learner need it
            c.execute("UPDATE change_event SET effective_version=? WHERE change_id=?", (version, r[0]))
    c.execute("UPDATE change_event SET section=NULL WHERE doc_id=?", (doc,))
    _clear_reasons(c, doc)
    c.executemany("DELETE FROM claim_evidence WHERE rev_id=?", [(r,) for r in revisions])
    c.execute(f"DELETE FROM document_link WHERE from_doc IN ({here})", group)
    c.execute(f"DELETE FROM collection_member WHERE doc_id IN ({here})", group)
    c.execute(f"DELETE FROM job WHERE target_id IN ({here})", group)
    c.executemany("DELETE FROM meta WHERE key='package:'||?", [(d,) for d in group])
    for target in [*group, *revisions, *addresses]:
        c.execute("DELETE FROM finding WHERE target=? OR rule='possible_duplicate' AND detail='The same text as '||?", (target, target))
    c.execute(f"DELETE FROM document_alias WHERE doc_id IN ({here}) AND alias_kind='url' AND alias NOT LIKE 'sha256:%'", group)
    c.executemany("INSERT INTO document_alias VALUES(?,?,'url',?) ON CONFLICT(alias) DO NOTHING", [(forgotten.alias(a), doc, now()) for a in addresses])
    c.execute(f"""UPDATE document SET kind=NULL, origin='forgotten', canonical_url=NULL, title=NULL, author=NULL, published_at=NULL, authority='unknown', triage='skipped', refresh_policy='never',
                  last_checked_at=NULL, etag=NULL, last_modified=NULL WHERE doc_id IN ({here})""", group)


def _clear_reasons(c, doc: str) -> None:
    """The reasons of the rule and of models quote the source, and the table refuses each change. So its trigger is taken away for this one
    statement, inside the transaction. Verdicts, dates and the user's own reasons stay."""
    sql = c.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name='claim_impact_u'").fetchone()[0]
    c.execute("DROP TRIGGER claim_impact_u")
    c.execute("UPDATE claim_impact SET rationale=? WHERE basis<>'human' AND change_id IN (SELECT change_id FROM change_event WHERE doc_id=?)", (REMOVED, doc))
    c.execute(sql)


def _compact(cfg: Config) -> None:
    """SQLite keeps deleted text in free pages and in its log until both are written again."""
    c = db.open_state(cfg.state)
    try:
        c.execute("PRAGMA busy_timeout=60000")
        c.execute("VACUUM")
        if c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            raise sqlite3.OperationalError("database is locked")
    except sqlite3.OperationalError as e:
        raise BrainError("FORGET_UNFINISHED", f"The source is removed, but its old text can still be in free space of the database: {e}", "Close other brain commands, then run: brain doctor --repair", 4, True)
    finally:
        c.close()


# ---- text for a person

def text(r: dict) -> str:
    if r["status"] == "allowed":
        return f"{r['doc_id']} can be stored again. Nothing was fetched. Use brain ingest or brain import now. The removed texts do not return."
    gone, out = r["removes"], [f"{r['doc_id']} {words(r['title']) if r['title'] else '(private)' if r['private'] else '(no title)'}" + (f"\n{words(r['url'])}" if r["url"] else "")]
    if r["status"] == "already_forgotten":
        out = [f"{r['doc_id']} was removed before. To store it again on purpose: brain forget {r['doc_id']} --allow"]
    else:
        n = lambda k: len(gone[k])
        out += ["", "REMOVED:" if r["status"] == "forgotten" else "WOULD BE REMOVED:", f"   {n('revisions')} revisions: {', '.join(gone['revisions']) or 'none'}",
                f"   {n('raw')} files in raw/, {n('restricted')} private copies, {n('originals')} originals, {gone['links']} links to other sources, and all its search data"]
        out += [f"   aborted edit: {x}" for x in gone["aborted_edits"]] + [f"   dashboard: {x}" for x in gone["dashboards"]]
        out += [f"   {x['crawl_id']}: " + ("the whole record of this crawl, because no other page is left" if x["whole"] else "the address of the page, the words of the links to it and on it, and their headings") for x in gone["crawls"]]
        out += [f"   quote in the database, {q['claim_id']}: " + (words(f"\"{q['quote']}\"") if q["quote"] else "(hidden)") for q in gone["quotes"]]
    out += ["", "STAYS:"]
    out += [f"   {x['doc_id']} has the same {x['shares']} and is not touched" for x in r["same_content"]]
    out += [f"   claim {x['claim_id']} ({x['state']}): " + (f"{x['other_sources']} other sources" if x["other_sources"] else "NO OTHER SOURCE") for x in r["claims"]]
    out += [f"   {x['file']}:{x['line']}" + (": " + words(f"\"{x['quote']}\"") if x["quote"] else "") for x in r["pages"]]
    for x in gone["crawls"]:
        if not x["whole"]:
            out.append(f"   {x['crawl_id']}: the other pages with their own addresses, also if only this page named them, and another address that is found to lead to this page only later" + (". Also the site and path of the crawl: they show where its first page was" if x["first_page"] else ""))
    k = r["learning"]
    if any(k.values()):
        out.append(f"   {k['skills']} skills and {k['questions']} questions that use these claims, all answers, and {k['verdicts']} of your verdicts. They can contain words of the source.")
    h = r["history"]
    if h["commits"]:
        out.append(f"   Git history: {len(h['commits'])} commits" + (f", also {', '.join(h['files'])}" if h["files"] else ""))
        out += ["   quote in Git history: " + words(f"\"{q}\"") for q in h["quotes"]]
    out += [f"   backup: {x}" for x in r["backups"]]
    out.append("   the ID, dates and hashes of the source, so that brain does not store it again by accident")
    out += ["", "WHAT IS LEFT FOR YOU (brain runs none of it):" if r["status"] != "not_confirmed" else "AFTER THAT, FOR YOU (brain runs none of it, and prints the commands then):"]
    for i, x in enumerate(r["next"], 1):
        out.append(f"{i}. {x['step']}" + (f"\n   {x['command']}" if x["command"] and r["status"] != "not_confirmed" else ""))
    if r["status"] == "not_confirmed" and not (sys.stdin.isatty() and sys.stdout.isatty()):
        out += ["", f"Nothing was changed. Only the user can confirm this, in a terminal: brain forget {r['doc_id']}"]
    return "\n".join(out)
