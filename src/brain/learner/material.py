"""Study files in learning/, and sets of questions to work alone (docs/13 section 13).

A curriculum names skills, pages, claims and gaps. It never holds a level: `check` reads levels from the recorded answers. Both functions only read the
database, so neither a file nor a set can be an answer, move a schedule or change a level."""
import json
import re
import unicodedata
from collections import Counter
from datetime import date
from pathlib import Path

from ..core import dashboards, db, quotes
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import precise
from ..core.markdown import fences
from ..core.paths import safe_path
from ..core.revisions import read_revision
from . import records
from .dashboard import PRIVATE

TYPES = ("curriculum", "guide")
FIELDS = ("objective", "after", "hours", "skill", "page", "claim", "source", "no source", "note")
BASIS = ("page", "claim", "source", "no source")  # what a topic rests on, or that it has nothing
LEVELS = re.compile(r"level|mastery|score|percent|progress|grade|rating|passed|done|due|next_review|stability|difficulty|retention", re.I)
SHOWN_LEVEL = re.compile(r"\blevel\s*:?\s*[0-5]\b|\d\s?%|\b[0-5]\s?/\s?5\b|[█▓░]|\[[xX]\]")
FIELD = re.compile(r"[-*] ([A-Za-z][A-Za-z _]{0,30}):(?:\s+(.*))?$")
LINK = re.compile(r"\[\[([^\]|#]+)(?:#([^\]|]+))?(?:\|[^\]]*)?\]\]")
CITED = re.compile(r"\[\[([^\]|#]+)(?:\|[^\]]*)?\]\]\s*[—–-]+\s*[\"“](.+)[\"”]\.?")
POINT = re.compile(r"\s*(?:[-*+]|\d{1,9}[.)])\s+(\S.*)")
MAX_BYTES, MAX_LINE, MAX_LINKS, MAX_TOPICS, NAMED = 1_000_000, 10_000, 200, 100, 20  # many `[[` in one line make the pattern for links slow
MOST, LONGEST = 50, 5000  # questions in one set, characters of one question
HELD = {"private": "about a private source or the code of a project", "open_recheck": "the skill has an open check: use the skill `relearn` or `tutor`", "tests_wrong_idea": "kept to test a wrong idea",
        "not_usable": "not usable any more", "old_rule": "about an old rule or an old version", "seen": "already asked", "not_due": "a recall question that is not due", "too_long": "too long for a page"}


# ---- the files

def find(cfg: Config, given: list[str]) -> list[str]:
    """The study files, as names in the vault. Without names: each file in learning/ that says it is one."""
    root = cfg.vault.resolve()
    if not given:
        files = [p for p in sorted((root / "learning").rglob("*.md")) if p.is_file() and p.resolve() == p]
        return [p.relative_to(root).as_posix() for p in files if _head(p.read_bytes()[:20_000].decode(errors="replace"))[0].get("type") in TYPES]
    out = []
    for name in given:
        path = next((p for base in (Path.cwd().resolve(), root) if (p := base / name).is_file()), root / name)
        rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else name
        if not rel.startswith("learning/") or not rel.endswith(".md") or ".." in Path(rel).parts or safe_path(root, rel) != root / rel:
            raise BrainError("MATERIAL_PATH", f"{name[:200]} is not a Markdown file in learning/ of the vault", "A symbolic link is not permitted")
        if not (root / rel).is_file():
            raise BrainError("MATERIAL_UNKNOWN", f"No file {rel[:200]}", "List them with: brain learner material check")
        out.append(rel)
    return list(dict.fromkeys(out))


def guides(cfg: Config, names: list[str]) -> set[str]:
    return {n for n in names if _read(cfg, n)[1].get("type") == "guide"}


def _head(text: str) -> tuple[dict, int]:
    """The properties, and the number of lines that they use."""
    m = re.match(r"---\n(.*?)\n---(?:\n|$)", text, re.S)
    return ({k: v.strip().strip("\"'") for k, v in re.findall(r"^([\w-]+):[ \t]*(.*)$", m[1], re.M)}, m[0].count("\n")) if m else ({}, 0)


