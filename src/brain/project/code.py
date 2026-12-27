"""Read the code of a registered project at one commit, for questions about it (docs/13 section 12).

Only objects of Git are read, never the files in the folder. So text that nobody committed, for example a file with passwords that Git ignores, stays
out, and the lines of a question cannot move. Nothing in the project runs: the Git commands here use no hook, no filter, no pager and no network,
also if the settings of the repository name one."""
import hashlib
import os
import re
import shutil

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.git import _env
from ..core.helper import run_apart
from . import registry

MAX_BYTES = 1_000_000
SHOWN, FOUND = 400, 50  # lines of a file and results of a search in one answer
PLACE_LINES = 80  # a longer part of a file is not an exact place
KINDS = {"tree": "folder", "blob": "file", "commit": "submodule"}
APART = {"GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "none", "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1", "GIT_OPTIONAL_LOCKS": "0"}
SETTINGS = ["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "--no-pager", "--literal-pathspecs"]


def fix(cfg: Config, project: str, ref: str = "HEAD") -> dict:
    """The project and the full name of the commit. A session keeps both, so all its questions are about the same text."""
    row = _project(cfg, project)
    commit = _git(row["root_ref"], "rev-parse", "--verify", "--quiet", "--end-of-options", ref + "^{commit}", ok=(0, 1, 128)).decode().strip()
    if not commit:
        raise BrainError("CODE_NO_COMMIT", f"{row['name']} has no commit {ref[:80]}", "The folder must be in a Git repository, and the code must be committed")
    where = {"project_id": row["project_id"], "commit": commit}
    if not _entries(row["root_ref"], commit, ""):
        raise BrainError("CODE_NO_COMMIT", f"The commit has no files in the folder of {row['name']}", "Commit the code first, or name another commit")
    return where


def view(cfg: Config, where: dict, path: str = "", lines: str | None = None, find: str | None = None) -> dict:
    """A folder, a part of a file with line numbers, or the lines that have a text."""
    row, commit = _project(cfg, where["project_id"]), where["commit"]
    root, path = row["root_ref"], _clean(path)
    out = {"contract": "CodeView/1", "ok": True, **where, "project": row["name"], "newest": _head(root) == commit, "path": path}
    if find is not None:
        return out | _find(root, commit, path, find)
    kind = "folder" if not path else _entry(root, commit, path)["kind"]
    if kind == "folder":
        return out | {"entries": [{k: x[k] for k in ("path", "kind", "bytes")} for x in _entries(root, commit, path + "/" if path else "")]}
    text = _lines(root, commit, path)
    first, last = _range(lines, len(text)) if lines else (1, len(text))
    end = min(last, first + SHOWN - 1)
    return out | {"lines": [first, end] if text else None, "total_lines": len(text), "next": end + 1 if end < last else None, "untrusted_text": _numbered(text, first, end)}


def place(cfg: Config, where: dict, path: str, first: int, last: int, quote: str) -> dict:
    """Check that these lines are in the commit and have the quoted words. The words are not stored, only a hash of the lines."""
    text = _lines(_project(cfg, where["project_id"])["root_ref"], where["commit"], path := _clean(path))
    _inside(first, last, len(text))
    if last - first >= PLACE_LINES:
        raise BrainError("CODE_LINES", f"{path}:{first}-{last} has more than {PLACE_LINES} lines", "Name the exact place. A question can have several")
    part = "\n".join(text[first - 1:last])
    if len("".join(quote.split())) < 6 or " ".join(quote.split()) not in " ".join(part.split()):
        raise BrainError("CODE_QUOTE", f"The quote is not in {path}:{first}-{last}, or it is too short", "Read the lines again with: brain learner code. Copy at least 6 characters exactly, without the line number", 2)
    return {"path": path, "lines": [first, last], "sha256": hashlib.sha256(part.encode()).hexdigest()}


def places(cfg: Config, item_id: str, code: dict) -> dict:
    """The places of a stored question, with their text at its commit, and whether the newest commit still has these lines."""
    row = _project(cfg, code["project_id"])
    root, commit, head, out = row["root_ref"], code["commit"], _head(row["root_ref"]), []
    for p in code["places"]:
        first, last = p["lines"]
        text = _lines(root, commit, p["path"])
        part = "\n".join(text[first - 1:last])
        if hashlib.sha256(part.encode()).hexdigest() != p["sha256"]:
            raise BrainError("CODE_DIFFERS", f"{p['path']}:{first}-{last} is not the text of the question", "The registered folder has another repository now", 4)
        try:
            now = "same" if f"\n{part}\n" in "\n" + "\n".join(_lines(root, head, p["path"])) + "\n" else "changed"
        except BrainError:
            now = "gone"
        out.append({"path": p["path"], "lines": p["lines"], "now": now, "untrusted_text": _numbered(text, first, last)})
    return {"contract": "CodeView/1", "ok": True, "project_id": code["project_id"], "commit": commit, "project": row["name"], "newest": head == commit, "item_id": item_id, "places": out}


def _project(cfg: Config, name: str):
    c = db.open_state(cfg.state)
    try:
        row = registry._named(c, [name])[0]
    finally:
        c.close()
    if not os.path.isdir(row["root_ref"]) or os.path.realpath(row["root_ref"]) != row["root_ref"]:
        raise BrainError("FOLDER_MISSING", f"The folder of {row['name']} is missing, or it is a link now", "Register it again: brain project remove, then brain project add")
    return row


def _git(root: str, *args: str, ok: tuple = (0,)) -> bytes:
    if not shutil.which("git"):
        raise BrainError("GIT_MISSING", "Git is not installed", exit_code=3)
    r = run_apart(["git", *SETTINGS, "-C", root, *args], capture_output=True, env=_env(False) | APART)
    if r.returncode not in ok:
        raise BrainError("CODE_UNREADABLE", f"git {args[0]}: {r.stderr.decode(errors='replace').strip()[:300]}", "The commit can be gone, or this copy of the repository is not complete", 3)
    return r.stdout


def _head(root: str) -> str:
    return _git(root, "rev-parse", "--verify", "--quiet", "HEAD^{commit}", ok=(0, 1, 128)).decode().strip()


def _clean(path: str) -> str:
    """A path inside the registered folder, as Git writes it."""
    path = path.removesuffix("/")
    if path in ("", "."):
        return ""
    if any(part in ("", ".", "..") for part in path.split("/")) or "\0" in path:
        raise BrainError("CODE_PATH", f"{path[:200]} is not a path inside the project", "Name it from the folder of the project, for example src/app.py")
    return path


def _entries(root: str, commit: str, path: str) -> list[dict]:
    """What the commit has at this path. The registered folder can be a part of a repository: then the rest of the repository is not visible."""
    before = _git(root, "rev-parse", "--show-prefix").decode().removesuffix("\n")
    out = []
    for line in _git(root, "ls-tree", "-z", "-l", "--full-tree", commit, *(["--", before + path] if before + path else [])).split(b"\0")[:-1]:
        about, _, name = line.partition(b"\t")
        mode, kind, oid, size = about.split()
        out.append({"path": name.decode(errors="replace").removeprefix(before), "kind": "link" if mode == b"120000" else KINDS[kind.decode()], "bytes": int(size) if size != b"-" else None, "oid": oid.decode()})
    return out


def _entry(root: str, commit: str, path: str) -> dict:
    found = [x for x in _entries(root, commit, path) if x["path"] == path]
    if not found:
        raise BrainError("CODE_PATH", f"{path[:200]} is not in commit {commit[:12]}", "List the files with: brain learner code --session SESSION")
    return found[0]


def _lines(root: str, commit: str, path: str) -> list[str]:
    """Lines as an editor counts them. A link is not followed."""
    x = _entry(root, commit, path)
    if x["kind"] != "file" or x["bytes"] > MAX_BYTES:
        raise BrainError("CODE_NOT_TEXT", f"{path} is {'a ' + x['kind'] if x['kind'] != 'file' else 'too large'}", "Choose a text file")
    data = _git(root, "cat-file", "blob", x["oid"])
    try:
        text = data.decode()
    except UnicodeDecodeError:
        text = "\0"
    if "\0" in text:
        raise BrainError("CODE_NOT_TEXT", f"{path} is not text", "Choose a text file")
    return [line.removesuffix("\r") for line in text.removesuffix("\n").split("\n")] if text else []


def _range(text: str, total: int) -> tuple[int, int]:
    found = re.fullmatch(r"(\d{1,9})(?:-(\d{1,9}))?", text)
    if not found:
        raise BrainError("USAGE", "--lines is one line or a range, for example 10-40")
    first = int(found[1])
    last = min(int(found[2] or first), total) if first <= total else int(found[2] or first)
    _inside(first, last, total)
    return first, last


def _inside(first: int, last: int, total: int) -> None:
    if not 1 <= first <= last <= total:
        raise BrainError("CODE_LINES", f"Lines {first}-{last} are not in the file. It has {total}", "Read the file again with: brain learner code")


def _numbered(text: list[str], first: int, last: int) -> str:
    return "\n".join(f"{n}\t{text[n - 1]}" for n in range(first, last + 1))


def _find(root: str, commit: str, path: str, text: str) -> dict:
    if not text.strip() or "\n" in text or "\0" in text:
        raise BrainError("USAGE", "--find needs a text on one line")
    if path:
        _entry(root, commit, path)
    before = _git(root, "rev-parse", "--show-prefix").decode().removesuffix("\n")
    rows = _git(root, "grep", "-n", "-z", "-I", "-F", "--no-textconv", "--no-recurse-submodules", "--full-name", "--no-color", "--no-column", "--no-heading", "--no-break",
                "-e", text, commit, "--", path or ".", ok=(0, 1)).decode(errors="replace").split("\n")[:-1]
    found = [m.groups() for row in rows if (m := re.match(r"[0-9a-f]+:([^\0]*)\0(\d+)[\0:](.*)", row, re.S))]
    return {"find": text, "count": len(found), "found": [{"path": p.removeprefix(before), "line": int(n), "untrusted_text": line.strip()[:200]} for p, n, line in found[:FOUND]]}
