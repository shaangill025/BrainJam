"""A wiki run that nobody watches. It writes in its own worktree and ends as a commit on the branch `proposal/<run>`. Only a person merges it.

The MCP profile `author` is the only way to such a run (docs/17, T1): `Work` is one run and lives as long as the server. It counts what passes
through the server and stops at the limits of brain.toml, which it reads once at the start.

After it made the worktree, Git never runs inside it, and only the files that this run wrote, with exactly the text that it wrote, get into the proposal. So a hook,
a setting, a link or another file that somebody puts there has no effect."""
import fcntl
import json
import os
import re
import shutil
import sys
import time
import unicodedata
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.git import git, git_bytes, separate_index
from ..core.ids import new_id, now
from ..core.paths import write_atomic
from ..core.revisions import sha
from ..core.untrusted import lines, words
from . import claims, private, run
from .check import FOLDERS, check
from .index import is_index

FOLDER = "proposals"  # in the data folder
NAME = re.compile(rf"wiki/(?:index\.md|index/[A-Za-z0-9_-]+\.md|(?:{'|'.join(FOLDERS.values())})/[^/\\\x00-\x1f\x7f]+\.md)")
REVISION = re.compile(r"\b[a-z]+_[A-Za-z0-9]+\.r\d+\b")
SIZE = 200_000  # characters of one file
LOG = "wiki/log.md"
KEEP = "What is written can still become a proposal: call wiki_submit now"
SETTING = "Only the user can change a limit: [unattended] in brain.toml, before the server starts"