def _read(cfg: Config, name: str) -> tuple[str, dict, list[dict], list[tuple[int, str]], list[tuple]]:
    """(text, properties, topics, other lines, problems of the form)"""
    data, bad = (cfg.vault / name).read_bytes(), []
    if len(data) > MAX_BYTES:
        raise BrainError("MATERIAL_TOO_LONG", f"{name} has more than {MAX_BYTES} bytes", "Divide it into several files")
    try:
        text = data.decode().replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise BrainError("MATERIAL_NOT_TEXT", f"{name} is not UTF-8 text")
    if n := next((n for n, line in enumerate(text.split("\n"), 1) if len(line) > MAX_LINE or line.count("[[") > MAX_LINKS), None):
        raise BrainError("MATERIAL_TOO_LONG", f"Line {n} of {name} has more than {MAX_LINE} characters or {MAX_LINKS} links", "Divide it into several lines")
    head, used = _head(text)
    topics, other = [], []
    for n, (line, code) in enumerate(fences("\n".join(text.split("\n")[used:])), used + 1):
        if not code and (m := re.match(r"## +(.+)", line)):
            topics.append({"title": m[1].strip(), "line": n, "fields": []})
        elif not line.strip():
            continue
        elif not topics:
            other.append((n, line))
        elif not code and (m := FIELD.match(line)) and m[1].lower() in FIELDS and (m[2] or "").strip():
            topics[-1]["fields"].append((n, m[1].lower(), m[2].strip()))
        else:
            level = m and LEVELS.search(m[1])
            bad.append((n, "LEVEL_IN_FILE" if level else "TOPIC_LINE", f"`{m[1]}` belongs to the learning records, not to this file" if level else f"Write one of these with a value: {', '.join(f'`- {f}:`' for f in FIELDS)}"))
    return text, head, topics, other, bad


def check(cfg: Config, names: list[str], linked: tuple[list[dict], dict[str, str]]) -> dict:
    """`linked`: what `wiki` found about the links and quotes of these files, and the file behind each link name."""
    found, files = linked
    c = db.open_state(cfg.state)
    try:
        c.execute("PRAGMA query_only=ON")
        private = {r[0] for r in c.execute(PRIVATE)}
        out = [_File(cfg, c, name, files, private).run() for name in names]
        findings = found + [f for x in out for f in x.pop("findings")]
    finally:
        c.close()
    findings.sort(key=lambda f: (("error", "warn", "info").index(f["severity"]), f["target"].rpartition(":")[0], int(f["target"].rpartition(":")[2]) if f["target"].rpartition(":")[2].isdigit() else 0))
    return {"contract": "MaterialCheck/1", "ok": not any(f["severity"] == "error" for f in findings), "files": out, "findings": findings,
            "note": "The levels come from the recorded answers. Do not write them into a file. A correct form does not mean that the plan is good."}


