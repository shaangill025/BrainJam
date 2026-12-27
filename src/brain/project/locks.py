"""Read package names and versions from lock files.

Only the files in LOCKS are opened, and only at the top of the folder that the user registered. A link is not followed. Nothing is run or written.
A file that is not completely understood gives no versions: a part of a list cannot prove that a package is absent. `requirements.txt` is the
exception, because it is not a lock file: its exact versions count, each other line is reported, and it proves an absence only if each entry has a hash."""
import json
import os
import re
import stat
import tomllib
from contextlib import suppress
from urllib.parse import unquote

from packaging.requirements import InvalidRequirement, Requirement

from .versions import key

MAX_BYTES = 20_000_000
MAX_PACKAGES = 100_000  # entries of one file
DEPTH = 12  # levels of a file with the form of YAML; the known ones need 5
SHOWN = 20  # lines of requirements.txt that are reported one by one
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


KEY_PARTS = re.compile(r"""(?<![\w\-"'.\\])(?:(?:[\w-]++|"(?:[^"\\\n]|\\.)*+"|'[^'\n]*+')[ \t]*+\.[ \t]*+){50}""", re.A)


def _toml(data: bytes) -> dict:
    """A key with very many parts keeps tomllib busy for hours. A lock file has no such key."""
    if KEY_PARTS.search(text := data.decode()):
        raise Refused("unknown_format")
    return tomllib.loads(text)


def _uv(data: bytes) -> tuple:
    x = _toml(data)
    if x.get("version") != 1 or not x.get("package"):  # uv always writes at least the project itself
        raise Refused("unknown_format")
    own = [p for p in x["package"] if {"editable", "virtual"} & set(p["source"])]
    parts = [d for p in own for d in [p.get("dependencies", []), *p.get("optional-dependencies", {}).values(), *p.get("dev-dependencies", {}).values()]]
    named = {package("pypi", d["name"]) for part in parts for d in part}
    return [(p["name"], p.get("version") if {"registry", "url"} & set(p["source"]) else None) for p in x["package"]], _direct(named, {package("pypi", p["name"]) for p in own}) if own else None


def _direct(named: set[str], own: set[str]) -> dict:
    """The packages that the project names itself, and the project itself. The others are there because one of these needs them."""
    return {"named": sorted(named - own), "own": sorted(own)}


def _poetry(data: bytes) -> tuple:
    x = _toml(data)
    if x["metadata"]["lock-version"] not in ("1.1", "2.0", "2.1"):  # `metadata` is at the end, so a file that was cut has none
        raise Refused("unknown_format")
    return [(p["name"], p.get("version") if p.get("source", {}).get("type", "legacy") in ("legacy", "url") else None) for p in x.get("package", [])], None


def _pdm(data: bytes) -> tuple:
    x = _toml(data)
    if not re.fullmatch(r"4\.[345](\.\d+)?", x["metadata"]["lock_version"], re.A):
        raise Refused("unknown_format")
    return [(p["name"], None if {"git", "hg", "svn", "bzr", "path"} & p.keys() else p.get("version")) for p in x.get("package", [])], None


def _pylock(data: bytes) -> tuple:
    x = _toml(data)
    if x.get("lock-version") != "1.0":
        raise Refused("unknown_format")
    return [(p["name"], p.get("version") if {"sdist", "wheels"} & p.keys() or "url" in p.get("archive", {}) else None) for p in x["packages"]], None


OPTION = re.compile(r"(?:-i|-f|--(?:index-url|extra-index-url|no-index|find-links|no-binary|only-binary|prefer-binary|require-hashes|pre|trusted-host|use-feature))(?=[\s=]|$)")  # they do not add a package
HASH = re.compile(r"\s--hash[= ][a-z0-9]+:[0-9a-f]+(?=\s|$)")