class Work:
    """The functions behind the tools of `author`."""

    def __init__(self, cfg: Config, seen: str = ""):
        self.cfg, self.limits, self.clocks = cfg, cfg.unattended, (time.time(), time.monotonic())
        self.context, self.tokens_in, self.tokens_out = _tokens(seen), 0, 0
        self.run, self.lock, self.over, self.base = None, None, False, None
        self.read, self.files, self.known = set(), {}, set()  # sources that were opened; hash of each written file; revisions that the wiki cited before

    # ---- limits

    def charge(self, name: str, given: dict) -> None:
        """Before each call. The model reads its complete conversation again for each call; without a cache, it costs all of this again."""
        size = _tokens(json.dumps(given, ensure_ascii=False))
        self.tokens_in += self.context
        self.tokens_out += size
        self.context += size
        month = self._save()
        if name == "wiki_submit":
            return
        limits, hint = self.limits, (KEEP + ". " if self.run and not self.over else "") + SETTING
        if self._minutes() >= limits["max_minutes"]:
            raise BrainError("LIMIT_TIME", f"The limit of {limits['max_minutes']} minutes is reached", hint, 4)
        if self._cost() >= limits["max_cost_usd"]:
            raise BrainError("LIMIT_COST", f"The limit of {limits['max_cost_usd']} US dollars is reached, as brain estimates it", hint, 4)
        if month + self._cost() >= limits["max_cost_usd_month"]:
            raise BrainError("LIMIT_MONTH", f"The limit of {limits['max_cost_usd_month']} US dollars for all unattended runs of this month is reached, as brain estimates it", hint, 4)

    def answered(self, result: dict) -> None:
        self.context += _tokens(json.dumps(result, ensure_ascii=False))

    def opened(self, result: dict) -> None:
        """A tool read this. The text of one source too many is not given out."""
        if result.get("contract") == "ReadResult/1" and result["layer"] == "evidence":
            doc = result["id"].rpartition(".r")[0]
            self._sources(self.read | self._cited() | {doc})
            self.read.add(doc)

    def _sources(self, docs: set[str]) -> None:
        if len(docs) > self.limits["max_sources"]:
            raise BrainError("LIMIT_SOURCES", f"The limit of {self.limits['max_sources']} sources is reached. A source counts if the run opens it or newly cites it", SETTING, 4)

    def _cited(self, **more: str) -> set[str]:
        texts = {**{n: (self._now(n) or b"").decode() for n in self.files}, **more}
        return {r.rpartition(".r")[0] for t in texts.values() for r in REVISION.findall(t) if r not in self.known}

    def _minutes(self) -> float:
        return max(time.time() - self.clocks[0], time.monotonic() - self.clocks[1]) / 60  # one of them stops in sleep, a person can change the other

    def _cost(self) -> float:
        return (self.tokens_in * self.limits["usd_per_million_in"] + self.tokens_out * self.limits["usd_per_million_out"]) / 1e6

    def _save(self) -> float:
        """Write down what this run used. Returns the cost of the other runs of this month."""
        with _state(self.cfg) as c:
            if self.run:
                c.execute("UPDATE run SET tokens_in=?, tokens_out=?, cost_usd=? WHERE run_id=?", (self.tokens_in, self.tokens_out, self._cost(), self.run))
            return c.execute("SELECT COALESCE(sum(cost_usd), 0) FROM run WHERE workspace='proposal' AND started_at>=? AND run_id<>?", (datetime.now(UTC).strftime("%Y-%m-01"), self.run or "")).fetchone()[0]

    def _report(self, ok: bool = True, **more) -> dict:
        left = {"minutes": round(max(self.limits["max_minutes"] - self._minutes(), 0), 1), "cost_usd": round(max(self.limits["max_cost_usd"] - self._cost(), 0), 4),
                "sources": max(self.limits["max_sources"] - len(self.read | self._cited()), 0) if not self.over else 0}
        return {"contract": "Proposal/1", "ok": ok, "run_id": self.run, "status": "proposed" if self.over else "open", "files": sorted(self.files), "left": left, **more}

    # ---- the run

    def begin(self, op: str, model: str | None = None) -> dict:
        if self.run:
            raise BrainError("ONE_RUN", f"This server already had its run, {self.run}", "One start of the server is one run, so that the limits hold", 4)
        cfg, name = self.cfg, new_id("run")
        base = git(cfg.vault, "rev-parse", "HEAD")
        self.lock = _lock(cfg, name)
        with _state(cfg) as c:
            c.execute("INSERT INTO run(run_id,op,actor,model,started_at,workspace,base_commit) VALUES(?,?,'agent',?,?,'proposal',?)", (name, op, " ".join(model.split())[:100] if model else None, now(), base))
        self.run, self.base = name, base
        _make(cfg, name, base)
        self.known = set(REVISION.findall(git_bytes(cfg.vault, "grep", "-h", "-E", r"_[A-Za-z0-9]+\.r[0-9]", base, "--", "wiki", check=False).decode(errors="replace")))
        self._save()
        return self._report(untrusted_text=(git_bytes(cfg.vault, "cat-file", "blob", f"{base}:SCHEMA.md", check=False)).decode(errors="replace"))

    def open(self, path: str, start: int = 0, max_chars: int = 20000) -> dict:
        """The exact text of a file in this proposal, with its hash. `kb_read` shows the vault, without the properties of a page."""
        self._need()
        data = self._now(_name(path))
        if data is None:
            raise BrainError("PAGE_NOT_FOUND", f"{path} does not exist", "To create it, use wiki_write without expected_sha256")
        text, piece = data.decode(errors="replace"), data.decode(errors="replace")[start:start + max_chars]
        end = start + len(piece)
        return self._report(path=path, sha256=sha(data), chars=len(text), next=end if end < len(text) else None, untrusted_text=piece)

    def write(self, path: str, *, content: str | None = None, old: str | None = None, new: str | None = None, expected_sha256: str | None = None) -> dict:
        """The complete text, or one place `old` that becomes `new`."""
        self._need()
        name = _name(path)
        before = self._now(name)
        if expected_sha256 != (sha(before) if before is not None else None):
            raise BrainError("WIKI_STALE", f"{name} is not as you expect" if before is not None else f"{name} does not exist", "Read it again with wiki_open, which gives sha256. For a new page, leave expected_sha256 out", 4)
        if (content is None) == (old is None) or (old is None) != (new is None):
            raise BrainError("USAGE", "Give `content`, or `old` and `new`")
        if old is not None:
            text = (before or b"").decode(errors="replace")
            if text.count(old) != 1:
                raise BrainError("WIKI_PLACE", f"`old` is {text.count(old)} times in {name}. It must be there once.", "Copy more of the text around it from wiki_open")
            content = text.replace(old, new)
        if "\0" in content or "\r" in content or len(content) > SIZE:
            raise BrainError("USAGE", f"The text has a character that is not permitted, or more than {SIZE} characters")
        try:
            data = (content.rstrip("\n") + "\n").encode()
        except UnicodeEncodeError:
            raise BrainError("USAGE", "The text is not valid Unicode")
        if _decisions(content) != _decisions(self._base(name).decode(errors="replace")):
            raise BrainError("USER_DECISION", f"{name} would have a new, a changed or no longer the same line with [decision:: …]", "Only the user decides. Leave these lines as they were", 4)
        with _state(self.cfg) as c:
            private.refuse(c, name, content, self._base(name).decode(errors="replace"))
            fresh = {r for r in REVISION.findall(content) if r not in self.known}
            if unknown := sorted(r for r in fresh if not c.execute("SELECT 1 FROM revision WHERE rev_id=?", (r,)).fetchone()):
                raise BrainError("REVISION_UNKNOWN", f"No revision {unknown[0][:80]}")
        self._sources(self.read | self._cited(**{name: content}))
        if before is None and (same := self._same_name(name)):
            raise BrainError("WIKI_NAME", f"{same} has almost the same name", "Some computers cannot keep both. Change that page, or choose another name", 4)
        pages = [n for n in {*self.files, name} if not is_index(n)]
        if len(pages) > run.PAGES or sum(not self._base(n) for n in pages) > run.NEW_PAGES:
            raise BrainError("LIMIT_PAGES", f"One proposal can change {run.PAGES} pages, {run.NEW_PAGES} of them new", KEEP, 4)
        folder = _worktree(self.cfg, self.run)
        _no_link(folder, name)
        write_atomic(folder, name, data)
        self.files[name] = sha(data)
        return self._report(path=name, sha256=sha(data))

    def check(self) -> dict:
        with self._stage("(not submitted)") as (report, asks, _):
            return self._report(ok=report["ok"], findings=report["findings"], questions=asks)

    def submit(self, summary: str, sources: list[str] = ()) -> dict:
        summary = " ".join(summary.split())[:200]
        self._need()
        with _state(self.cfg) as c:
            private.refuse(c, "The summary", summary)
            hidden = private.documents(c)
            for rev in sources:
                if not c.execute("SELECT 1 FROM revision WHERE rev_id=?", (rev,)).fetchone():
                    raise BrainError("REVISION_UNKNOWN", f"No revision {rev[:80]}")
                if rev.rpartition(".r")[0].lower() in hidden:
                    raise BrainError("PRIVATE_SOURCE", f"{rev} is private", "Only an attended run can use it", 4)
            row = c.execute("SELECT op, model FROM run WHERE run_id=?", (self.run,)).fetchone()
        self._sources(self.read | self._cited() | {r.rpartition(".r")[0] for r in sources})
        with self._stage(summary) as (report, asks, _):
            if not report["ok"]:
                return self._report(ok=False, stopped_by="check", findings=report["findings"], questions=asks)
            made = run._write_commit(self.cfg.vault, self.base, f"{row['op']}: {summary}", {"Run": self.run, "Op": row["op"], "Actor": "agent", "Model": row["model"], "Source": " ".join(dict.fromkeys(sources))}, branch=_branch(self.run))
        with _state(self.cfg) as c:
            c.execute("UPDATE run SET status='proposed', ended_at=?, result_commit=? WHERE run_id=?", (now(), made, self.run))
        out, self.over = self._report(findings=report["findings"], questions=asks), True
        _remove(self.cfg, self.run)
        self.lock.close()
        return {**out, "status": "proposed", "commit": made, "command": f"brain wiki merge {self.run}"}

    @contextmanager
    def _stage(self, title: str):
        self._need()
        if not self.files:
            raise BrainError("WIKI_NOT_CHANGED", "This run has not written a file", exit_code=4)
        cfg, op = self.cfg, _row(self.cfg, self.run)["op"]
        texts = {n: self._now(n) for n in self.files}
        with separate_index(cfg.vault, self.base), _state(cfg) as c:
            for n, data in texts.items():
                private.refuse(c, n, data.decode(), self._base(n).decode(errors="replace"))
                run._stage(cfg.vault, n, data.decode())
            changed = [n for n in git(cfg.vault, "diff", "--cached", "--name-only", "--no-renames", "-z", self.base, index=True).split("\0") if n]
            if not changed:
                raise BrainError("WIKI_NOT_CHANGED", "The files are the same as before", exit_code=4)
            run._stage(cfg.vault, LOG, f"{self._base(LOG).decode(errors='replace').rstrip()}\n\n## [{date.today()}] {op} | {title}\n")
            report, _ = check(cfg, staged=True, vault=cfg.vault, before=self.base)
            asks = [{"about": "human_line", **x} for x in run._lost_human_lines(cfg.vault, c, self.base, [n for n in changed if self._base(n)])]  # the person decides at the merge
            yield report, asks, changed

    def _need(self) -> None:
        if not self.run:
            raise BrainError("NO_RUN", "No run is open", "Start with wiki_begin", 4)
        if self.over:
            raise BrainError("NO_RUN", "This proposal is complete. A person decides about it.", f"brain wiki merge {self.run}, in a terminal", 4)

    def _base(self, name: str) -> bytes:
        return run._blob(self.cfg.vault, self.base, name) or b""

    def _now(self, name: str) -> bytes | None:
        """The text that this run wrote, else the one of the commit where it started."""
        if name not in self.files:
            return run._blob(self.cfg.vault, self.base, name)
        folder = _worktree(self.cfg, self.run)
        _no_link(folder, name)
        try:
            data = (folder / name).read_bytes()
        except OSError:
            data = b""
        if sha(data) != self.files[name]:
            raise BrainError("PROPOSAL_CHANGED", f"Something else changed {name} in the worktree of this run", "Nothing of this run is safe to use. Tell the user: brain wiki drop " + self.run, 4)
        return data

    def _same_name(self, name: str) -> str | None:
        flat = lambda n: unicodedata.normalize("NFC", n).casefold()
        names = {*git(self.cfg.vault, "ls-tree", "-r", "--name-only", "-z", self.base, "--", "wiki").split("\0"), *self.files}
        return next((n for n in names if n != name and flat(n) == flat(name)), None)