class _File:
    def __init__(self, cfg: Config, c, name: str, files: dict[str, str], private: set[str]):
        self.cfg, self.c, self.name, self.files, self.private, self.findings = cfg, c, name, files, private, []

    def add(self, severity: str, code: str, line: int, detail: str) -> None:
        self.findings.append({"severity": severity, "code": code, "target": f"{self.name}:{line}", "detail": detail})

    def run(self) -> dict:
        text, head, topics, other, bad = _read(self.cfg, self.name)
        kind = head.get("type")
        out = {"path": self.name, "type": kind if kind in TYPES else None, "goal": None, "date": None, "hours": None, "planned_hours": None, "objectives": None, "topics": [], "findings": self.findings}
        if kind not in TYPES:
            self.add("error", "TYPE_UNKNOWN", 1, f"The properties need `type:` with one of: {', '.join(TYPES)}")
            return out
        for key in head:
            if LEVELS.search(key):
                self.add("error", "LEVEL_IN_FILE", 1, f"`{key}` belongs to the learning records, not to this file")
        self._private(text)
        if kind == "guide":
            return out
        for line in bad:
            self.add("error", line[1], line[0], line[2])
        for n, line in [*other, *((t["line"], t["title"]) for t in topics), *((n, v) for t in topics for n, k, v in t["fields"] if k in ("note", "no source", "after"))]:
            if SHOWN_LEVEL.search(line):
                self.add("warn", "LEVEL_IN_TEXT", n, "This can be a level, a score or a mark for finished work. Only the recorded answers show these")
        self._top(out, head)
        if not topics:
            self.add("error", "TOPIC_MISSING", 1, "A curriculum needs at least one topic: a line that starts with `## `")
        if len(topics) > MAX_TOPICS:
            self.add("error", "TOPICS_MANY", topics[MAX_TOPICS]["line"], f"{len(topics)} topics; the limit is {MAX_TOPICS}. The rest was not checked")
            topics = topics[:MAX_TOPICS]
        place, where = {}, {}
        for i, t in enumerate(topics):
            if t["title"].casefold() in place:
                self.add("error", "TOPIC_TWICE", t["line"], "Two topics have this name")
            place.setdefault(t["title"].casefold(), i)
        wanted = []
        for i, t in enumerate(topics):
            out["topics"].append(self._topic(i, t, place, wanted, where))
        self._order(where, topics)
        self._hours(out, topics)
        out["objectives"] = self._objectives(head.get("objectives"), wanted)
        return out

    def _private(self, text: str) -> None:
        """learning/ is in Git. A name from a private source does not belong there; an ID does."""
        words = " ".join(text.split()).casefold()
        names = [r[0] for r in self.c.execute("SELECT title FROM document WHERE sensitivity='private' AND title IS NOT NULL")]
        names += [r["statement"] for r in self.c.execute("SELECT competency_id, statement FROM competency") if r["competency_id"] in self.private]
        for n in {x for x in (" ".join(n.split()).casefold() for n in names) if len(x) >= 8 and x in words}:
            line = next((i for i, x in enumerate(text.split("\n"), 1) if n in " ".join(x.split()).casefold()), 1)
            self.add("error", "PRIVATE_NAME", line, "This names a private source, or a skill about one. Use only its ID, because learning/ is in Git")

    def _top(self, out: dict, head: dict) -> None:
        out["goal"] = head.get("goal") or None
        if not out["goal"]:
            self.add("error", "GOAL_MISSING", 1, "The properties need `goal:`")
        if value := head.get("date"):
            try:
                if not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
                    raise ValueError
                out["date"] = date.fromisoformat(value).isoformat()
                if out["date"] < precise()[:10]:
                    self.add("warn", "DATE_PASSED", 1, f"{out['date']} is in the past")
            except ValueError:
                self.add("error", "DATE_INVALID", 1, "`date` must be a date such as 2027-03-01")
        if value := head.get("hours"):
            out["hours"] = self._number(1, value)

    def _number(self, line: int, value: str) -> float | None:
        if re.fullmatch(r"\d{1,4}(\.\d{1,2})?", value) and float(value) > 0:
            return float(value)
        self.add("error", "HOURS_INVALID", line, "`hours` must be a number such as 3 or 1.5")

    def _hours(self, out: dict, topics: list[dict]) -> None:
        given = [h for t in out["topics"] if (h := t["hours"])]
        out["planned_hours"] = round(sum(given), 2) if given else None
        if out["hours"] and given and sum(given) > out["hours"]:
            self.add("error", "HOURS_OVER", 1, f"The topics need {sum(given):g} hours, and there are {out['hours']:g}")
        if out["hours"] and (absent := [t["line"] for t, x in zip(topics, out["topics"]) if not x["hours"]]):
            self.add("warn", "HOURS_MISSING", absent[0], f"{len(absent)} topics have no `hours`, so nobody can say if the plan fits")

    def _topic(self, i: int, t: dict, place: dict, wanted: list, where: dict) -> dict:
        out = {"title": t["title"], "line": t["line"], "after": [], "hours": None, "skills": [], "pages": [], "claims": [], "sources": [], "no_source": []}
        for n, key, value in t["fields"]:
            if key == "after":
                at = place.get(value.casefold())
                if at is None or at >= i:
                    self.add("error", "ORDER_UNKNOWN" if at is None else "ORDER_WRONG", n, "No topic has this name" if at is None else "A topic can only come after one that is above it")
                else:
                    out["after"].append(value)
            elif key == "hours":
                if out["hours"]:
                    self.add("error", "HOURS_INVALID", n, "A topic has one line with `hours`")
                out["hours"] = self._number(n, value)
            elif key == "skill":
                if x := self._skill(n, value.strip("`")):
                    out["skills"].append(x)
                    where.setdefault(x["competency_id"], (i, n))
            elif key in ("page", "claim"):
                self._link(n, key, value, out)
            elif key == "source":
                self._source(n, value, out)
            elif key == "no source":
                out["no_source"].append(value)
            elif key == "objective":
                wanted.append((n, value.strip().strip("\"“”")))
        keys = {k for _, k, _ in t["fields"]}
        if not keys & {"skill", "no source"}:
            self.add("error", "TOPIC_EMPTY", t["line"], "A topic needs a `skill`, or `no source` with what is missing")
        elif not keys & set(BASIS):
            self.add("error", "BASIS_MISSING", t["line"], "Say what the topic rests on: `page`, `claim` or `source`. If there is nothing, write `no source`")
        return out

    def _skill(self, n: int, key: str) -> dict | None:
        row = self.c.execute("SELECT statement, active, target_level FROM competency WHERE competency_id=?", (key,)).fetchone()
        if not row or not row["active"]:
            return self.add("error", "SKILL_RETIRED" if row else "SKILL_UNKNOWN", n, "The user took this skill out of the lists" if row else "No skill has this ID. List them with: brain learner status")
        hidden = key in self.private
        usable = self.c.execute("SELECT count(*) FROM item WHERE competency_id=? AND validity='usable'", (key,)).fetchone()[0]
        if not usable:
            self.add("info", "NO_QUESTIONS", n, f"{key} has no question yet")
        return {"competency_id": key, "statement": None if hidden else row["statement"], "private": hidden, "level": records.measure(self.c, key).level, "goal": row["target_level"], "questions": usable}

    def _link(self, n: int, key: str, value: str, out: dict) -> None:
        m = LINK.fullmatch(value)
        path = m and self.files.get(m[1].strip().removesuffix(".md").lower())
        if not m or key == "claim" and not (m[2] or "").startswith("^clm-"):
            return self.add("error", "LINK_FORM", n, "Write: [[page]]" if key == "page" else "Write: [[page#^clm-xxxxxxxx]]")
        if not path:
            return None  # `wiki` reports the broken link
        if not re.fullmatch(r"wiki/(?!index/|log/)[^/]+/.+\.md", path):
            return self.add("error", "NOT_A_PAGE", n, "This is not a page in wiki/. For a stored source, use `source`")
        if key == "page":
            return out["pages"].append(path)
        claim = m[2][1:].strip()
        row = self.c.execute("SELECT state, successor_id FROM claim WHERE claim_id=?", (claim,)).fetchone()
        here = re.search(rf"\^{re.escape(claim)}[ \t]*$", (self.cfg.vault / path).read_bytes().decode(errors="replace"), re.M)
        if not row or not here:
            return self.add("error", "CLAIM_UNKNOWN", n, "The wiki has no such claim, or it is not committed" if not row else "The claim is not in this page")
        out["claims"].append(claim)
        if row["state"] in ("superseded", "retired"):
            self.add("error", "CLAIM_OLD", n, f"The claim is {row['state']}" + (f". {row['successor_id']} replaced it" if row["successor_id"] else ""))
        elif row["state"] == "under_review":
            self.add("warn", "CLAIM_UNDER_REVIEW", n, "A source changed this claim, and the wiki is not corrected yet")

    def _source(self, n: int, value: str, out: dict) -> None:
        m = CITED.fullmatch(value)
        if not m:
            return self.add("error", "CITATION_FORM", n, 'Write: [[<revision>|Title]] — "exact words"')
        try:
            x = quotes.verify(self.cfg, m[1].strip(), m[2].strip())
        except BrainError as e:
            return self.add("error", e.code.removeprefix("BRAIN_E_"), n, e.message)
        out["sources"].append(x["rev_id"])
        if not x["found"] or not x["long_enough"]:
            return self.add("error", "QUOTE_SHORT" if x["found"] else "QUOTE_NOT_FOUND", n, "Use at least 25 characters and 5 words, or a piece of code in `marks`" if x["found"] else f"These words are not in {x['rev_id']}. See: brain quote")
        if self._sensitivity(x["rev_id"]) != "public":
            self.add("warn", "QUOTE_PRIVATE", n, "This quote puts text of a private or licensed document into the vault")

    def _sensitivity(self, rev: str) -> str:
        row = self.c.execute("SELECT sensitivity FROM revision JOIN document USING(doc_id) WHERE rev_id=?", (rev,)).fetchone()
        return row[0] if row else "private"

    def _order(self, where: dict[str, tuple[int, int]], topics: list[dict]) -> None:
        """The records also say what a skill needs first. The file must not say something else."""
        for key, (i, n) in where.items():
            for before, in self.c.execute("SELECT prereq_id FROM competency_prereq WHERE competency_id=? ORDER BY 1", (key,)):
                if before not in where:
                    self.add("warn", "SKILL_BEFORE_MISSING", n, f"{key} needs {before} first, and no topic has it")
                elif where[before][0] > i:
                    self.add("error", "ORDER_WRONG", n, f"{key} needs {before} first, but it is in a later topic")

    def _objectives(self, link: str | None, wanted: list[tuple[int, str]]) -> dict | None:
        """Each point of the official list must be in a topic, word for word. A topic has a skill or a gap, so no point can get lost."""
        if not link:
            if wanted:
                self.add("error", "OBJECTIVES_MISSING", wanted[0][0], "`objective` needs the property `objectives:` with a link to the stored list: \"[[<revision>#Heading]]\"")
            return None
        m = LINK.fullmatch(link)
        try:
            if not m:
                raise BrainError("LINK_FORM", "Write: objectives: \"[[<revision>]]\" or \"[[<revision>#Heading]]\"")
            quotes.verify(self.cfg, m[1].strip(), "x")  # the form of the ID
            _, body = read_revision(self.cfg.vault, self.cfg.data, m[1].strip())
        except BrainError as e:
            return self.add("error", e.code.removeprefix("BRAIN_E_"), 1, e.message)
        rev, hidden = m[1].strip(), self._sensitivity(m[1].strip()) != "public"
        part = _section(body, m[2])
        if part is None:
            return self.add("error", "HEADING_UNKNOWN", 1, f"{rev} has no such heading")
        doc, _, seq = rev.rpartition(".r")
        newest = self.c.execute("SELECT max(seq) FROM revision WHERE doc_id=?", (doc,)).fetchone()[0] or 0
        if newest > int(seq):
            self.add("warn", "OBJECTIVES_OLD", 1, f"The list has a newer version, {doc}.r{newest}. Compare it: brain change show {doc}.r{newest}")
        same = lambda text: quotes.plain(text).strip(" .;:").casefold()
        points = {same(p[1]): p[1].strip() for line, code in fences(part) if not code and (p := POINT.match(line)) and same(p[1])}
        used = {same(text) for _, text in wanted}
        for n, text in wanted:
            if same(text) not in points:
                self.add("error", "OBJECTIVE_NOT_FOUND", n, f"This is not one complete point of the list in {rev}")
        absent = [text for key, text in points.items() if key not in used]
        for text in absent[:NAMED]:
            self.add("error", "OBJECTIVE_MISSING", 1, "No topic has this point: " + ("(not public)" if hidden else text[:300]))
        if len(absent) > NAMED:
            self.add("error", "OBJECTIVE_MISSING", 1, f"No topic has {len(absent) - NAMED} more points")
        if not points:
            self.add("warn", "OBJECTIVES_NO_LIST", 1, f"{rev} has no list here, so nobody can say if a point is missing")
        return {"rev_id": rev, "points": len(points), "in_topics": len(points) - len(absent)}


