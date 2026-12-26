"""Read package names and versions from lock files.

Only the files in LOCKS are opened, and only at the top of the folder that the user registered. A link is not followed. Nothing is run or written.
A file that is not completely understood gives no versions: a part of a list cannot prove that a package is absent."""
import json
import os
import re
import stat
import tomllib
from contextlib import suppress
from urllib.parse import unquote

from .versions import key

MAX_BYTES = 20_000_000
UNCLEAR = "?"  # the package is there, but its version says nothing about a release, for example from a Git address
NAMES = {"pypi": r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?", "npm": r"(?:@[A-Za-z0-9._~-]+/)?[A-Za-z0-9._~!'()*-]+"}


class Refused(Exception):
    """The reason is one of the values of `status` in ProjectList/1."""


def package(ecosystem: str, name) -> str:
    """The package address of a name. Python treats A_b, a-b and a.b as one name; npm does not."""
    if not isinstance(name, str) or len(name) > 214 or not re.fullmatch(NAMES[ecosystem], name):
        raise Refused("unknown_format")
    return f"pkg:{ecosystem}/{re.sub(r'[-_.]+', '-', name).lower() if ecosystem == 'pypi' else name}"


def address(text: str | None) -> str | None:
    """The package that a text names exactly, for example pkg:npm/%40scope/name. None: it is another kind of text, or an ecosystem without a reader here."""
    found = re.fullmatch(r"pkg:(pypi|npm)/(.+)", unquote(text or ""))
    try:
        return package(*found.groups()) if found else None
    except Refused:
        return None


def _uv(data: bytes) -> list[tuple]:
    x = tomllib.loads(data.decode())
    if x.get("version") != 1 or not x.get("package"):  # uv always writes at least the project itself
        raise Refused("unknown_format")
    return [(p["name"], p.get("version") if {"registry", "url"} & set(p["source"]) else None) for p in x["package"]]


def _npm(data: bytes) -> list[tuple]:
    x = json.loads(data)
    if x.get("lockfileVersion") not in (1, 2, 3):
        raise Refused("unknown_format")
    out = []
    if x["lockfileVersion"] == 1:
        todo = [x.get("dependencies", {})]
        while todo:
            for name, p in todo.pop().items():
                version = p.get("version")
                if alias := re.fullmatch(r"npm:(.+)@([^@]+)", version or ""):
                    name, version = alias.groups()
                out.append((name, version))
                todo.append(p.get("dependencies", {}))
        return out
    for path, p in x["packages"].items():
        _, found, name = path.rpartition("node_modules/")
        if found:  # else it is the project itself, or the folder of a link
            released = not p.get("link") and re.match(r"https?://|$", p.get("resolved") or "")
            out.append((p.get("name") or name, p.get("version") if released else None))
    return out


def _uv_direct(data: bytes) -> tuple[set[str], set[str]] | None:
    """(the packages that the project names itself, the project itself). The others are there because one of these needs them. None: the file does not say it."""
    own = [p for p in tomllib.loads(data.decode())["package"] if {"editable", "virtual"} & set(p["source"])]
    parts = [d for p in own for d in [p.get("dependencies", []), *p.get("optional-dependencies", {}).values(), *p.get("dev-dependencies", {}).values()]]
    me = {package("pypi", p["name"]) for p in own}
    return ({package("pypi", d["name"]) for part in parts for d in part} - me, me) if own else None


def _npm_direct(data: bytes) -> tuple[set[str], set[str]] | None:
    x = json.loads(data).get("packages", {})
    if "" not in x:
        return None
    names = {n for part in ("dependencies", "devDependencies", "optionalDependencies") for n in x[""].get(part, {})}
    return {package("npm", x.get(f"node_modules/{n}", {}).get("name") or n) for n in names}, set()  # `name` is there if the project uses another name for it


DIRECT = {"uv.lock": _uv_direct, "package-lock.json": _npm_direct}
LOCKS = {"uv.lock": ("pypi", _uv), "package-lock.json": ("npm", _npm)}


def scan(root: str) -> tuple[str, dict[str, str], list[tuple[str, str, str]], dict[str, dict | None]]:
    """(status of the folder, status of each lock file, rows of package, versions and file, the packages that the project names itself in each file)"""
    absent = dict.fromkeys(LOCKS, "missing")
    if os.path.realpath(root) != root:
        return "link", absent, [], {}
    try:
        folder = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return "missing", absent, [], {}
    except OSError:
        return "unreadable", absent, [], {}
    files, rows, direct = {}, [], {}
    try:
        for name, (ecosystem, parse) in LOCKS.items():
            try:
                found = {}
                for package_name, version in parse(data := _read(folder, name)):
                    clear = isinstance(version, str) and key(ecosystem, version)
                    found.setdefault(package(ecosystem, package_name), set()).add(version if clear else UNCLEAR)
                named = DIRECT[name](data)
                direct[name] = named and {"named": sorted(named[0]), "own": sorted(named[1])}
                rows += [(subject, " ".join(sorted(versions)), name) for subject, versions in found.items()]
                files[name] = "read"
            except Refused as e:
                files[name] = str(e)
            except (ValueError, RecursionError):
                files[name] = "damaged"
            except (KeyError, TypeError, AttributeError):
                files[name] = "unknown_format"
    finally:
        os.close(folder)
    return "found", files, rows, direct


def _read(folder: int, name: str) -> bytes:
    try:
        # O_NONBLOCK: a named pipe with this name must not stop the program
        f = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    except FileNotFoundError:
        raise Refused("missing")
    except OSError:
        with suppress(OSError):
            if stat.S_ISLNK(os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode):
                raise Refused("link")
        raise Refused("unreadable")
    with open(f, "rb") as file:
        info = os.fstat(f)
        if not stat.S_ISREG(info.st_mode):
            raise Refused("unreadable")
        data = file.read(MAX_BYTES + 1) if info.st_size <= MAX_BYTES else None
    if data is None or len(data) > MAX_BYTES:
        raise Refused("too_large")
    return data
