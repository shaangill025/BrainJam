"""Take all learning records out, and into a system that has none (docs/13 section 11).

One line of JSON is one row, exactly as it is stored. The fields, their types and their references come from the database schema, so a file
with a field that this program does not know is refused. The file has a checksum against damage. It has no signature: a person who edits
the file and its checksum can change the history."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.git import git
from ..core.ids import LONG, SHORT, precise
from . import records, report, schedule

FORMAT = "LearnerExport/1"
LINES, SUMMARY = "learner.jsonl", "summary.md"
# a table comes after the tables that it refers to
TABLES = ("competency", "competency_prereq", "competency_claim", "item", "item_claim", "session", "attempt", "grade_revision", "intervention", "mastery_event",
          "review_schedule", "misconception", "misconception_occurrence", "reassessment", "trial", "trial_skill", "trial_grade")
NEWER = ("trial", "trial_skill", "trial_grade")  # an export from before schema 6 does not name them
STATES = ("current", "under_review", "superseded", "retired")
ENDED = ("superseded", "retired")
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z")
KINDS = {"TEXT": str, "INTEGER": int}


# ---- export

def export(cfg: Config, folder: Path) -> dict:
    """Write a new folder, complete or not at all."""
    folder = folder.expanduser().absolute()
    findings = _place(cfg, folder)
    with records._writing(cfg) as c:  # nobody writes between the first and the last table
        for key, in c.execute("SELECT competency_id FROM competency").fetchall():
            schedule.sync(c, key)  # a schedule can wait for the next `due`
        if wrong := _differs(cfg, c):
            raise BrainError("RECORDS_DIFFER", f"{wrong[0][3]}: {wrong[0][2]}", "Run first: brain doctor --repair", 2)
        rows = {t: [dict(r) for r in c.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in TABLES}
        states = dict(c.execute("SELECT claim_id, state FROM claim WHERE claim_id IN (SELECT claim_id FROM competency_claim UNION SELECT claim_id FROM item_claim) ORDER BY 1").fetchall())
        at = precise()
        body = "".join(json.dumps({"record": t, **r}, ensure_ascii=False) + "\n" for t in TABLES for r in rows[t]).encode()
        counts = {t: len(rows[t]) for t in TABLES}
        head = {"contract": FORMAT, "exported_at": at, "counts": counts, "claims": states, "sha256": hashlib.sha256(body).hexdigest()}
        data = json.dumps(head, ensure_ascii=False).encode() + b"\n" + body
        _parse(data)  # an export that the import refuses is worth nothing
        summary = _summary(c, rows, states, at).encode()
    new = Path(tempfile.mkdtemp(dir=folder.parent, prefix=f".{folder.name}-"))  # only the user can open it
    try:
        for name, content in ((LINES, data), (SUMMARY, summary)):
            with open(os.open(new / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
        try:
            os.rename(new, folder)  # fails if somebody put a file there in the meantime
        except OSError:
            raise _taken(folder)
    finally:
        shutil.rmtree(new, ignore_errors=True)
    return {"contract": "LearnerExportResult/1", "ok": True, "folder": str(folder), "files": [LINES, SUMMARY], "counts": counts, "findings": findings}


def _taken(folder: Path) -> BrainError:
    return BrainError("EXPORT_EXISTS", f"{folder} exists. Nothing was changed.", "Name a new folder", 4)


def _place(cfg: Config, folder: Path) -> list[dict]:
    if folder.is_symlink() or folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise _taken(folder)
    if not folder.parent.is_dir():
        raise BrainError("FOLDER_MISSING", f"No folder {folder.parent}", "Create it first, or correct the name")
    real = folder.resolve()
    if real.is_relative_to(cfg.vault.resolve()):
        raise BrainError("EXPORT_IN_VAULT", "The records are private, and the vault is for search and Git", "Name a folder outside the vault")
    if git(real.parent, "remote", check=False) and not git(real.parent, "check-ignore", str(real / LINES), check=False):
        return [{"severity": "warn", "code": "EXPORT_IN_GIT", "target": str(folder), "detail": "This Git repository has a remote. The export has private answers: do not commit it, or move it to another folder."}]
    return []


def _differs(cfg: Config, c) -> list[tuple]:
    """Stored levels and other computed values that do not follow from the answers: (severity, code, detail, target)."""
    found = []
    report.diagnose(cfg, c, lambda *finding: found.append(finding), False)
    return found


# ---- import

@dataclass
class File:
    rows: dict[str, list[tuple[int, dict]]]  # with the line number
    claims: dict[str, str]  # the state of each claim at the time of the export


def read(path: Path) -> File:
    """Check a complete file. Writes nothing and needs no database."""
    path = path.expanduser()
    return _parse((path / LINES if path.is_dir() else path).read_bytes())


def load(cfg: Config, file: File, drop: bool = False) -> dict:
    """Store the records in one transaction, or nothing."""
    with records._writing(cfg) as c:
        for t in TABLES:
            if c.execute(f"SELECT 1 FROM {t}").fetchone():
                raise BrainError("LEARNER_NOT_EMPTY", "This system has learning records already. Nothing was changed.", "Import works only into a system without them. Two histories are not merged", 4)
        claims = {r[0] for r in c.execute("SELECT claim_id FROM claim")}
        # a check that has its change but not the verdict of the user would open again
        changes = {r[0] for r in c.execute("SELECT change_id FROM claim_impact WHERE basis='human' AND verdict='affected'")}
        no_claim = sorted(file.claims.keys() - claims)
        no_change = sorted({r["change_id"] for _, r in file.rows["reassessment"] if r["change_id"]} - changes)
        if (no_claim or no_change) and not drop:
            raise BrainError("REFERENCE_MISSING", f"This system does not have {len(no_claim)} claims and {len(no_change)} source changes that the records name, for example {(no_claim + no_change)[0]}. Nothing was changed.",
                             "For the claims: connect the vault first with brain init --existing. Or add --drop-missing: the records come in without these links, and the file keeps them", 4)
        lost, ended = set(no_claim), []
        about = {r["item_id"] for _, r in file.rows["item_claim"] if r["claim_id"] in lost and file.claims[r["claim_id"]] in ENDED}
        counts = {}
        for t in TABLES:
            counts[t] = 0
            for line, r in file.rows[t]:
                if t in ("competency_claim", "item_claim") and r["claim_id"] in lost:
                    continue
                if t == "reassessment" and r["change_id"] in no_change:
                    r = {**r, "change_id": None}
                if t == "item" and r["item_id"] in about and r["form"] == "recall" and r["validity"] == "usable":
                    r = {**r, "validity": "obsolete"}  # without its link, brain would ask this old question again
                    ended.append(r["item_id"])
                try:
                    c.execute(f"INSERT INTO {t}({','.join(r)}) VALUES({','.join('?' * len(r))})", tuple(r.values()))
                except sqlite3.IntegrityError as e:
                    raise _bad(line, f"{t}: {e}")
                counts[t] += 1
        before = _schedules(c)
        for _, r in file.rows["competency"]:
            schedule.sync(c, r["competency_id"])
        if wrong := _differs(cfg, c):
            raise BrainError("RECORDS_DIFFER", f"{wrong[0][3]}: the level or status in the file does not follow from the answers in the file. Nothing was changed.", "The file was edited, or another version of brain made it", 2)
        changed = len({key for key, _ in before ^ _schedules(c)})
        counts["review_schedule"] = c.execute("SELECT count(*) FROM review_schedule").fetchone()[0]
        return {"contract": "LearnerImportResult/1", "ok": True, "counts": counts, "dropped_claims": no_claim, "dropped_changes": no_change, "ended_questions": ended, "schedules_changed": changed}


def _schedules(c) -> set:
    return {(r[0] or r[1], r[2:]) for r in map(tuple, c.execute("SELECT item_id, competency_id, scheduler, state_json, due_at FROM review_schedule"))}


# ---- the checks of a file

def _bad(line: int, text: str) -> BrainError:
    return BrainError("EXPORT_INVALID", f"Line {line}: {text}. Nothing was changed.", "Use the file as brain wrote it", 2)


def _json(text, line: int, what: str = "this line"):
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        raise _bad(line, f"{what} is not JSON")


def _parse(data: bytes) -> File:
    first, _, body = data.partition(b"\n")
    head = _json(first, 1)
    if not isinstance(head, dict) or head.get("contract") != FORMAT:
        raise _bad(1, f"this is not a file with \"contract\": \"{FORMAT}\"")
    if set(head) != {"contract", "exported_at", "counts", "claims", "sha256"} or not isinstance(head["claims"], dict) or not all(s in STATES for s in head["claims"].values()):
        raise _bad(1, "a field is unknown, absent or wrong")
    if hashlib.sha256(body).hexdigest() != head["sha256"]:
        raise _bad(1, "the checksum is wrong, so the file is damaged, cut or edited")
    fields, links = _schema()
    rows = {t: [] for t in TABLES}
    for n, text in enumerate(body.split(b"\n")[:-1], 2):
        r = _json(text, n)
        t = r.pop("record", None) if isinstance(r, dict) else None
        if t not in TABLES:
            raise _bad(n, "`record` is unknown or absent")
        _fields(r, fields[t], n)
        rows[t].append((n, r))
    if not isinstance(head["counts"], dict) or {**dict.fromkeys(NEWER, 0), **head["counts"]} != {t: len(rows[t]) for t in TABLES}:
        raise _bad(1, "`counts` does not agree with the records")
    file = File(rows, head["claims"])
    _references(file, links)
    return file


def _schema() -> tuple[dict, dict]:
    """The fields and the references of each table, from the schema of this program."""
    c = sqlite3.connect(":memory:")
    try:
        for _, sql in db.migrations():
            c.executescript(sql)
        fields = {t: {name: (KINDS[kind], bool(needed or key)) for _, name, kind, needed, _, key in c.execute(f"PRAGMA table_info({t})")} for t in TABLES}
        return fields, {t: [(r[3], r[2]) for r in c.execute(f"PRAGMA foreign_key_list({t})")] for t in TABLES}
    finally:
        c.close()


def _fields(r: dict, fields: dict, n: int) -> None:
    if wrong := sorted(set(r) ^ set(fields)):
        raise _bad(n, f"field {wrong[0][:60]!r} is {'unknown' if wrong[0] in r else 'absent'}")
    for name, value in r.items():
        kind, needed = fields[name]
        if value is None and not needed:
            continue
        if type(value) is not kind or kind is int and abs(value) >= 2**63:
            raise _bad(n, f"`{name}` has the wrong type")
        if kind is str and re.search("[\ud800-\udfff]", value):
            raise _bad(n, f"`{name}` has a character that is not valid")
        if name == "at" or name.endswith("_at"):
            _time(value, n, name)
        prefix = {**SHORT, **LONG}.get(name.removesuffix("_id")) if name.endswith("_id") else None
        if prefix and not re.fullmatch(prefix + "[A-Za-z0-9]+", value):
            raise _bad(n, f"`{name}` is not an ID of this kind")


def _time(value, n: int, name: str) -> None:
    try:
        if not TIME.fullmatch(value):
            raise ValueError
        datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise _bad(n, f"`{name}` is not a time in UTC")


def _references(file: File, links: dict) -> None:
    """Each named record is in the file. The schema knows most references; the JSON texts have some more."""
    known = {t: {r.get(f"{t}_id") for _, r in file.rows[t]} for t in TABLES} | {"claim": set(file.claims)}

    def need(table: str, key, n: int) -> None:
        if not isinstance(key, str) or key not in known[table]:
            raise _bad(n, f"it names {table} {str(key)[:60]}, which is not in the file")

    for t in TABLES:
        for column, parent in links[t]:
            for n, r in file.rows[t]:
                if r[column] is not None and parent != "change_event":  # the import looks for the change in the database
                    need(parent, r[column], n)
    if extra := known["claim"] - {r["claim_id"] for t in ("competency_claim", "item_claim") for _, r in file.rows[t]}:
        raise _bad(1, f"no record names the claim {min(extra)[:60]}")
    rubrics, skill = {}, {}
    for n, r in file.rows["item"]:
        rubrics[r["item_id"]] = rubric = _rubric(r, n)
        skill[r["item_id"]] = r["competency_id"]
        for m in rubric.get("misconceptions", []):
            need("misconception", m["id"], n)
    for n, r in file.rows["session"]:
        state = _json(r["resume_json"] or "null", n, "`resume_json`")
        if not isinstance(state, dict) or set(state) - {"code", "skills"} != {"asked"} or not isinstance(state["asked"], dict) or "code" in state and not _code(state["code"]) or not isinstance(state.get("skills", []), list):
            raise _bad(n, "`resume_json` has a wrong form")
        for key in state.get("skills", []):
            need("competency", key, n)
        for item, at in state["asked"].items():
            need("item", item, n)
            _time(at, n, "resume_json")
    answered = {}
    for n, r in file.rows["attempt"]:
        answered[r["attempt_id"]] = skill[r["item_id"]]
        judged, rubric = _json(r["criteria_json"], n, "`criteria_json`"), rubrics[r["item_id"]]
        wanted = ["key"] if "key" in rubric else sorted(k["id"] for k in rubric["criteria"])
        if not _list(judged, {"id": str}, {"met", "learner_quote"}) or sorted(k["id"] for k in judged) != wanted or not all("met" in k and any(k["met"] is v for v in (True, False, None)) for k in judged):
            raise _bad(n, "`criteria_json` does not fit the question")
    for t, column in (("reassessment", "satisfied_by"), ("misconception_occurrence", "attempt_id")):
        for n, r in file.rows[t]:
            if r[column] and answered[r[column]] != r["competency_id"]:
                raise _bad(n, f"{r[column]} is an answer for another skill")
    designs = {}
    for n, r in file.rows["trial"]:
        x = designs[r["trial_id"]] = _json(r["design_json"], n, "`design_json`")
        if not isinstance(x, dict) or set(x) != {"methods", "pairs", "questions", "days"} or not _list(x["methods"], {"id": str, "how": str}) or len(x["methods"]) != 2 or not all(type(x[k]) is int and x[k] > 0 for k in ("pairs", "questions", "days")):
            raise _bad(n, "`design_json` has a wrong form")
    for n, r in file.rows["trial_skill"]:
        if r["method"] not in [m["id"] for m in designs[r["trial_id"]]["methods"]]:
            raise _bad(n, "`method` is not a method of this trial")
    questions = {r["attempt_id"]: rubrics[r["item_id"]] for _, r in file.rows["attempt"]}
    for n, r in file.rows["trial_grade"]:
        judged = _json(r["criteria_json"] or "null", n, "`criteria_json`")
        if "criteria" not in questions[r["attempt_id"]] or judged is not None and (not _list(judged, {"id": str, "met": bool}, {"learner_quote"}) or sorted(k["id"] for k in judged) != sorted(k["id"] for k in questions[r["attempt_id"]]["criteria"])):
            raise _bad(n, "`criteria_json` does not fit the question")
    for n, r in file.rows["misconception"]:
        if r["root_hypothesis"] is not None:
            need("misconception", r["root_hypothesis"], n)
    for n, r in file.rows["mastery_event"]:
        because = _json(r["because_json"], n, "`because_json`")
        if not isinstance(because, list) or not all(isinstance(b, str) for b in because):
            raise _bad(n, "`because_json` has a wrong form")


def _rubric(r: dict, n: int) -> dict:
    x = _json(r["rubric"], n, "`rubric`")
    good = isinstance(x, dict) and ("code" not in x or _code(x["code"], True)) and set(x) - {"misconceptions", "code"} in ({"key"}, {"criteria"}) and _list(x.get("misconceptions", []), {"id": str, "predicts": str})
    if good and "key" in x:
        good = isinstance(x["key"], list) and x["key"] and all(isinstance(k, str) for k in x["key"])
    elif good:
        good = x["criteria"] and _list(x["criteria"], {"id": str, "text": str, "required": bool})
    if not good:
        raise _bad(n, "`rubric` has a wrong form")
    return x


def _code(x, places: bool = False) -> bool:
    """The project and the commit of a session, or also the places of a question. The project itself is not in the file."""
    good = isinstance(x, dict) and set(x) == {"project_id", "commit"} | ({"places"} if places else set()) and all(isinstance(x[k], str) for k in ("project_id", "commit"))
    return good and re.fullmatch("[0-9a-f]{40,64}", x["commit"]) is not None and (not places or bool(x["places"]) and _list(x["places"], {"path": str, "lines": list, "sha256": str})
                                                                                 and all(len(p["lines"]) == 2 and all(type(n) is int for n in p["lines"]) for p in x["places"]))


def _list(value, needed: dict, also: set = frozenset()) -> bool:
    return isinstance(value, list) and all(isinstance(x, dict) and not set(x) - set(needed) - also and all(isinstance(x.get(k), kind) for k, kind in needed.items()) for x in value)


# ---- the summary for a person

def _summary(c, rows: dict, states: dict, at: str) -> str:
    """For reading only. The import does not use it."""
    of = lambda table, column, key: [r for r in rows[table] if r[column] == key]
    names = {r["competency_id"]: _line(r["statement"]) for r in rows["competency"]}
    out = ["# Learning records", "", f"Exported on {at[:10]}. **Private:** this file has your answers and errors. `{LINES}` has the complete records. A change in this file has no effect.", "",
           "| Skill | Level | Goal | Answers |", "|---|---|---|---|"]
    now = {k: records.measure(c, k) for k in names}
    items = {k: of("item", "competency_id", k) for k in names}
    answers = {k: sorted((a for i in items[k] for a in of("attempt", "item_id", i["item_id"])), key=lambda a: a["at"]) for k in names}
    level = lambda k: "not assessed" if now[k].level is None else str(now[k].level)
    skills = sorted(rows["competency"], key=lambda r: r["statement"].lower())
    out += [f"| {names[r['competency_id']].replace('|', chr(92) + '|')}{'' if r['active'] else ' (retired)'} | {level(r['competency_id'])} | {r['target_level']} | {len(answers[r['competency_id']])} |" for r in skills]
    for r in skills:
        k = r["competency_id"]
        out += ["", f"## {names[k]}", "", f"`{k}`, level {level(k)}: {'; '.join(now[k].because)}."]
        if now[k].missing:
            out.append(f"The next level needs: {'; '.join(now[k].missing)}.")
        for title, found in (("Learn first", [names[p["prereq_id"]] for p in of("competency_prereq", "competency_id", k)]),
                             ("Claims of the wiki", [f"`{p['claim_id']}` ({p['role']}, {states[p['claim_id']].replace('_', ' ')})" for p in of("competency_claim", "competency_id", k)])):
            if found:
                out += ["", f"{title}: {', '.join(found)}."]
        for i in items[k]:
            rubric = json.loads(i["rubric"])
            out += ["", f"### Question `{i['item_id']}` ({i['form']}{'' if i['validity'] == 'usable' else ', ' + i['validity']}{', for versions ' + _line(i['applies']) if i['applies'] else ''})", "", *_quote(i["prompt"]), ""]
            out += [f"- Accepted: {_line(x)}" for x in rubric.get("key", [])] + [f"- {'Must say' if x['required'] else 'Can say'}: {_line(x['text'])}" for x in rubric.get("criteria", [])]
            out += [f"- Code: {_line(p['path'])}, lines {p['lines'][0]} to {p['lines'][1]}, commit {rubric['code']['commit'][:12]}" for p in rubric.get("code", {}).get("places", [])]
            for a in answers[k]:
                if a["item_id"] != i["item_id"]:
                    continue
                grades = sorted(of("grade_revision", "attempt_id", a["attempt_id"]), key=lambda g: g["at"])
                kind = f", {a['error_kind']}" if a["error_kind"] else ""
                seen = "" if a["assistance_basis"] == "observed" else ", not observed by brain"
                out += ["", f"**{a['at'][:10]}: {a['outcome']}{kind}**, {a['assistance'].replace('_', ' ')}{seen}, graded by {a['grader']}", "", *_quote(a["response"])]
                out += ["", *(f"- New grade on {g['at'][:10]}: {g['outcome']}{', ' + g['error_kind'] if g['error_kind'] else ''} ({_line(g['reason'])})" for g in grades)] if grades else []
        history = [(t["at"], f"taught with {_line(t['method'])}: {_line(t['rationale'])}") for t in of("intervention", "competency_id", k)]
        history += [(m["at"], f"level {m['level']}: {'; '.join(json.loads(m['because_json']))}") for m in of("mastery_event", "competency_id", k)]
        history += [(e["created_at"], f"new check, {'a source changed: ' + _line(e['release_key'] or 'unknown') if e['reason'] == 'external_change' else e['reason'].replace('_', ' ')}. Now {e['status']}") for e in of("reassessment", "competency_id", k)]
        if history:
            out += ["", "### History", "", *(f"- {t[:10]}: {text}" for t, text in sorted(history))]
    for t in rows["trial"]:
        n = len({r["pair"] for r in of("trial_skill", "trial_id", t["trial_id"])})
        out += ["", f"## Trial: {_line(t['question'])}", "", f"`{t['trial_id']}`, {n} pairs, {'open' if not t['closed_at'] else 'closed on ' + t['closed_at'][:10]}."]
    if rows["misconception"]:
        out += ["", "## Wrong ideas"]
    for m in rows["misconception"]:
        seen = of("misconception_occurrence", "misconception_id", m["misconception_id"])
        out += ["", f"### {_line(m['statement'])}", "", f"`{m['misconception_id']}`, {m['status']}, answers that show it: {len(seen)}.", "", f"- Wrong because: {_line(m['why_wrong'])}", f"- Correct: {_line(m['correction'])}"]
    return "\n".join(out) + "\n"


def _line(text: str) -> str:
    return " ".join(text.split())


def _quote(text: str) -> list[str]:
    """A block that the text itself cannot close."""
    fence = "`" * max(3, 1 + max(map(len, re.findall("`+", text)), default=0))
    return [f"{fence}text", *text.splitlines(), fence]