def _tokens(text: str) -> int:
    return len(text.encode(errors="replace")) // 3 + 1  # English has about 4 characters in a token; this is a little more than the real number


def _decisions(text: str) -> list[str]:
    return sorted(x.strip() for x in text.replace("\r\n", "\n").split("\n") if "[decision::" in x)


def _name(path: str) -> str:
    if path == LOG:
        raise BrainError("WIKI_PATH", "brain writes the entry in wiki/log.md itself, from the summary of wiki_submit")
    if not NAME.fullmatch(path) or path.split("/")[-1].startswith("."):
        raise BrainError("WIKI_PATH", f"{path[:200]} is not a page or an index file of the wiki", "For example wiki/concepts/timeouts.md or wiki/index.md")
    return path


# ---- the worktree and the branch

def _branch(name: str) -> str:
    return f"refs/heads/proposal/{name}"


def _worktree(cfg: Config, name: str) -> Path:
    return cfg.data.resolve() / FOLDER / name


def _no_link(folder: Path, name: str) -> None:
    for p in [folder, *(folder.joinpath(*Path(name).parts[:i + 1]) for i in range(len(Path(name).parts)))]:
        if p.is_symlink() or p != folder / name and p.exists() and not p.is_dir():
            raise BrainError("PATH_OUTSIDE_ROOT", f"{name}: a link or another file is in the way in the worktree of this run", "Nothing was read or written", 4)


