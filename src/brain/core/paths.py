import os
import tempfile
from pathlib import Path

from .errors import BrainError


def safe_path(root: Path, relative: str) -> Path:
    """The only way to build a path for a write. Follows links, then requires the result to be inside root."""
    base = root.resolve()
    target = (base / relative).resolve()
    if Path(relative).is_absolute() or ".." in Path(relative).parts or not target.is_relative_to(base):
        raise BrainError("PATH_OUTSIDE_ROOT", f"{relative} is outside {root}", "A symbolic link or '..' leaves the folder")
    return target


def write_atomic(root: Path, relative: str, data: bytes) -> Path:
    """Write a complete file or nothing."""
    target = safe_path(root, relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return target
