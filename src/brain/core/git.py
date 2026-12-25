import os
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .errors import BrainError
from .helper import run_apart

IDENTITY = ["-c", "user.name=brain", "-c", "user.email=brain@localhost", "-c", "commit.gpgsign=false"]


def git_bytes(vault: Path, *args: str, data: bytes | None = None, check: bool = True) -> bytes:
    """Exact output for file contents. Uses the index of the commit in progress, if there is one."""
    r = run_apart(["git", "-C", str(vault), *args], input=data, capture_output=True, env=_env(True))
    if check and r.returncode:
        raise BrainError("GIT_FAILED", f"git {args[0]}: {r.stderr.decode(errors='replace').strip()}", exit_code=3)
    return r.stdout if r.returncode == 0 else b""


def _env(index: bool) -> dict:
    """A hook's GIT_DIR must not redirect us. Its index is needed only to read what the commit will contain."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or index and k == "GIT_INDEX_FILE"}


def git(vault: Path, *args: str, check: bool = True, index: bool = False) -> str:
    if not shutil.which("git"):
        raise BrainError("GIT_MISSING", "Git is not installed", exit_code=3)
    r = run_apart(["git", "-C", str(vault), *args], capture_output=True, text=True, env=_env(index))  # Ctrl-C must not stop a commit in the middle
    if check and r.returncode:
        raise BrainError("GIT_FAILED", f"git {args[0]}: {(r.stderr or r.stdout).strip()}", exit_code=3)
    return r.stdout.strip() if r.returncode == 0 else ""


@contextmanager
def separate_index(vault: Path, tree: str):
    """A separate Git index. The user's own index stays as it is."""
    with tempfile.TemporaryDirectory(prefix="brain-") as folder:
        before = os.environ.get("GIT_INDEX_FILE")
        os.environ["GIT_INDEX_FILE"] = str(Path(folder) / "index")
        try:
            git(vault, "read-tree", tree, index=True)
            yield
        finally:
            os.environ.pop("GIT_INDEX_FILE") if before is None else os.environ.update(GIT_INDEX_FILE=before)


def activate(vault: Path, data: Path) -> None:
    """Git settings are not part of a clone. The hook must find this program and this data."""
    git(vault, "config", "core.hooksPath", ".githooks")
    git(vault, "config", "brain.program", str(Path(sys.argv[0]).absolute()))
    git(vault, "config", "brain.data", str(data.absolute()))


def remove_as_brain(vault: Path, paths: list[str], subject: str, run_id: str, trailer: str) -> str | None:
    """Take these paths out of the last commit with a new one. A path that is not there any more is left out, so a second run continues the first."""
    git(vault, "--literal-pathspecs", "rm", "--cached", "--quiet", "--ignore-unmatch", "--", *paths)
    known = [p for p in git(vault, "--literal-pathspecs", "ls-tree", "-r", "--name-only", "-z", "HEAD", "--", *paths).split("\0") if p]
    if not known:
        return None
    message = f"{subject}\n\nBrain-Run: {run_id}\nBrain-Op: acquire\nBrain-Actor: brain\n{trailer}"
    git(vault, "--literal-pathspecs", *IDENTITY, "commit", "--no-verify", "--quiet", "-m", message, "--", *known)
    return git(vault, "rev-parse", "HEAD")


def commit_as_brain(vault: Path, paths: list[str], subject: str, run_id: str, op: str) -> str | None:
    """Commit only these paths, with run trailers. Other staged or changed files stay as they are."""
    git(vault, "add", "--", *paths)
    if not git(vault, "status", "--porcelain", "--", *paths):
        return None
    message = f"{subject}\n\nBrain-Run: {run_id}\nBrain-Op: {op}\nBrain-Actor: brain"
    git(vault, *IDENTITY, "commit", "--no-verify", "--quiet", "-m", message, "--", *paths)
    return git(vault, "rev-parse", "HEAD")