def _section(body: str, heading: str | None) -> str | None:
    if not heading:
        return body
    out, depth = [], 0
    for line, code in fences(body):
        m = None if code else re.match(r"(#{1,6}) (.+)", line)
        if depth and m and len(m[1]) <= depth:
            break
        if depth:
            out.append(line)
        elif m and quotes.plain(m[2]).casefold() == quotes.plain(heading).casefold():
            depth = len(m[1])
    return "\n".join(out) if depth else None


# ---- questions to work alone

def topic_skills(cfg: Config, name: str, topic: str | None) -> list[str]:
    _, head, topics, _, _ = _read(cfg, name)
    if head.get("type") != "curriculum":
        raise BrainError("MATERIAL_INVALID", f"{name} is not a curriculum", "Its properties need: type: curriculum")
    chosen = [t for t in topics if topic is None or t["title"].casefold() == topic.strip().casefold()]
    if not chosen:
        raise BrainError("TOPIC_UNKNOWN", f"No topic {(topic or '')[:80]!r} in {name}", "Use the words after `## `")
    skills = list(dict.fromkeys(v.strip("`") for t in chosen for _, k, v in t["fields"] if k == "skill"))
    if not skills:
        raise BrainError("TOPIC_NO_SKILL", "This topic has no skill, so it has no questions", "It is a gap: see `no source` in the file", 4)
    return skills


