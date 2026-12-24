"""Safe edits of the wiki: begin, edit the files, commit or abort. A commit can be undone with revert.

The agent edits the files in the vault itself. `commit` builds the new state in a separate Git index, checks exactly that, and then moves the
branch in one step. So the user's staged files, other changed files and the files on disk are never touched by a commit."""
import json
import os
import re
import sqlite3
import tempfile
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.git import IDENTITY, git, git_bytes, separate_index
from ..core.ids import new_id, now
from ..core.paths import safe_path, write_atomic
from ..core.revisions import sha
from . import claims
from .check import SECRET, check

OPS = ("ingest", "query", "lint", "learn", "relearn", "refresh", "promote", "change")
EDITABLE = ("wiki", "learning")
HUMAN = ("wiki", "notes", "learning", "personal")
PAGES, NEW_PAGES = 15, 3


def begin(cfg: Config, op: str, model: str | None = None) -> dict:
    with writer(cfg) as c:
        if run := _open_run(c):
            raise BrainError("WIKI_LOCKED", f"{run['run_id']} ({run['op']}) is open since {run['started_at']}", "See its files with: brain wiki status. End it with commit or abort.", 4)
        _git_is_idle(cfg.vault)
        saved = _save_human(cfg.vault)
        run = new_id("run")
        c.execute("INSERT INTO run(run_id,op,actor,model,started_at,base_commit) VALUES(?,?,'agent',?,?,?)", (run, op, model, now(), _head(cfg.vault)))
        return _report(cfg, c, run, human_files_saved=saved)


def status(cfg: Config) -> dict:
    c = db.open_state(cfg.state)
    try:
        run = _open_run(c)
        return _report(cfg, c, run["run_id"] if run else None)
    finally:
        c.close()


def commit(cfg: Config, message: str, files: list[str], *, leave_others: bool = False, approve: str | None = None, sources: list[str] = ()) -> tuple[dict, int]:
    message = " ".join(message.split())
    if not message:
        raise BrainError("USAGE", "The message is empty")
    with writer(cfg) as c:
        run = _need_run(c)
        _git_is_idle(cfg.vault)
        for rev in sources:
            if not c.execute("SELECT 1 FROM revision WHERE rev_id=?", (rev,)).fetchone():
                raise BrainError("REVISION_UNKNOWN", f"No revision {rev[:80]}")
        head, changed = _head(cfg.vault), _changed(cfg.vault)
        mine = _names(cfg.vault, files, changed)
        others = [n for n in changed if n not in mine]
        if others and not leave_others:
            raise BrainError("WIKI_OTHER_CHANGES", f"Also changed, but not in your list: {', '.join(others[:20])}", "If you changed them, add them to the command. If the user did, use --leave-others.", 4)
        if moved := sorted(set(mine) & set(_between(cfg.vault, run["base_commit"], head))):
            raise BrainError("WIKI_CHANGED_OUTSIDE", f"Another commit changed the same files during this run: {', '.join(moved[:20])}", "Compare with: git log. Then abort, begin again and repeat the edit.", 4)
        with separate_index(cfg.vault, head):
            git(cfg.vault, "--literal-pathspecs", "add", "-A", "--", *mine, index=True)
            found = []
            report, code = check(cfg, staged=True, vault=cfg.vault, claims=found)
            findings = report["findings"]
            for f in findings:
                if f["code"] == "LOG_ENTRY":  # a warning for a person, a rule for an agent
                    f["severity"], code = "error", 2
            if code:
                return _report(cfg, c, run["run_id"], ok=False, stopped_by="check", findings=findings), 2
            questions = _questions(cfg, c, head, mine)
            token = sha(json.dumps([head, questions, git(cfg.vault, "write-tree", index=True)], sort_keys=True))[:10]
            if questions and approve != token:
                return _report(cfg, c, run["run_id"], ok=False, stopped_by="approval", questions=questions, approval=token, findings=findings), 2
            made = _write_commit(cfg.vault, head, message, {"Run": run["run_id"], "Op": run["op"], "Actor": "agent", "Model": run["model"], "Source": " ".join(sources)}, approved=bool(questions))
        git(cfg.vault, "--literal-pathspecs", "reset", "--quiet", "--", *mine)
        _record(c, run["run_id"], made, list(sources))
        changes = claims.sync(cfg, c, made, run["run_id"], found)
        return _report(cfg, c, run["run_id"], findings=findings, left=others, claims=changes), 0


