"""Compare two revisions by section. Rules decide the tier; no model is used. A rule that cannot be sure chooses the stronger tier:
an alert that was not necessary costs a minute, and a change that was called cosmetic is lost."""
import difflib
import re
from collections import Counter, defaultdict, deque
from typing import NamedTuple

from ..core.markdown import CODE_SPAN, fences
from ..core.quotes import LINK
from ..retrieve.chunks import sections

NUMBER = r"[<>=~!≤≥≠^±$€£]{0,3}(?<![\w-])-?\d(?:[\w.,:/+-]*\w)?[%°+]?"
TOKEN = re.compile(rf"[<>=~!≤≥≠^±$€£]{{0,3}}\s?{NUMBER}|[<>=!≤≥≠]+|\w+(?:'\w+)*")
STRONG = re.compile(r"not|never|no|none|nor|without|longer|deprecated|removed|obsolete|must|shall|should|may|required|requires|default|defaults|only|always|unless|except|optional|cannot|breaking|unsupported|\w+n't")
SIMILAR, PAIRS = 0.6, 200


class Change(NamedTuple):
    section: str | None  # None: the page as a whole
    tier: str
    old: str
    new: str
    path: str = ""  # the section with the headings above it: "Changelog > 9.2.0 > Bug fixes"


def compare(old: str, new: str) -> list[Change]:
    """One entry for each section that differs, in the order of the new text; removed sections are last."""
    a, b = _split(old), _split(new)
    pairs, left, right = {}, dict(enumerate(a)), dict(enumerate(b))

    def match(key):
        waiting = defaultdict(deque)
        for i, s in left.items():
            waiting[key(s)].append(i)
        for j, s in list(right.items()):
            if (k := key(s)) and waiting.get(k):
                i = waiting[k].popleft()
                pairs[j] = i
                del left[i], right[j]
    match(lambda s: s)  # the same text at the same place; a changelog has "Bug fixes" in each release
    match(lambda s: s[1].strip() and s[2].lower())  # the same place
    match(lambda s: s[:2])  # the same text under the same heading
    match(lambda s: (s[0].lower(), bool(s[1].strip())))  # the same heading; a text that moved below a new heading is not an empty text
    match(lambda s: s[1].strip() and (s[1],))  # the same text under another heading
    if len(left) <= PAIRS and len(right) <= PAIRS:
        words = lambda s: Counter(t.lower() for t in re.findall(r"\w+", s[1]))
        x, y = {i: words(s) for i, s in left.items()}, {j: words(s) for j, s in right.items()}
        for score, i, j in sorted(((_overlap(x[i], y[j]), i, j) for i in x for j in y), key=lambda t: (-t[0], t[1], t[2])):
            if score >= SIMILAR and i in left and j in right:
                pairs[j] = i
                del left[i], right[j]
    out = []
    for j, (name, text, path) in enumerate(b):
        if j not in pairs:
            out.append(Change(name, "added", "", text, path))
            continue
        before, was, _ = a[pairs[j]]
        kind = tier(was, text)
        if before.lower() != name.lower():  # a changed value stays visible under a new heading
            out.append(Change(f"{before} → {name}", "moved" if kind in (None, "cosmetic") else kind, was, text, path))
        elif kind:
            out.append(Change(name, kind, was, text, path))
    out += [Change(a[i][0], "removed", a[i][1], "", a[i][2]) for i in sorted(left)]
    size = lambda parts: sum(len(re.findall(r"\w+", t)) for _, t, _ in parts)
    if a and size([a[i] for i in left]) > size(a) / 2:
        out.insert(0, Change(None, "removed", "", ""))  # another page, an error page, or a complete rewrite
    order = [pairs[j] for j in sorted(pairs)]
    return out or [Change(None, "cosmetic" if order == sorted(order) else "moved", "", "")]


def tier(old: str, new: str) -> str | None:
    if old == new:
        return None
    (flat, strong), (flat_new, strong_new) = _marks(old), _marks(new)
    if flat == flat_new:
        return "cosmetic"
    return "prose" if strong == strong_new else "signal"


def differences(change: Change) -> tuple[str, str]:
    """The lines that are only in the old text, and only in the new text."""
    a, b = change.old.strip("\n").split("\n"), change.new.strip("\n").split("\n")
    if len(a) > 5000 or len(b) > 5000:
        return change.old, change.new
    gone, come = [], []
    for how, i, k, j, m in difflib.SequenceMatcher(None, a, b).get_opcodes():
        if how != "equal":
            gone += a[i:k]
            come += b[j:m]
    return "\n".join(gone).strip(), "\n".join(come).strip()


def _split(text: str) -> list[tuple[str, str, str]]:
    out = []
    for s in sections(text):
        body = text[s.start:s.end]
        out.append((s.locator, (body if s.locator == "start" and not re.match(r"#{1,6} ", body) else body.partition("\n")[2]).strip("\n"), s.path))
    return out


def _overlap(a: Counter, b: Counter) -> float:
    total = sum(a.values()) + sum(b.values())
    return 2 * sum((a & b).values()) / total if total else 0


def _marks(text: str) -> tuple[list, list]:
    """All words without case, punctuation and marks; and the parts that can change a rule: code, numbers with their unit, strong words."""
    flat, strong, prose = [], [], []

    def flush():
        text = LINK.sub(r"\1", "\n".join(prose)).replace("’", "'")
        prose.clear()
        at = 0
        for m in CODE_SPAN.finditer(text):
            words(text[at:m.start()])
            code = m.group(1).strip("`").strip()
            flat.extend(code.split())
            strong.append(code)
            at = m.end()
        words(text[at:])

    def words(text):
        unit = False
        for m in TOKEN.finditer(re.sub(r"(?m)^[ \t]*(?:>[ \t]?)+", "", text)):
            word = "".join(m.group().split())
            number = any(ch.isdigit() for ch in word) or not word[0].isalnum() and word[0] != "_"
            word = word if number else word.lower().strip("_")
            if not word:
                continue
            flat.append(word)
            if number or unit or STRONG.fullmatch(word):
                strong.append(word)
            unit = number
    for line, code in fences(text):
        if code:
            flush()
            line = re.sub(r"^(\s*)\$ ", r"\1", line.rstrip())  # a shell prompt is not a part of the command
            flat.append(line)
            strong.append(line)
        else:
            prose.append(line)
    flush()
    return flat, strong