def _requirements(data: bytes) -> tuple:
    """Exact versions only. The third value has the lines that say something else, and why. Their text is not kept: an address can have a password."""
    out, unread, proved, start, text = [], [], True, None, ""
    for n, line in enumerate(data.decode("utf-8-sig").split("\n"), 1):
        start, line = start or n, line.rstrip("\r")
        note = re.match(r"\s*#", line)
        if line.endswith("\\") and not note:
            text += line[:-1]
            continue
        text += "" if note else line
        at, bare, text, start = start, re.split(r"(?:^|\s)#", text, maxsplit=1)[0].strip(), "", None
        entry, hashes = HASH.subn("", bare)
        entry = entry.strip()
        if not entry or OPTION.match(entry) or re.fullmatch(r"(?:(?:-e|--editable)[\s=]+)?\.", entry):  # the last one is the project itself
            continue
        found, why = _requirement(entry)
        out += [found] if found else []
        unread += [{"line": at, "why": why}] if why else []
        proved = proved and bool(hashes)
        if len(out) + len(unread) > MAX_PACKAGES:
            raise Refused("too_large")
    if text:
        raise Refused("damaged")  # the last line says that one more comes
    return out, None, {"complete": bool(out) and proved and not unread, "count": len(unread), "first": unread[:SHOWN]}


def _requirement(entry: str) -> tuple[tuple | None, str | None]:
    if re.match(r"(?:-r|-c|--requirement|--constraint)", entry):
        return None, "other_file"
    if entry.startswith("-"):
        return None, "address" if re.match(r"(?:-e|--editable)", entry) else "not_understood"
    try:
        x = Requirement(entry) if len(entry) <= 1000 else None
    except (InvalidRequirement, RecursionError):
        x = None
    if not x:
        return None, "address" if re.match(r"[^\s;\[=<>~!]*[/\\]", entry) else "not_understood"
    limits = list(x.specifier)
    if x.url:
        return (x.name, None), "address"
    if len(limits) == 1 and limits[0].operator in ("==", "===") and key("pypi", limits[0].version):
        return (x.name, limits[0].version), None
    return (x.name, None), "no_exact_version"


def _npm(data: bytes) -> tuple:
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
    else:
        for path, p in x["packages"].items():
            _, found, name = path.rpartition("node_modules/")
            if found:  # else it is the project itself, or the folder of a link
                released = not p.get("link") and re.match(r"https?://|$", p.get("resolved") or "")
                out.append((p.get("name") or name, p.get("version") if released else None))
    rows = x.get("packages", {})
    if "" not in rows:
        return out, None
    names = {n for part in NEEDS for n in rows[""].get(part, {})}
    return out, _direct({package("npm", rows.get(f"node_modules/{n}", {}).get("name") or n) for n in names}, set())  # `name` is there if the project uses another name for it


NEEDS = ("dependencies", "devDependencies", "optionalDependencies")
YARN_KEYS = re.compile(r'(?:"[^"]+"|[^\s",]+)(?:, (?:"[^"]+"|[^\s",]+))*:')


def _parts(text: str) -> tuple[str, str]:
    """`@scope/name@rest` as (name, rest)."""
    name, _, rest = text[1:].partition("@")
    return text[:1] + name, rest


def _yarn(data: bytes) -> tuple:
    text = data.decode()
    if re.search(r"(?m)^__metadata:\r?$", text):
        return _berry(_tree(text))
    if not re.search(r"(?m)^# yarn lockfile v1\r?$", text[:1000]):
        raise Refused("unknown_format")
    out, names = [], []
    for line in text.split("\n"):
        line = line.rstrip("\r")
        if not line or line[0] == "#":
            continue
        if line[0] != " ":
            if names or not YARN_KEYS.fullmatch(line):  # the entry before has no version
                raise Refused("unknown_format")
            names = [_parts(a or b) for a, b in re.findall(r'"([^"]+)"|([^\s",]+)', line[:-1])]
        elif found := re.fullmatch(r'  version ("?)([^"\s]+)\1', line):
            for name, wanted in names:
                if wanted.startswith("npm:"):  # another name for a package
                    name, wanted = _parts(wanted[4:]) if "@" in wanted[5:] else (name, wanted[4:])
                out.append((name, None if re.search(r"[:/]", wanted) else found[2]))
            names = []
        elif not re.fullmatch(r"  (?:  )?\S+ \S.*|  [A-Za-z]+:", line):
            raise Refused("unknown_format")
    if names:
        raise Refused("unknown_format")
    return out, None