def _make(cfg: Config, name: str, base: str) -> None:
    """Only wiki/ gets files: a copy of raw/ would survive `brain forget`."""
    folder, quiet = _worktree(cfg, name), ("-c", "core.hooksPath=/dev/null")
    folder.parent.mkdir(exist_ok=True)
    git(cfg.vault, *quiet, "worktree", "add", "--quiet", "--no-checkout", "-b", f"proposal/{name}", str(folder), base)
    git(folder, *quiet, "read-tree", base)
    here, rest = [], []
    for row in filter(None, git(folder, *quiet, "ls-files", "-s", "-z").split("\0")):
        path = row.split("\t", 1)[1]
        (here if path.startswith("wiki/") and row.startswith("100") else rest).append(path)
    git_bytes(folder, *quiet, "update-index", "--skip-worktree", "-z", "--stdin", data="\0".join(rest).encode())
    git_bytes(folder, *quiet, "checkout-index", "-z", "--stdin", data="\0".join(here).encode())
    (folder / "wiki").mkdir(exist_ok=True)


def _remove(cfg: Config, name: str) -> None:
    """Only the folder of this run. Links in it are removed, not followed."""
    folder = _worktree(cfg, name)
    if folder.is_symlink():
        folder.unlink()
    elif folder.exists():
        shutil.rmtree(folder)
    git(cfg.vault, "worktree", "remove", "--force", "--force", str(folder), check=False)
    (cfg.data / "locks" / name).unlink(missing_ok=True)