def abort(cfg: Config, files: list[str], everything: bool = False) -> dict:
    """Save the changes as a patch, then put back the last commit."""
    with writer(cfg) as c:
        run = _need_run(c)
        head, changed = _head(cfg.vault), _changed(cfg.vault)
        if changed and not files and not everything:
            raise BrainError("WIKI_NAME_FILES", f"Changed files: {', '.join(changed[:20])}", "Name the files that you changed, so that edits of the user stay. Or use --all.", 4)
        mine = changed if everything else _names(cfg.vault, files, changed) if files else []
        patch = None
        if mine:
            with separate_index(cfg.vault, head):
                git(cfg.vault, "--literal-pathspecs", "add", "-A", "--", *mine, index=True)
                data = git_bytes(cfg.vault, "diff", "--cached", "--binary", "--no-color", "--no-ext-diff", "--no-renames", head)
            patch = write_atomic(cfg.data, f"aborted/{run['run_id']}.patch", data)
            patch.chmod(0o600)
            _put(cfg.vault, head, mine)
        c.execute("UPDATE run SET status='rolled_back', ended_at=? WHERE run_id=?", (now(), run["run_id"]))
        return _report(cfg, c, run["run_id"], restored=mine, left=[n for n in changed if n not in mine], patch=str(patch) if patch else None)