def exercises(cfg: Config, skills: list[str] | None, limit: int, name: str) -> dict:
    """Write a page with stored questions. `skills` None: what is due today. Nothing is recorded: the page is not an answer, and the questions are not given out."""
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > 40:
        raise BrainError("USAGE", "--name has only small letters, numbers and single hyphens, at most 40 characters")
    c = db.open_state(cfg.state)
    try:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")
        for key in skills or []:
            if not records.find(c, "competency", key)["active"]:
                raise BrainError("COMPETENCY_RETIRED", f"{key} is not in the lists any more", exit_code=4)
        chosen, held = _choose(c, skills, precise())
        c.execute("ROLLBACK")
    finally:
        c.close()
    more, chosen = max(0, len(chosen) - limit), chosen[:limit]
    path = copy = None
    findings = []
    if chosen:
        file = f"exercises-{name}"
        path, copy = dashboards.write(cfg, file, lambda: _page(chosen, dashboards.kept(cfg, file)))
        if copy:
            findings.append({"severity": "warn", "code": "EXERCISES_EDITED", "target": path, "detail": f"The page had changes by hand, for example answers. That version is now {copy}."})
        if dashboards.in_git(cfg, path):
            findings.append({"severity": "warn", "code": "DASHBOARD_IN_GIT", "target": path, "detail": "Git does not ignore this page, so your answers in it can get into Git. Add dashboards/ to .gitignore."})
    return {"contract": "ExerciseSet/1", "ok": True, "path": path, "copy": copy, "questions": [{k: x[k] for k in ("item_id", "competency_id", "form")} for x in chosen], "more": more,
            "held_back": [{"reason": k, "count": n, "text": HELD[k]} for k in HELD if (n := held[k])], "findings": findings,
            "note": "The page is not an answer and changes no record. Store each answer with `brain learner attempt add`, without a session. It counts as reported by the learner, so it never counts as alone."}