def _lock(cfg: Config, name: str):
    """Held while the server lives. So a run without it is abandoned, also after a crash."""
    (cfg.data / "locks").mkdir(exist_ok=True)
    f = open(cfg.data / "locks" / name, "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except BlockingIOError:
        f.close()
        return None


def _alive(cfg: Config, name: str) -> bool:
    if not (cfg.data / "locks" / name).exists():
        return False
    if not (f := _lock(cfg, name)):
        return True
    f.close()
    return False


@contextmanager
def _state(cfg: Config):
    """Short writes only, so that an attended run is never blocked."""
    c = db.open_state(cfg.state)
    try:
        c.execute("PRAGMA busy_timeout=60000")
        yield c
    finally:
        c.close()


def _row(cfg: Config, name: str, c=None):
    if c is None:
        with _state(cfg) as c:
            return _row(cfg, name, c)
    row = c.execute("SELECT * FROM run WHERE run_id=? AND workspace='proposal'", (name,)).fetchone()
    if not row:
        raise BrainError("RUN_UNKNOWN", f"{name[:80]} is not a proposal", "List them with: brain wiki proposals")
    return row


# ---- commands of the user

def report(cfg: Config) -> dict:
    out = []
    with _state(cfg) as c:
        for r in c.execute("SELECT * FROM run WHERE workspace='proposal' AND status IN ('open','proposed') ORDER BY run_id").fetchall():
            state = "waiting" if r["status"] == "proposed" else "running" if _alive(cfg, r["run_id"]) else "abandoned"
            done = r["result_commit"] if state == "waiting" else None
            out.append({"run_id": r["run_id"], "state": state, "op": r["op"], "model": r["model"], "started_at": r["started_at"], "title": git(cfg.vault, "log", "-1", "--format=%s", done, check=False) if done else None,
                        "files": run._between(cfg.vault, f"{done}^", done) if done else [], "tokens_in": r["tokens_in"], "tokens_out": r["tokens_out"], "cost_usd": round(r["cost_usd"], 4)})
    return {"contract": "ProposalList/1", "ok": True, "proposals": out}


def drop(cfg: Config, name: str) -> dict:
    """Remove a proposal that waits or was abandoned. Its changes are kept as a patch."""
    row = _row(cfg, name)
    if row["status"] not in ("open", "proposed"):
        raise BrainError("PROPOSAL_ENDED", f"{name} is {row['status']}", "To undo a merge: brain wiki revert " + name, 4)
    lock = _lock(cfg, name)
    if not lock:
        raise BrainError("PROPOSAL_RUNNING", f"{name} is still running", "Stop its agent program first", 4)
    try:
        vault, base, patch = cfg.vault, row["base_commit"], None
        with separate_index(vault, row["result_commit"] or base):
            if row["status"] == "open":
                root = _worktree(cfg, name)
                for folder, dirs, files in os.walk(root / "wiki") if not root.is_symlink() and not (root / "wiki").is_symlink() else ():
                    for f in files:
                        p = Path(folder) / f
                        if p.suffix == ".md" and not p.is_symlink() and p.is_file():
                            run._stage(vault, p.relative_to(root).as_posix(), p.read_bytes().decode(errors="replace"))
            data = git_bytes(vault, "diff", "--cached", "--binary", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", base)
        if data:
            patch = write_atomic(cfg.data, f"aborted/{name}.patch", data)
            patch.chmod(0o600)
        with _state(cfg) as c, db.transaction(c):
            if not c.execute("UPDATE run SET status='rolled_back', ended_at=? WHERE run_id=? AND status IN ('open','proposed')", (now(), name)).rowcount:
                raise BrainError("PROPOSAL_ENDED", f"{name} ended in the meantime", exit_code=4)
        _remove(cfg, name)
        git(vault, "update-ref", "-d", _branch(name), check=False)
        return {"contract": "WikiRun/1", "ok": True, "run_id": name, "op": row["op"], "status": "rolled_back", "started_at": row["started_at"], "base": base, "commit": None, "patch": str(patch) if patch else None}
    finally:
        lock.close()


def merge(cfg: Config, name: str, *, ask: bool = True) -> tuple[dict, int]:
    """Show a proposal, check the merged result, and merge it if a person at a terminal says so. For all others it only shows."""
    person, saved = ask and sys.stdin.isatty() and sys.stdout.isatty(), []
    _row(cfg, name)
    if person:
        with run.writer(cfg) as c:
            saved = _ready(cfg, c)
    with _state(cfg) as c:
        plan = _plan(cfg, c, name)
    shown = {"contract": "MergeResult/1", "ok": plan["ok"], "status": "not_confirmed", **{k: plan[k] for k in ("run_id", "op", "model", "title", "cost_usd", "files", "findings", "questions", "untrusted_diff")}, "human_files_saved": saved}
    if not plan["ok"] or not person:
        return shown, 0 if plan["ok"] else 2
    print(text(shown))
    word = plan["token"] if plan["questions"] else "merge"
    try:
        typed = input(f"\nType {word} to " + ("agree to each line under ASK and to " if plan["questions"] else "") + "merge this proposal. Enter: no change. ")
    except EOFError:
        typed = ""
    if typed.strip().lower() != word:
        raise BrainError("NOT_MERGED", "The proposal still waits. Nothing was merged.", f"To remove it: brain wiki drop {name}", 4)
    with run.writer(cfg) as c:
        saved += _ready(cfg, c)
        found = []
        again = _plan(cfg, c, name, found, write=True, expected=plan["token"])
        made = again["made"]
        run._put(cfg.vault, made, again["files"])
        run._record(c, name, made, again["sources"])
        changes = claims.sync(cfg, c, made, name, found)
    _remove(cfg, name)
    git(cfg.vault, "update-ref", "-d", _branch(name), check=False)
    return {**shown, "status": "merged", "commit": made, "claims": changes, "human_files_saved": saved, "undo": f"brain wiki revert {name}"}, 0


def _ready(cfg: Config, c) -> list[str]:
    if open_ := run._open_run(c):
        raise BrainError("WIKI_LOCKED", f"{open_['run_id']} is open", "End it with commit or abort first", 4)
    run.git_is_idle(cfg.vault)
    return run._save_human(cfg.vault)


def _plan(cfg: Config, c, name: str, found: list | None = None, *, write: bool = False, expected: str | None = None) -> dict:
    """The merged state and all checks on it. The proposal is not trusted: somebody can have changed its branch or its commit."""
    vault, row = cfg.vault, _row(cfg, name, c)
    if row["status"] != "proposed":
        raise BrainError("PROPOSAL_ENDED" if row["status"] != "open" else "PROPOSAL_OPEN", f"{name} is {'not complete' if row['status'] == 'open' else row['status']}", "List them with: brain wiki proposals", 4)
    head, done, base = run._head(vault), row["result_commit"], row["base_commit"]
    if git(vault, "rev-parse", "--verify", "--quiet", _branch(name), check=False) != done or git(vault, "rev-parse", f"{done}^@", check=False) != base:
        raise BrainError("PROPOSAL_CHANGED", f"The branch proposal/{name} is not as the run left it", f"Remove it: brain wiki drop {name}", 4)
    if git(vault, "merge-base", base, head, check=False) != base:
        raise BrainError("PROPOSAL_CHANGED", "The history of the vault was written again after this proposal", f"Remove it: brain wiki drop {name}", 4)
    for info, path in _pairs(git(vault, "diff", "--raw", "--no-renames", "--no-abbrev", "-z", base, done)):
        if path != LOG and not NAME.fullmatch(path) or info.split()[1] != "100644":
            raise BrainError("PROPOSAL_SCOPE", f"The proposal changes {path[:200]}, which is not a page of the wiki, or removes it", f"Remove it: brain wiki drop {name}", 4)
    logs = [(run._blob(vault, x, LOG) or b"").decode(errors="replace") for x in (base, done)]
    entry = logs[1].removeprefix(logs[0].rstrip()).strip()
    if not logs[1].startswith(logs[0].rstrip()) or not re.fullmatch(r"## \[\d{4}-\d\d-\d\d\] \w+ \| [^\n]+", entry):
        raise BrainError("PROPOSAL_SCOPE", "The proposal does not add exactly one entry to the log", f"Remove it: brain wiki drop {name}", 4)
    tree = run.apply(vault, base, head, done, "MERGE_CONFLICT", "The wiki changed in the same places after this proposal")
    if tree == run.without_log(vault, head):
        raise BrainError("WIKI_NOT_CHANGED", "The wiki already has everything of this proposal", f"Remove it: brain wiki drop {name}", 4)
    with run.staged(vault, head, tree, entry) as names:
        for n in names:
            private.refuse(c, n, git_bytes(vault, "cat-file", "blob", f":{n}", check=False).decode(errors="replace"), *((run._blob(vault, x, n) or b"").decode(errors="replace") for x in (base, head)))
        found = [] if found is None else found
        result, _ = check(cfg, staged=True, vault=vault, claims=found)
        asks = run._questions(cfg, c, head, names) if result["ok"] else []
        title, trailers = git(vault, "log", "-1", "--format=%s", done), run._trailers(vault, done)
        token = sha(json.dumps([head, done, asks, git(vault, "write-tree", index=True)], sort_keys=True))[:10]
        out = {"ok": result["ok"], "run_id": name, "op": row["op"], "model": row["model"], "title": title, "cost_usd": round(row["cost_usd"], 4), "files": names, "findings": result["findings"], "questions": asks, "token": token,
               "sources": trailers.get("Source", "").split(), "untrusted_diff": git_bytes(vault, "diff", "--cached", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", head).decode(errors="replace")}
        if write:
            if token != expected:
                raise BrainError("MERGE_CHANGED", "The wiki or the proposal changed after you saw it. Nothing was merged.", "Run the command again and read the new changes", 4)
            out["made"] = run._write_commit(vault, head, title, {"Run": name, "Op": row["op"], "Actor": "agent", "Model": row["model"], "Source": " ".join(out["sources"]), "Proposal": done}, approved=bool(asks))
        return out


def _pairs(rows: str) -> list[tuple[str, str]]:
    parts = rows.split("\0")
    return list(zip(parts[::2], parts[1::2]))


def diagnose(cfg: Config, c, add, repair: bool) -> list[str]:
    """Find what an interrupted run left. Only what belongs to a run that ended is removed here; the rest is for the user."""
    if not (cfg.vault / ".git").exists():
        return []
    done, rows = [], {r["run_id"]: r for r in c.execute("SELECT * FROM run WHERE workspace='proposal'")}
    refs = dict(x.split(" ") for x in git(cfg.vault, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads/proposal/", check=False).splitlines())
    folders = {p.name for p in (cfg.data / FOLDER).glob("run-*")}
    for name, r in rows.items():
        if r["status"] == "proposed":
            if refs.get(_branch(name)) == r["result_commit"]:
                add("info", "PROPOSAL_WAITS", f"A proposal of {r['started_at'][:10]} waits for you. See: brain wiki merge {name}", name)
            else:
                add("warn", "PROPOSAL_CHANGED", f"The branch of this proposal is missing or changed. Remove it: brain wiki drop {name}", name)
        elif r["status"] == "open" and not _alive(cfg, name):
            add("warn", "PROPOSAL_ABANDONED", f"An unattended run of {r['started_at'][:10]} did not end. Remove it: brain wiki drop {name}. Its changes are kept as a patch.", name)
    for name in sorted(folders | {x.removeprefix("refs/heads/proposal/") for x in refs}):
        r = rows.get(name)
        if r and (r["status"] == "open" or r["status"] == "proposed" and name not in folders):
            continue
        if r and repair:
            _remove(cfg, name)
            if r["status"] != "proposed":
                git(cfg.vault, "update-ref", "-d", _branch(name), check=False)
            done.append(f"removed the rest of {name}")
        elif r:
            add("info", "PROPOSAL_LEFT", "This run ended, but its folder or its branch is still there. Run: brain doctor --repair", name)
        else:
            add("warn", "PROPOSAL_UNKNOWN", f"The database does not know this proposal, for example after a restore. Look at it, then remove its branch: git branch -D proposal/{name}", name)
    return done


def text(r: dict) -> str:
    out = [f"{r['run_id']} {words(r['title'])}", f"{r['op']}, {r['model'] or 'model not named'}, about {r['cost_usd']:.2f} US dollars", "", *(f"   {n}" for n in r["files"])]
    if r["status"] == "merged":
        return "\n".join([*out, "", f"Merged as {r['commit'][:10]}. To undo it: {r['undo']}", *(f"claims {k}: {', '.join(v)}" for k, v in r["claims"].items())])
    out += ["", *lines(r["untrusted_diff"]), "", *(f"{f['severity']}: {f['code']} {f['target']} — {words(f['detail'])}" for f in r["findings"])]
    names = {"human_line": "ASK: this line of yours would be lost or changed", "private_text": "ASK: these new words are also in a private source"}
    out += [f"ASK: {q['detail']}" if q["about"] == "limit" else f"{names[q['about']]}, {q['file']}{':' + str(q['line']) if 'line' in q else ''}: {words(q['text'])}" for q in r["questions"]]
    if not r["ok"]:
        out += ["", "The merged pages have errors, so this proposal cannot be merged as it is.", f"To remove it: brain wiki drop {r['run_id']}"]
    elif not (sys.stdin.isatty() and sys.stdout.isatty()):
        out += ["", f"Nothing was changed. Only the user can merge it, in a terminal: brain wiki merge {r['run_id']}"]
    return "\n".join(out)