def revert(cfg: Config, target: str) -> tuple[dict, int]:
    """Undo one run with a new commit. Nothing changes if later work depends on it."""
    with writer(cfg) as c:
        if run := _open_run(c):
            raise BrainError("WIKI_LOCKED", f"{run['run_id']} is open", "End it with commit or abort first", 4)
        _git_is_idle(cfg.vault)
        row = c.execute("SELECT * FROM run WHERE run_id=? AND result_commit IS NOT NULL", (target,)).fetchone()
        old = git(cfg.vault, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{row['result_commit'] if row else target}^{{commit}}", check=False)
        trailers = _trailers(cfg.vault, old) if old else {}
        if not old or "Run" not in trailers:
            raise BrainError("RUN_UNKNOWN", f"{target[:80]} is not a run or a commit of a run", "List them with: git log")
        if not git(cfg.vault, "merge-base", old, "HEAD", check=False) == old:
            raise BrainError("RUN_UNKNOWN", f"{target[:80]} is not in the current history")
        files = _between(cfg.vault, f"{old}^", old, everything=True)
        if any(n.split("/")[0] not in EDITABLE for n in files):
            raise BrainError("RUN_NOT_REVERTIBLE", "This commit also changed files outside wiki/ and learning/. Stored sources are never deleted.")
        saved, head = _save_human(cfg.vault), _head(cfg.vault)
        claims.sync(cfg, c, head)
        tree = _undo_tree(cfg.vault, old, head)
        run, title = new_id("run"), git(cfg.vault, "log", "-1", "--format=%s", old)
        changed = [n for n in git(cfg.vault, "diff", "--name-only", "--no-renames", "-z", head, tree).split("\0") if n]
        if not changed:
            raise BrainError("REVERT_NOTHING", "Nothing remains to undo")
        log = git_bytes(cfg.vault, "cat-file", "blob", f"{head}:wiki/log.md", check=False).decode()
        with separate_index(cfg.vault, tree):
            _stage(cfg.vault, "wiki/log.md", f"{log.rstrip()}\n\n## [{date.today()}] change | Undo: {title}\nRun {trailers['Run']}.\n")
            report, code = check(cfg, staged=True, vault=cfg.vault)
            if code:
                return _report(cfg, c, None, ok=False, stopped_by="check", findings=report["findings"], human_files_saved=saved), 2
            made = _write_commit(cfg.vault, head, f"change: undo {title}", {"Run": run, "Op": "change", "Actor": "agent", "Reverts": old})
        mine = sorted({*changed, "wiki/log.md"})
        _put(cfg.vault, made, mine)
        c.execute("INSERT INTO run(run_id,op,actor,started_at,base_commit,status) VALUES(?,'change','agent',?,?,'committed')", (run, now(), head))
        _record(c, run, made, [])
        changes = claims.sync(cfg, c, made, run)
        for rev in trailers.get("Source", "").split():
            c.execute("UPDATE document SET triage='queued' WHERE triage='synthesized' AND doc_id=(SELECT doc_id FROM revision WHERE rev_id=?)", (rev,))
        return _report(cfg, c, run, human_files_saved=saved, findings=report["findings"], claims=changes), 0


def mark_agent(cfg: Config, target: str) -> dict:
    """An agent made this commit under the user's name. Its lines are then not protected as human lines."""
    with writer(cfg) as c:
        found = git(cfg.vault, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{target}^{{commit}}", check=False)
        if not found:
            raise BrainError("RUN_UNKNOWN", f"No commit {target[:80]}")
        known = sorted({*_marked(c), found})
        c.execute("INSERT INTO meta VALUES('agent_commits',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(known),))
        return {"contract": "WikiRun/1", "ok": True, "agent_commits": known}


def settle(cfg: Config, c, repair: bool) -> list[str]:
    """A stop between the Git commit and the database step leaves an open run whose commit exists. Return the run IDs."""
    run = _open_run(c)
    if not run:
        return []
    for line in git(cfg.vault, "log", "--format=%H %(trailers:key=Brain-Run,valueonly,separator=%x20)", f"{run['base_commit']}..HEAD", check=False).splitlines():
        made, _, ids = line.partition(" ")
        if run["run_id"] in ids.split():
            if repair:
                git(cfg.vault, "--literal-pathspecs", "reset", "--quiet", "--", *_between(cfg.vault, f"{made}^", made))
                claims.sync(cfg, c, f"{made}^")  # what a person changed before the run is not a change of the run
                _record(c, run["run_id"], made, _trailers(cfg.vault, made).get("Source", "").split())
                claims.sync(cfg, c, made, run["run_id"])
            return [run["run_id"]]
    return []


def diagnose(cfg: Config, c, add, repair: bool) -> list[str]:
    if not (cfg.vault / ".git").exists():
        return []
    if repair:
        with db.transaction(c):
            found = settle(cfg, c, True)
        if found:
            return [f"recorded {found[0]}"]
    elif found := settle(cfg, c, False):
        add("error", "RUN_NOT_RECORDED", "The commit of this run exists, but the database does not know it. Run: brain doctor --repair", found[0])
    if not found and (run := _open_run(c)):
        old = run["started_at"] < (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        add("warn" if old else "info", "RUN_OPEN", f"A wiki run is open since {run['started_at']}. See: brain wiki status. End it with commit or abort.", run["run_id"])
    return []


# ---- one writer

@contextmanager
def writer(cfg: Config):
    """The database lock also stops `ingest`, `work` and `backup` for this moment."""
    if not (cfg.vault / "SCHEMA.md").exists():
        raise BrainError("VAULT_MISSING", f"No SCHEMA.md in {cfg.vault}", exit_code=2)
    c = db.open_state(cfg.state)
    try:
        c.execute("PRAGMA busy_timeout=60000")
        try:
            with db.transaction(c):
                settle(cfg, c, repair=True)
                claims.sync(cfg, c, _head(cfg.vault))
                yield c
        except sqlite3.OperationalError as e:
            if "locked" not in str(e):
                raise
            raise BrainError("STATE_BUSY", "Another command uses the database", "Try again later", 4, True)
    finally:
        c.close()


def _open_run(c):
    return c.execute("SELECT * FROM run WHERE status='open' AND workspace='main' AND base_commit IS NOT NULL").fetchone()


def _need_run(c):
    run = _open_run(c)
    if not run:
        raise BrainError("NO_RUN", "No wiki run is open", "Start one with: brain wiki begin --op ingest", 4)
    return run


def _record(c, run_id: str, made: str, sources: list[str]) -> None:
    c.execute("UPDATE run SET status='committed', ended_at=?, result_commit=? WHERE run_id=?", (now(), made, run_id))
    for rev in sources:
        c.execute("UPDATE document SET triage='synthesized' WHERE doc_id=(SELECT doc_id FROM revision WHERE rev_id=?)", (rev,))


def _report(cfg: Config, c, run_id: str | None, ok: bool = True, **more) -> dict:
    run = c.execute("SELECT * FROM run WHERE run_id=?", (run_id,)).fetchone() if run_id else None
    about = {"run_id": run["run_id"], "op": run["op"], "status": run["status"], "started_at": run["started_at"], "base": run["base_commit"], "commit": run["result_commit"]} if run else {"run_id": None}
    if run and run["status"] == "open" or not run:
        about["changed"] = _changed(cfg.vault)
    return {"contract": "WikiRun/1", "ok": ok, **about, **more}


# ---- Git

def _head(vault: Path) -> str:
    return git(vault, "rev-parse", "HEAD")


def _git_is_idle(vault: Path) -> None:
    folder = Path(git(vault, "rev-parse", "--absolute-git-dir"))
    if busy := [n for n in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply") if (folder / n).exists()]:
        raise BrainError("GIT_BUSY", f"A Git operation is not complete ({busy[0]})", "Finish or stop it first: git status", 4)


def _changed(vault: Path, folders: tuple = EDITABLE) -> list[str]:
    """Files that differ from the last commit, on disk or in the index."""
    rows = git_bytes(vault, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames", "--", *[f for f in folders if (vault / f).exists() or f in EDITABLE]).decode(errors="surrogateescape").split("\0")
    return sorted(r[3:] for r in rows if r)


def _between(vault: Path, a: str, b: str, everything: bool = False) -> list[str]:
    names = git(vault, "diff", "--name-only", "--no-renames", "-z", a, b, "--", *([] if everything else EDITABLE)).split("\0")
    return [n for n in names if n]


def _names(vault: Path, files: list[str], changed: list[str]) -> list[str]:
    if not files:
        raise BrainError("WIKI_NAME_FILES", f"Changed files: {', '.join(changed[:20]) or 'none'}", "Name each file that you changed", 4)
    names, root = set(), vault.resolve()
    for f in files:
        name = next((n for base in (Path.cwd(), root) if (n := _inside(root, base / f))), None)
        if not name or name.split("/")[0] not in EDITABLE:
            raise BrainError("WIKI_PATH", f"{f[:200]} is not in wiki/ or learning/ of the vault", "An agent changes only these folders")
        if name not in changed:
            raise BrainError("WIKI_NOT_CHANGED", f"{name[:200]} has no change", f"Changed files: {', '.join(changed[:20]) or 'none'}")
        names.add(name)
    return sorted(names)


def _inside(root: Path, path: Path) -> str | None:
    """The name in the vault. The last part is not followed, because it can be a link or a deleted file."""
    folder = Path(os.path.normpath(path)).parent.resolve()
    return (folder / path.name).relative_to(root).as_posix() if folder.is_relative_to(root) and path.name else None


def _stage(vault: Path, name: str, text: str) -> None:
    blob = git_bytes(vault, "hash-object", "-w", "--stdin", data=text.encode()).decode().strip()
    git(vault, "update-index", "--add", "--cacheinfo", f"100644,{blob},{name}", index=True)


def _write_commit(vault: Path, head: str, subject: str, trailers: dict, approved: bool = False) -> str:
    lines = [f"Brain-{k}: {v}" for k, v in trailers.items() if v] + (["Brain-Approved: yes"] if approved else [])
    tree = git(vault, "write-tree", index=True)
    if tree == git(vault, "rev-parse", f"{head}^{{tree}}"):
        raise BrainError("WIKI_NOT_CHANGED", "The commit would be empty")
    made = git(vault, *IDENTITY, "commit-tree", tree, "-p", head, "-m", f"{subject}\n\n" + "\n".join(lines))
    git(vault, "update-ref", "-m", f"brain: {subject}", "HEAD", made, head)  # fails if the branch moved in the meantime
    return made


def _trailers(vault: Path, commit: str) -> dict[str, str]:
    text = git(vault, "log", "-1", "--format=%(trailers:only,unfold)", commit)
    return dict(re.findall(r"^Brain-(\w+): (.*)$", text, re.M))


def _put(vault: Path, commit: str, names: list[str]) -> None:
    """Make these files on disk and in the user's index equal to a commit."""
    for name in names:
        if git(vault, "cat-file", "-t", f"{commit}:{name}", check=False) == "blob":
            write_atomic(vault, name, git_bytes(vault, "cat-file", "blob", f"{commit}:{name}"))
        else:
            safe_path(vault, name).unlink(missing_ok=True)
    git(vault, "--literal-pathspecs", "reset", "--quiet", "--", *names)


def _save_human(vault: Path) -> list[str]:
    """Commit the user's unsaved text, so that no later step can lose it."""
    names = _changed(vault, HUMAN)
    if not names:
        return []
    for name in names:
        p = vault / name
        if p.is_file() and not p.is_symlink() and SECRET.search(p.read_bytes().decode(errors="replace")):
            raise BrainError("SECRET", f"{name} contains text that looks like a key or token. It was not saved in Git.", "Ask the user to remove it, or to commit the file themself", 2)
    git(vault, "--literal-pathspecs", "add", "-A", "--", *names)
    who = [] if git(vault, "config", "user.email", check=False) else ["-c", "user.name=human", "-c", "user.email=human@localhost"]
    git(vault, "--literal-pathspecs", *who, "-c", "commit.gpgsign=false", "commit", "--no-verify", "--quiet", "-m", "human: save edits\n\nBrain-Actor: human", "--", *names)
    return names


# ---- what needs the user's approval

def _questions(cfg: Config, c, head: str, names: list[str]) -> list[dict]:
    pages = [n for n in names if re.fullmatch(r"wiki/(?!index/|log/)[^/]+/.+\.md", n)]
    old = set(git(cfg.vault, "ls-tree", "-r", "--name-only", "-z", head, "--", "wiki").split("\0"))
    new = [n for n in pages if n not in old and (cfg.vault / n).exists()]
    asked = []
    if len(pages) > PAGES or len(new) - len([n for n in pages if n in old and not (cfg.vault / n).exists()]) > NEW_PAGES:
        asked.append({"about": "limit", "detail": f"{len(pages)} pages, {len(new)} of them new. The limit is {PAGES} and {NEW_PAGES}."})
    return asked + [{"about": "human_line", **line} for line in _lost_human_lines(cfg.vault, c, head, [n for n in names if n in old and n != "wiki/log.md"])]


def _lost_human_lines(vault: Path, c, head: str, names: list[str]) -> list[dict]:
    """Lines that a person wrote and that are not in the new state. A line that only moved is not lost."""
    if not names:
        return []
    diff = git_bytes(vault, "diff", "--cached", "-U0", "-w", "--no-renames", "--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/", head).decode(errors="replace")
    kept = Counter(_flat(line[1:]) for line in diff.split("\n") if line.startswith("+") and not line.startswith("+++ b/"))
    lost = []
    for name in names:
        part = git_bytes(vault, "--literal-pathspecs", "diff", "--cached", "-U0", "-w", "--no-renames", "--no-color", "--no-ext-diff", head, "--", name).decode(errors="replace")
        gone = [n for start, count in re.findall(r"(?m)^@@ -(\d+)(?:,(\d+))? ", part) for n in range(int(start), int(start) + int(count or 1))]
        if gone:
            by = _blame(vault, head, name)
            lost += [(name, n, *by[n]) for n in gone if n in by]
    agent = _agent_commits(vault, {commit for _, _, commit, _ in lost}, c)
    result = []
    for name, n, commit, text in lost:
        flat = _flat(text)
        if not flat or commit in agent or re.fullmatch(r"---|updated: \S+", flat):
            continue
        if kept[flat] > 0:
            kept[flat] -= 1
            continue
        result.append({"file": name, "line": n, "text": text.strip()[:500]})
    return result


def _flat(text: str) -> str:
    return " ".join(text.split())


def _blame(vault: Path, head: str, name: str) -> dict[int, tuple[str, str]]:
    """Line number to (commit, text). Follows lines that moved, also from another file."""
    found, commit, number = {}, "", 0
    for line in git_bytes(vault, "blame", "--porcelain", "-w", "-M", "-C", head, "--", name).decode(errors="replace").split("\n"):
        if m := re.match(r"([0-9a-f]{40,64}) \d+ (\d+)", line):
            commit, number = m.group(1), int(m.group(2))
        elif line.startswith("\t"):
            found[number] = (commit, line[1:])
    return found


def _agent_commits(vault: Path, commits: set[str], c) -> set[str]:
    if not commits:
        return set()
    rows = git(vault, "log", "--no-walk=unsorted", "--format=%H %(trailers:key=Brain-Run,valueonly,separator=%x20)", *sorted(commits)).splitlines()
    return {r.split()[0] for r in rows if len(r.split()) > 1} | _marked(c)


def _marked(c) -> set[str]:
    row = c.execute("SELECT value FROM meta WHERE key='agent_commits'").fetchone()
    return set(json.loads(row[0])) if row else set()


# ---- undo

def _undo_tree(vault: Path, old: str, head: str) -> str:
    """The tree of HEAD without the changes of one commit. The log only grows, so it is not part of this."""
    trees = []
    for commit in (old, head, f"{old}^"):
        with separate_index(vault, commit):
            git(vault, "update-index", "--force-remove", "wiki/log.md", index=True)
            trees.append(git(vault, "write-tree", index=True))
    base, ours, theirs = trees
    try:
        return _merge(vault, base, ours, theirs)
    except _Conflict as e:
        if e.files != ["wiki/index.md"]:
            raise BrainError("REVERT_CONFLICT", f"Later changes depend on this run: {', '.join(e.files[:20])}", "Nothing was undone. Edit these pages in a normal run.", 4)
    index = _undo_index(*(git_bytes(vault, "cat-file", "blob", f"{t}:wiki/index.md", check=False).decode() for t in trees))
    fixed = []
    for t in trees:  # the index is solved by entries, the other files by Git
        with separate_index(vault, t):
            _stage(vault, "wiki/index.md", index)
            fixed.append(git(vault, "write-tree", index=True))
    return _merge(vault, *fixed)


class _Conflict(Exception):
    def __init__(self, files):
        self.files = files


def _merge(vault: Path, base: str, ours: str, theirs: str) -> str:
    # merge-tree needs commits for --merge-base in some versions; commits without a branch are harmless
    a, b, c = (git(vault, *IDENTITY, "commit-tree", t, "-m", "brain: temporary") for t in (base, ours, theirs))
    out = git_bytes(vault, "-c", "merge.renames=false", "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", f"--merge-base={a}", b, c, check=False)
    if not out:  # git_bytes gives nothing if there is a conflict; ask again for the names
        raise _Conflict(_conflicts(vault, base, ours, theirs))
    return out.decode().split("\0")[0].strip()


def _conflicts(vault: Path, base: str, ours: str, theirs: str) -> list[str]:
    """Files that both sides changed in different ways."""
    a, b = set(_between(vault, base, ours)), set(_between(vault, base, theirs))
    return sorted(n for n in a & b if _merge_file(vault, n, base, ours, theirs))


def _merge_file(vault: Path, name: str, base: str, ours: str, theirs: str) -> bool:
    texts = [git_bytes(vault, "cat-file", "blob", f"{t}:{name}", check=False) for t in (ours, base, theirs)]
    if texts[0] == texts[2]:
        return False
    if any(git(vault, "cat-file", "-t", f"{t}:{name}", check=False) != "blob" for t in (ours, base, theirs)):
        return True  # one side deleted the file and the other changed it
    with tempfile.TemporaryDirectory(prefix="brain-") as folder:
        paths = [Path(folder) / str(i) for i in range(3)]
        for p, t in zip(paths, texts):
            p.write_bytes(t)
        return not git_bytes(vault, "merge-file", "-p", *map(str, paths), check=False) and any(texts)


def _undo_index(after: str, current: str, before: str) -> str:
    """Take back the index entries of one run. Entries of later runs stay."""
    key = lambda line: (re.search(r"\[\[([^\]|#]+)", line) or [None, line])[1].strip()
    added, removed = ([x for x in a.split("\n") if x.strip() and x not in b.split("\n")] for a, b in ((after, before), (before, after)))
    old, out = {key(x): x for x in removed}, []
    for line in current.split("\n"):
        if line in added:
            if key(line) in old:
                out.append(old.pop(key(line)))
        else:
            out.append(line)
    present = {key(x) for x in out}
    return "\n".join(out).rstrip("\n") + "\n" + "".join(x + "\n" for k, x in old.items() if k not in present)
