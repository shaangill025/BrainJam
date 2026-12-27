"""Connector for a folder of the Obsidian Web Clipper. It only reads there: each clip is copied, and the original stays as it is. The properties of a
clip are data. Only the title, address, author and dates are used, so no property can choose a label, a queue or another file."""
import errno
import os
import re
import stat
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from ..core.config import Config
from ..core.errors import BrainError
from .fetch import Refused
from .local import TEXT, split_properties
from .text import canonical_url

DATE = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?!\d)", re.A)
NO_ADDRESS = "no web address in the properties, so it is not a clip"
LINK = "a link to another place, not followed"
NAMED = 10  # files that the report names


def read_clips(cfg: Config, folder: Path, limit: int) -> tuple[list[tuple[bytes, dict]], Counter, list[str]]:
    """(clips with their SourceItem/1 objects, skipped files by reason, names of files with a problem). If two files clip one page, the newer one
    counts: `created`, then the longer name, because Obsidian adds a number to the name of the second file. This order is the same in each run."""
    folder, best, skipped, problems, size = folder.resolve(), {}, Counter(), [], 0
    for path in _files(cfg, folder, skipped):
        try:
            data = _read(path, cfg.fetch["max_bytes"])
            item = _item(data, path)
        except Refused as e:
            skipped[e.reason] += 1
            problems += [path.relative_to(folder).as_posix().encode(errors="replace").decode()] if e.reason not in (NO_ADDRESS, LINK) else []
            continue
        size += len(data)
        if size > limit:
            raise BrainError("FILE_TOO_LARGE", f"The clips have more than {limit} bytes together", "Import the folders in it one after the other")
        key, order = canonical_url(item["url"]), (item.pop("created"), len(path.name), path.name, str(path))
        if key in best:
            skipped["an older clip of the same page"] += 1
        if key not in best or order > best[key][0]:
            best[key] = order, data, item
    return [(data, item) for _, data, item in best.values()], skipped, problems


def _files(cfg: Config, folder: Path, skipped: Counter):
    """Not hidden folders, because Obsidian keeps its settings and its trash there, and not what `brain` stores itself."""
    own = {cfg.vault.resolve(), cfg.data.resolve()}
    for top, folders, names in os.walk(folder):
        links = [n for n in folders if (Path(top) / n).is_symlink()]
        skipped[LINK] += len(links)
        folders[:] = sorted(n for n in folders if not n.startswith(".") and n not in links and Path(top) / n not in own)
        yield from (Path(top) / n for n in sorted(names) if n.lower().endswith((".md", ".markdown")) and not n.startswith("."))


def _read(path: Path, largest: int) -> bytes:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)  # a pipe with the name of a note must not stop the program
    except OSError as e:
        raise Refused("failed", LINK if e.errno == errno.ELOOP else "the file cannot be read")
    with os.fdopen(fd, "rb") as f:
        about = os.fstat(fd)
        if not stat.S_ISREG(about.st_mode):
            raise Refused("failed", "not a normal file")
        if about.st_size > largest:
            raise Refused("failed", f"more than {largest} bytes")
        return f.read(largest)


def _item(data: bytes, path: Path) -> dict:
    try:
        own, body = split_properties(data.decode("utf-8-sig").replace("\r\n", "\n"))
    except UnicodeDecodeError:
        raise Refused("failed", "not UTF-8 text")
    address = next((own[k] for k in ("source", "url") if own.get(k, "").lower().startswith(("http://", "https://"))), None)
    if not address:
        raise Refused("failed", NO_ADDRESS)
    try:
        post = canonical_url(address).startswith("https://x.com/i/status/")
    except BrainError as e:
        raise Refused("failed", "the address has a user name or password" if e.code.endswith("CREDENTIALS") else "the address is not a web address")
    if not body.strip():
        raise Refused("failed", "no text below the properties")
    date = lambda name: m[0] if (m := DATE.match(own.get(name, ""))) else None
    return {"contract": "SourceItem/1", "origin": "clipper", "kind": "post" if post else "web", "url": address, "title": own.get("title") or path.stem, "author": own.get("author", "")[:200] or None,
            "published_at": date("published"), "captured_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "created": date("created") or "", "text": body, "extractor": TEXT}