def _berry(x: dict) -> tuple:
    """yarn.lock of Yarn 2 and later."""
    if x.pop("__metadata")["version"] not in ("4", "5", "6", "7", "8"):
        raise Refused("unknown_format")
    out, named, own = [], set(), set()
    for p in x.values():
        name, place = _parts(p["resolution"])
        out.append((name, p["version"] if place.partition("::")[0] == f"npm:{p['version']}" else None))  # else a patch, an address or a folder
        if place.startswith("workspace:"):
            own.add(package("npm", name))
            for n, wanted in p.get("dependencies", {}).items():
                named.add(package("npm", _parts(wanted[4:])[0] if wanted.startswith("npm:") and "@" in wanted[5:] else n))
    return out, _direct(named, own) if own else None


def _pnpm(data: bytes) -> tuple:
    x = _tree(data.decode())
    form = x.get("lockfileVersion")
    if form not in ("6.0", "9.0"):
        raise Refused("unknown_format")
    out, named, linked = [], set(), True
    for project in (x["importers"].values() if "importers" in x or form == "9.0" else [x]):
        for part in NEEDS:
            if project.get(part) == {}:  # cut after this word
                raise Refused("unknown_format")
            for name, p in project.get(part, {}).items():
                version = p["version"].removeprefix("/")
                linked = linked and version.startswith("link:")
                named.add(package("npm", found[1] if (found := re.match(r"(@?[^@:(]+)@", version)) else name))
    packages = x.get("packages", {})
    if not packages and not linked or form == "9.0" and packages and not x.get("snapshots"):  # the file was cut
        raise Refused("unknown_format")
    for path, p in packages.items():
        if form == "6.0" and path[0] != "/":  # from Git or an address
            out.append((p["name"], None))
        else:
            name, version = _parts(path.removeprefix("/") if form == "6.0" else path)
            out.append((name, version.partition("(")[0]))
    return out, _direct(named, set())


def _tree(text: str) -> dict:
    """The small part of YAML that pnpm and Yarn write: mappings with two spaces for each level, texts and simple lists. Everything else is refused."""
    root = {}
    levels, empty, items, block, asked = [root], None, None, None, None
    for line in text.split("\n"):
        line = line.rstrip("\r")
        body = line.lstrip(" ")
        indent = len(line) - len(body)
        if block is not None and (not body or indent > block):
            continue  # a line of a longer text
        block = None
        if not body or body[0] == "#":
            continue
        depth = indent // 2
        if indent % 2 or depth > DEPTH or depth > len(levels) - (not empty):
            raise Refused("unknown_format")
        if asked and (body != ":" or depth != asked[0]):
            raise Refused("unknown_format")
        if body.startswith("- "):
            if empty and depth >= len(levels) - 1:
                empty[0][empty[1]], items, empty = [], depth, None
            if items != depth:
                raise Refused("unknown_format")
            continue
        items = None
        if depth == len(levels):
            levels.append({})
            empty[0][empty[1]] = levels[-1]
        del levels[depth + 1:]
        here, empty = levels[-1], None
        if body.startswith("? "):  # the form for a very long key
            asked = depth, _scalar(body[2:])
            continue
        name, value = (asked[1], "") if asked else _entry(body)
        asked = None
        if name in here:
            raise Refused("unknown_format")
        if re.fullmatch(r"[|>][-+]?", value):
            block, value = indent, " "
        here[name] = {} if value in ("", "{}") else [] if value == "[]" else _scalar(value)
        empty = None if value else (here, name)
    if asked:
        raise Refused("unknown_format")
    return root


QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"|\'(?:[^\']|\'\')*\'')


def _entry(body: str) -> tuple[str, str]:
    """`key: value` or `key:`"""
    end = found.end() if (found := QUOTED.match(body)) else (body + " ").find(": ")
    if end < 1 or not (body + " ").startswith(": ", end):
        raise Refused("unknown_format")
    return _scalar(body[:end]), body[end + 2:].strip()


def _scalar(text: str) -> str:
    if text[:1] in ("\"", "'"):
        if not QUOTED.fullmatch(text):
            raise Refused("unknown_format")
        return json.loads(text) if text[0] == '"' else text[1:-1].replace("''", "'")
    if text[:1] in tuple("&*!|>%@`#") or text[:1] in ("{", "[") and text[-1] != {"{": "}", "[": "]"}[text[0]]:
        raise Refused("unknown_format")
    return text


LOCKS = {"uv.lock": ("pypi", _uv), "poetry.lock": ("pypi", _poetry), "pdm.lock": ("pypi", _pdm), "pylock.toml": ("pypi", _pylock), "requirements.txt": ("pypi", _requirements),
         "package-lock.json": ("npm", _npm), "yarn.lock": ("npm", _yarn), "pnpm-lock.yaml": ("npm", _pnpm)}
WEAK = "requirements.txt"  # read only if the folder has no lock file of Python
LANGUAGES = {"pypi": "Python", "npm": "npm"}


def scan(root: str) -> tuple[str, dict[str, str], list[tuple[str, str, str]], dict[str, dict | None], dict | None]:
    """(status of the folder, status of each lock file, rows of package, versions and files, the packages that the project names itself in each file,
    the lines of requirements.txt that have no exact version). Several lock files of one ecosystem count together: brain does not know which one is in use."""
    absent = dict.fromkeys(LOCKS, "missing")
    if os.path.realpath(root) != root:
        return "link", absent, [], {}, None
    try:
        folder = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return "missing", absent, [], {}, None
    except OSError:
        return "unreadable", absent, [], {}, None
    files, rows, direct, unread = dict(absent), {}, {}, None
    try:
        for name in sorted(LOCKS, key=lambda x: x == WEAK):
            ecosystem, parse = LOCKS[name]
            try:
                data = _read(folder, name)
                if name == WEAK and any(s != "missing" for f, s in files.items() if LOCKS[f][0] == ecosystem):
                    raise Refused("not_used")
                found, (entries, direct_here, *more) = {}, parse(data)
                if len(entries) > MAX_PACKAGES:
                    raise Refused("too_large")
                for package_name, version in entries:
                    clear = isinstance(version, str) and key(ecosystem, version)
                    found.setdefault(package(ecosystem, package_name), set()).add(version if clear else UNCLEAR)
                files[name], direct[name] = "read", direct_here
                if more:
                    files[name], unread = "read" if more[0]["complete"] else "partial", more[0]
                for subject, versions in found.items():
                    row = rows.setdefault(subject, (set(), []))
                    row[0].update(versions)
                    row[1].append(name)
            except Refused as e:
                files[name] = str(e)
            except (ValueError, RecursionError):
                files[name] = "damaged"
            except (KeyError, TypeError, AttributeError, IndexError):
                files[name] = "unknown_format"
    finally:
        os.close(folder)
    return "found", files, [(subject, " ".join(sorted(versions)), " ".join(names)) for subject, (versions, names) in rows.items()], direct, unread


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
    info = os.fstat(f)
    if not stat.S_ISREG(info.st_mode):  # a folder or a pipe
        os.close(f)
        raise Refused("unreadable")
    with open(f, "rb") as file:
        data = file.read(MAX_BYTES + 1) if info.st_size <= MAX_BYTES else None
    if data is None or len(data) > MAX_BYTES:
        raise Refused("too_large")
    return data