def _choose(c, skills: list[str] | None, at: str) -> tuple[list[dict], Counter]:
    due = {r[0] for r in c.execute("SELECT item_id FROM review_schedule WHERE item_id IS NOT NULL AND due_at<=?", (at,))}
    checks = {r[0] for r in c.execute("SELECT competency_id FROM review_schedule WHERE competency_id IS NOT NULL AND due_at<=?", (at,))}
    private = {r[0] for r in c.execute(PRIVATE)}
    waiting = {r[0] for r in c.execute("SELECT competency_id FROM reassessment WHERE status='open'")}
    seen = {r[0] for r in c.execute("SELECT item_id FROM attempt")} | {r[0] for r in c.execute("SELECT a.key FROM session, json_each(resume_json,'$.asked') a")}
    old = {r[0] for r in c.execute("SELECT item_id FROM item_claim JOIN claim USING(claim_id) WHERE state IN ('superseded','retired','under_review')")}
    by_skill, held = {}, Counter()
    for r in c.execute("SELECT i.* FROM item i JOIN competency k USING(competency_id) WHERE k.active=1 ORDER BY i.created_at, i.item_id"):
        key, item, rubric = r["competency_id"], r["item_id"], json.loads(r["rubric"])
        if key not in skills if skills is not None else item not in due and (key not in checks or r["form"] in ("recall", "mcq")):
            continue
        why = ("private" if key in private else "open_recheck" if key in waiting else "not_usable" if r["validity"] != "usable" else "old_rule" if item in old or re.search(r"<|==", r["applies"] or "")
               else "tests_wrong_idea" if rubric.get("misconceptions") else "too_long" if len(r["prompt"]) > LONGEST
               else None if item in due else ("not_due" if r["form"] == "recall" else "seen") if item in seen else None)
        if why:
            held[why] += 1
        else:
            by_skill.setdefault(key, []).append({"item_id": item, "competency_id": key, "form": r["form"], "prompt": r["prompt"], "value": "key" in rubric})
    order = [k for k in skills or by_skill if k in by_skill]
    return [by_skill[k][n] for n in range(max(map(len, by_skill.values()), default=0)) for k in order if n < len(by_skill[k])], held  # one question of each skill, then the next one


