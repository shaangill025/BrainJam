"""The order of versions, and what a change means for a project (docs/15 section 4). If the order is not clear, the answer is `unknown`."""
import re
from dataclasses import dataclass

from packaging.version import Version

SEMVER = re.compile(r"v?(\d{1,18})\.(\d{1,18})\.(\d{1,18})(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?(?:\+[0-9A-Za-z.-]+)?", re.A)


@dataclass(frozen=True)
class Change:
    """What the source says about a change. `package` or `since` is None if the source does not say it; `problem` says why."""
    package: str | None
    since: str | None = None  # the first version with the change
    before: str | None = None  # only for two snapshots of a source: the change came after this version, and at the latest in `since`
    snapshots: bool = False
    problem: str = ""


def key(ecosystem: str, text: str):
    """(sort key, key of the final release if this is a pre-release), or None if this is not a version."""
    if len(text) > 100 or re.search(r"\s", text):
        return None
    if ecosystem == "pypi":
        try:
            v = Version(text)
            return v, Version(v.base_version) if v.is_prerelease else None
        except ValueError:
            return None
    m = SEMVER.fullmatch(text + ".0" * (2 - text.count(".")) if re.fullmatch(r"v?\d+(\.\d+)?", text, re.A) else text)
    if not m:
        return None
    numbers = tuple(int(x) for x in m.groups()[:3])
    if not m[4]:
        return (numbers, (1,)), None
    return (numbers, (0, *((0, int(x), "") if re.fullmatch(r"\d{1,18}", x, re.A) else (1, 0, x) for x in m[4].split(".")))), (numbers, (1,))


PROBLEMS = {"too_large": "is too large", "link": "is a link, and brain does not follow links", "unreadable": "cannot be read", "damaged": "is damaged"}


def classify(change: Change, language: str, files: dict[str, str], locked: list[str]) -> tuple[str, str]:
    """(result, reason) for one project. `files` has the status of each lock file for this kind of package that the last scan looked for, `locked` the versions of the package."""
    if not change.package:
        return "unknown", change.problem
    here = {f: s for f, s in files.items() if s not in ("missing", "not_used")}
    if not here:
        return "unknown", f"no {' or '.join(files) if len(files) == 1 else f'lock file for {language}'} at the top of the folder"
    doubt = [f"{f} {PROBLEMS[s]}" if s in PROBLEMS else f"the format of {f} is not known" for f, s in here.items() if s not in ("read", "partial")]
    if not locked:
        if doubt:
            return "unknown", "; ".join(doubt)
        if partial := [f for f, s in here.items() if s == "partial"]:
            return "unknown", f"{change.package} is not in {partial[0]}, but this list can be incomplete"
        return "not_relevant", f"{change.package} is not in {' or '.join(here)}"
    if not change.since:
        return "unknown", f"uses {' and '.join(v for v in locked if v != '?') or 'a version that is not clear'}; {change.problem}"
    found = [_one(change, v) for v in locked]
    result = next(r for r in ("affects_now", "unknown", "affects_upgrade") if r in [x[0] for x in found])  # one copy with the change is sufficient
    if doubt and result == "affects_upgrade":  # the other file can name a newer version
        result, found = "unknown", [*found, *(("unknown", x) for x in doubt)]
    return result, "; ".join(why for _, why in found)


def _one(change: Change, locked: str) -> tuple[str, str]:
    ecosystem = change.package[4:].partition("/")[0]
    since, mine = key(ecosystem, change.since), key(ecosystem, locked)
    if not mine:
        return "unknown", "the lock file does not name a released version"
    if not since:
        return "unknown", f"uses {locked}; {change.since[:100]} is not a clear version"
    before = key(ecosystem, change.before) if change.before else None
    if before and before[0] >= since[0]:
        return "unknown", f"uses {locked}; the source went from {change.before} to {change.since}, so the order is not clear"
    if mine[0] >= since[0]:
        return "affects_now", f"uses {locked}, and the change is in {change.since}"
    if not since[1] and mine[1] == since[0]:
        return "unknown", f"uses {locked}, a pre-release of {change.since}, which can have the change already"
    if change.snapshots and not (before and mine[0] <= before[0]):
        return "unknown", f"uses {locked}; the change came {f'after {change.before} and ' if before else ''}at the latest in {change.since}"
    return "affects_upgrade", f"uses {locked}, and the change comes with {change.since}"


def within(package: str, applies: str, version: str) -> bool | None:
    """Is this version in the range, for example `>=0.18,<0.28`? None if a part of the range or the version is not clear."""
    ecosystem = package[4:].partition("/")[0]
    mine, out = key(ecosystem, version), True
    for part in applies.split(","):
        m = re.fullmatch(r"\s*(<=|>=|==|<|>)\s*(\S+)\s*", part)
        limit = key(ecosystem, m[2]) if m else None
        if not mine or not limit or mine[1] == limit[0]:  # a pre-release of the limit can have either rule
            return None
        a, b = mine[0], limit[0]
        out = out and {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "==": a == b}[m[1]]
    return out