def _page(chosen: list[dict], copies: list[str]) -> list[str]:
    out = ["# Exercises", "", f"Made by `brain learner exercises` at {precise()[:10]}. The page has no answers. The next run with the same name replaces it, and keeps your version as a copy.", "",
           "- Work alone, without documents, search or an AI. If you used help, say so at the question.", "- When you finish, ask your agent: \"Check my exercises\". Or keep them for yourself: then nothing is recorded.",
           "- `brain` did not see you work. So these answers never count as \"alone\", also if they are correct. A new question in a session can show that."]
    if copies:
        out += ["", "Earlier versions with your text:", *(f"- {dashboards.link(x, x)}" for x in copies)]
    for n, x in enumerate(chosen, 1):
        text = _words(x["prompt"])
        fence = "`" * max([3, *(len(m) + 1 for m in re.findall(r"`+", text))])
        out += ["", f"## Question {n}", "", f"`{x['item_id']}`, {x['form']}" + (". Write only the value, the command or the letter." if x["value"] else ""), "", f"{fence}text", *text.split("\n"), fence, "", "Your answer:", "", "", "", "Help: none / documents or search / a hint / an AI"]
    return out


def _words(text: str) -> str:
    """The question as it is, in a block where nothing is active. Only invisible characters go, because they could hide words."""
    return "".join(x for x in text.replace("\r\n", "\n") if x in "\n\t" or unicodedata.category(x) not in ("Cc", "Cf", "Cs", "Zl", "Zp")).strip("\n")
