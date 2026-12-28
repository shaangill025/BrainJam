"""Write the learning records. A caller says what happened. Only this code sets the outcome, the grader, "observed" and the level."""
import json
import sys
from contextlib import contextmanager
from pathlib import Path

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import new_id, precise
from . import misconceptions, policy, schedule

MODES = ("study", "socratic", "drill", "practice", "exam", "onboard", "relearn")
FORMS = ("mcq", "recall", "explain", "derive", "apply", "debug", "design", "teach", "transfer")
ASSISTANCE = ("independent", "open_book", "hinted", "guided", "ai_produced")
PURPOSES = ("diagnostic", "practice", "check", "delayed", "transfer", "reassessment")
ERRORS = ("misconception", "slip", "gap", "guess")
LESSON_MODES = ("study", "socratic", "practice", "onboard")  # a drill, an exam and a recheck do not teach between the questions, or have their own order
MANY_POINTS = ("design", "teach", "transfer")  # one task that needs several points
OUTCOMES = {"c": "correct", "p": "partial", "i": "incorrect", "s": "incorrect", "v": "void"}


@contextmanager
def _writing(cfg: Config):
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            yield c
    finally:
        c.close()


def find(c, table: str, key: str):
    row = c.execute(f"SELECT * FROM {table} WHERE {table}_id=?", (key,)).fetchone()
    if not row:
        raise BrainError(f"{table.upper()}_UNKNOWN", f"No {table} {key[:60]}", "List the records with: brain learner status")
    return row


def add_competency(cfg: Config, statement: str, *, target: int, required: list[str], supporting: list[str], prerequisites: list[str], session: str | None = None) -> str:
    """`session`: the open session that will ask about it, so another agent finds it there before the first question."""
    if not statement.strip():
        raise BrainError("LEARNER_INPUT", "The statement is empty", 'Say what you can do, for example: "Explain what an HTTPX timeout limits"')
    with _writing(cfg) as c:
        same = c.execute("SELECT competency_id FROM competency WHERE active=1 AND lower(statement)=lower(?)", (statement.strip(),)).fetchone()
        if same:
            raise BrainError("COMPETENCY_EXISTS", f"This skill is {same[0]}", exit_code=4)
        key = new_id("competency")
        c.execute("INSERT INTO competency(competency_id,statement,target_level,created_at) VALUES(?,?,?,?)", (key, statement.strip(), target, precise()))
        _link_claims(c, "competency_claim(competency_id,claim_id,role)", key, {**dict.fromkeys(supporting, "supporting"), **dict.fromkeys(required, "required")})
        for other in dict.fromkeys(prerequisites):
            find(c, "competency", other)
            c.execute("INSERT INTO competency_prereq VALUES(?,?)", (key, other))
        if session:
            state = json.loads(open_session(c, session)["resume_json"])
            state.setdefault("skills", []).append(key)
            c.execute("UPDATE session SET resume_json=? WHERE session_id=?", (json.dumps(state), session))
        return key


def retire(cfg: Config, key: str) -> str:
    """The records stay. The skill leaves the lists."""
    with _writing(cfg) as c:
        find(c, "competency", key)
        c.execute("UPDATE competency SET active=0 WHERE competency_id=?", (key,))
        return key


def _link_claims(c, into: str, key: str, claims: dict[str, str | None], also: set[str] = frozenset()) -> None:
    """`also`: claims that the skill requires. A question can be about one that the wiki no longer makes, for example a removed argument."""
    for claim, role in claims.items():
        row = c.execute("SELECT state FROM claim WHERE claim_id=?", (claim,)).fetchone()
        if not row or row[0] in ("superseded", "retired") and claim not in also:
            raise BrainError("CLAIM_UNKNOWN", f"{claim[:40]} is not a claim that the wiki makes now", "List them with: brain claim list")
        values = (key, claim) if role is None else (key, claim, role)
        c.execute(f"INSERT INTO {into} VALUES({','.join('?' * len(values))})", values)


def add_misconception(cfg: Config, file: Path) -> str:
    return misconceptions.add(cfg, _message(file, "Misconception/1", {"statement": str, "why_wrong": str, "correction": str}, {"attempt_id": str, "learner_quote": str, "members": list}))


def add_item(cfg: Config, file: Path, session: str | None = None, no_lesson: bool = False, place=None) -> str | dict:
    """Store a question. With a session, also give it out. `place` checks one place in the code of a project: (where, path, first, last, quote) -> what to store."""
    x = _message(file, "Item/1", {"competency_id": str, "form": FORMS, "prompt": str}, {"criteria": list, "key": list, "applies": str, "claims": list, "misconceptions": list, "code": list})
    key, criteria = x.get("key"), x.get("criteria")
    if bool(key) == bool(criteria):
        raise BrainError("LEARNER_INPUT", "A question needs `key` or `criteria`, not both", "`key`: the accepted answers, which brain compares itself. `criteria`: what a correct answer must say, one yes-or-no point each")
    if key and not all(isinstance(k, str) and _plain(k) for k in key):
        raise BrainError("LEARNER_INPUT", "`key` must be a list of texts")
    if x["form"] == "mcq" and not key:
        raise BrainError("LEARNER_INPUT", "A multiple-choice question needs a key")
    if criteria:
        for r in criteria:
            if not isinstance(r, dict) or set(r) - {"id", "text", "required"} or not all(isinstance(r.get(k), str) and r[k].strip() for k in ("id", "text")) or not isinstance(r.get("required", True), bool):
                raise BrainError("LEARNER_INPUT", "Each criterion needs `id` and `text`, and can have `required`")
        if len({r["id"] for r in criteria}) < len(criteria) or not any(r.get("required", True) for r in criteria):
            raise BrainError("LEARNER_INPUT", "The criteria need different IDs, and at least one must be required")
    claims = x.get("claims", [])
    if not all(isinstance(k, str) for k in claims):
        raise BrainError("LEARNER_INPUT", "`claims` must be a list of claim IDs")
    rubric = {"key": key} if key else {"criteria": [{"id": r["id"], "text": r["text"], "required": r.get("required", True)} for r in criteria]}
    with _writing(cfg) as c:
        find(c, "competency", x["competency_id"])
        if session and x["form"] not in MANY_POINTS and sum(r.get("required", True) for r in criteria or []) > 2 and open_session(c, session)["mode"] in LESSON_MODES:
            raise BrainError("TOO_MANY_POINTS", "This question needs more than two points, so a good answer can fail because of one that the learner did not notice", "Ask for one thing: the result, and at most its reason. Make a new question for each other point, or mark it with \"required\": false")
        if "misconceptions" in x:  # kept with the rubric, which never changes after an answer
            rubric["misconceptions"] = misconceptions.predictions(c, x["misconceptions"], key, lambda text: _plain(text, x["form"]))
        if "code" in x:
            rubric["code"] = _places(c, x["code"], session, place)
        item = new_id("item")
        c.execute("INSERT INTO item(item_id,competency_id,form,prompt,rubric,validator,applies,created_at) VALUES(?,?,?,?,?,?,?,?)",
                  (item, x["competency_id"], x["form"], x["prompt"], json.dumps(rubric, ensure_ascii=False), "key" if key else "rubric_llm", x.get("applies"), precise()))
        needed = {r[0] for r in c.execute("SELECT claim_id FROM competency_claim WHERE competency_id=? AND role='required'", (x["competency_id"],))}
        _link_claims(c, "item_claim(item_id,claim_id)", item, dict.fromkeys(claims), needed)
        return _ask(c, item, session, no_lesson) if session else item


def show_item(cfg: Config, key: str) -> dict:
    """What a correct answer must say, to judge an answer that was written without a session. It does not give the question out, and it says only that a key exists."""
    c = db.open_state(cfg.state)
    try:
        row = find(c, "item", key)
    finally:
        c.close()
    rubric = json.loads(row["rubric"])
    return {"contract": "ItemView/1", **{k: row[k] for k in ("item_id", "competency_id", "form", "prompt", "validity")}, "graded_by": "key" if "key" in rubric else "criteria", "criteria": rubric.get("criteria", [])}


def _places(c, given: list, session: str | None, place) -> dict:
    """The exact places that a question is about, at the commit of the session. They are kept with the rubric."""
    where = json.loads(open_session(c, session)["resume_json"]).get("code") if session else None
    if not where or not place:
        raise BrainError("CODE_NO_PROJECT", "A question about code needs a session that names the project", "brain learner session start --mode onboard --project PROJECT, then brain learner ask --new FILE --session SESSION")
    whole = lambda n: isinstance(n, int) and not isinstance(n, bool)
    if not 1 <= len(given) <= 6 or not all(isinstance(p, dict) and set(p) == {"path", "lines", "quote"} and isinstance(p["path"], str) and isinstance(p["quote"], str) and isinstance(p["lines"], list)
                                           and len(p["lines"]) == 2 and all(map(whole, p["lines"])) for p in given):
        raise BrainError("LEARNER_INPUT", "`code` has 1 to 6 places, each with `path`, `lines` (the first and the last one) and `quote` (exact words from these lines)")
    return {**where, "places": [place(where, p["path"], *p["lines"], p["quote"]) for p in given]}


def code_of(cfg: Config, session: str | None, item: str | None) -> dict:
    """The project and the commit of an open session, or the places of a question."""
    c = db.open_state(cfg.state)
    try:
        code = json.loads(find(c, "item", item)["rubric"] if item else open_session(c, session)["resume_json"]).get("code")
    finally:
        c.close()
    if not code:
        raise BrainError("CODE_NO_PROJECT", f"{item or session} is not about the code of a project", "Start a session with: brain learner session start --mode onboard --project PROJECT")
    return code


def start(cfg: Config, mode: str, goal: str | None, minutes: int | None, code: dict | None = None) -> str:
    """`code`: the project and the commit that the questions of this session are about."""
    if mode == "onboard" and not code:
        raise BrainError("PROJECT_NEEDED", "The mode `onboard` needs a registered project", "Add --project PROJECT. The projects are in: brain project list")
    with _writing(cfg) as c:
        key = new_id("session")
        c.execute("INSERT INTO session(session_id,mode,goal,minutes_planned,started_at,resume_json) VALUES(?,?,?,?,?,?)", (key, mode, goal, minutes, precise(), json.dumps({"asked": {}, **({"code": code} if code else {})})))
        return key


def end(cfg: Config, key: str) -> str:
    with _writing(cfg) as c:
        open_session(c, key)
        c.execute("UPDATE session SET ended_at=? WHERE session_id=?", (precise(), key))
        return key


def open_session(c, key: str):
    row = find(c, "session", key)
    if row["ended_at"]:
        raise BrainError("SESSION_ENDED", f"{key} ended at {row['ended_at'][:19]}Z", "Start a new one with: brain learner session start --mode MODE", 4)
    return row


def ask(cfg: Config, item: str, session: str, no_lesson: bool = False) -> dict:
    with _writing(cfg) as c:
        return _ask(c, item, session, no_lesson)


def next_step(c, session: str, competency: str) -> dict:
    """What the answers in this session ask for before the next question about a skill. Each value is a reason or null.

    `lesson_first`: one wrong or two partly correct answers since the last lesson. `change_skill`: a lesson was given and one answer came after it, so another
    skill is next, or two lessons did not help. An explanation after a correct answer is not a lesson."""
    out = {"lesson_first": None, "change_skill": None}
    s = find(c, "session", session)
    if s["mode"] not in LESSON_MODES:
        return out
    answers = [(r["at"], 0, r["final_outcome"]) for r in c.execute("""SELECT a.at, a.final_outcome FROM attempt_effective a JOIN item i USING(item_id) WHERE a.session_id=? AND i.competency_id=?
                                                                     AND i.validity<>'invalid' AND a.final_outcome<>'void' AND a.final_error_kind IS NOT 'slip'""", (session, competency))]
    taught = [(r[0], 1, None) for r in c.execute("SELECT at FROM intervention WHERE competency_id=? AND at>=?", (competency, s["started_at"]))]
    wrong, partly, lessons, taught_last, tried = 0, 0, 0, False, None  # `tried`: when the first question after the last lesson was answered
    for at, lesson, outcome in sorted([*answers, *taught], key=lambda x: x[:2]):
        if lesson:
            if wrong or partly:
                lessons, taught_last, tried = lessons + 1, True, None
            wrong = partly = 0
            continue
        wrong, partly, lessons = wrong + (outcome == "incorrect"), partly + (outcome == "partial"), 0 if outcome == "correct" else lessons
        tried = tried or (at if taught_last else None)
    if wrong or partly > 1:
        said = [f"{n} {name} answer{'s' if n > 1 else ''}" for n, name in ((wrong, "wrong"), (partly, "partly correct")) if n]
        out["lesson_first"] = f"{' and '.join(said)} since the last lesson"
        if lessons > 1:
            out["change_skill"] = f"{lessons} lessons in this session did not help. Leave this skill for another day"
    elif tried and not c.execute("SELECT 1 FROM attempt a JOIN item i USING(item_id) WHERE a.session_id=? AND i.competency_id<>? AND a.at>?", (session, competency, tried)).fetchone():
        out["change_skill"] = "This skill had a lesson and a question after it. Ask about another skill now, and come back later"
    return out


def _ask(c, item: str, session: str, no_lesson: bool) -> dict:
    """Give out a question. Only the next answer to it in this session can count as observed."""
    s = open_session(c, session)
    state, row = json.loads(s["resume_json"]), find(c, "item", item)
    rubric = json.loads(row["rubric"])
    if s["mode"] == "onboard" and "code" in state and rubric.get("code", {}).get("project_id") != state["code"]["project_id"]:
        raise BrainError("CODE_MISSING", "In this session, each question names the exact places in the code of its project", 'Add "code": [{"path": "…", "lines": [10, 24], "quote": "<exact words from these lines>"}]')
    if not no_lesson and (why := next_step(c, session, row["competency_id"])["lesson_first"]):
        raise BrainError("LESSON_FIRST", f"Teach this skill before the next question about it: {why}", f"Give a full explanation and record it: brain learner taught {row['competency_id']} --session {session} … "
                         "Only if the user wants to try again without a lesson: --no-lesson", 4)
    if row["validity"] != "usable":
        raise BrainError("ITEM_NOT_USABLE", f"{item} is {row['validity']}", exit_code=4)
    state["asked"][item] = precise()
    c.execute("UPDATE session SET resume_json=? WHERE session_id=?", (json.dumps(state), session))
    return {"contract": "Question/1", "item_id": item, "session_id": session, "competency_id": row["competency_id"], "form": row["form"], "prompt": row["prompt"],
            "graded_by": "key" if "key" in rubric else "criteria", "criteria": rubric.get("criteria", []), "misconceptions": rubric.get("misconceptions", []),
            **({"code": rubric["code"]} if "code" in rubric else {})}  # the key itself is never shown here


def teach(cfg: Config, competency: str, session: str | None, method: str, reason: str, minutes: int | None = None, outside_trial: bool = False) -> str:
    from . import trial
    if minutes is not None and not 1 <= minutes <= 1440:
        raise BrainError("USAGE", "--minutes is 1 to 1440")
    with _writing(cfg) as c:
        find(c, "competency", competency)
        trial.check_lesson(c, competency, method, minutes, outside_trial)
        if session:
            open_session(c, session)
        key = new_id("intervention")
        c.execute("INSERT INTO intervention(intervention_id,competency_id,session_id,method,rationale,seconds,at) VALUES(?,?,?,?,?,?,?)", (key, competency, session, method, reason, minutes and minutes * 60, precise()))
        update_level(c, competency)
        return key


def answer(cfg: Config, file: Path) -> tuple[str, str]:
    """Store one answer. Returns (attempt, competency)."""
    x = _message(file, "Attempt/1", {"item_id": str, "response": str, "assistance": ASSISTANCE, "purpose": PURPOSES},
                 {"session_id": str, "criteria": list, "learner_confidence": int, "error_kind": ERRORS, "grader_model": str, "subject_version": str, "seconds": int, "shows": list})
    if not 0 <= x.get("learner_confidence", 0) <= 100 or x.get("seconds", 0) < 0:
        raise BrainError("LEARNER_INPUT", "`learner_confidence` is 0 to 100 and `seconds` is not negative")
    with _writing(cfg) as c:
        item, observed, at = find(c, "item", x["item_id"]), False, precise()
        if session := x.get("session_id"):
            state = json.loads(open_session(c, session)["resume_json"])
            asked = state["asked"].pop(item["item_id"], None)
            observed = asked is not None
            if observed and x["assistance"] == "independent" and c.execute("SELECT 1 FROM intervention WHERE competency_id=? AND at>=?", (item["competency_id"], asked)).fetchone():
                raise BrainError("NOT_INDEPENDENT", "The learner was taught this skill after the question", "Record the answer as guided, or ask again", 4)
            c.execute("UPDATE session SET resume_json=? WHERE session_id=?", (json.dumps(state), session))
        rubric = json.loads(item["rubric"])
        if "key" in rubric:
            if "criteria" in x:
                raise BrainError("LEARNER_INPUT", "This question has a key. Send no criteria: brain compares the answer itself")
            met = _plain(x["response"], item["form"]) in [_plain(k, item["form"]) for k in rubric["key"]]
            outcome, criteria, grader = "correct" if met else "incorrect", [{"id": "key", "met": met}], "key"
        else:
            criteria, grader = _judged(rubric["criteria"], x), "llm"
            outcome = _outcome(rubric["criteria"], {r["id"]: r["met"] for r in criteria})
        kind = x.get("error_kind")
        if kind == "slip" and not c.execute("""SELECT 1 FROM attempt_effective WHERE session_id=? AND item_id=? AND final_outcome='correct' AND assistance='independent' AND assistance_basis='observed'""",
                                            (session, item["item_id"])).fetchone():
            raise BrainError("NOT_A_SLIP", "A slip needs a correct answer to the same question without help in the same session", "Leave error_kind out. The user can mark a slip with: brain learner grade", 4)
        if outcome == "correct":
            kind = "guess" if kind == "guess" or x.get("learner_confidence", 100) <= policy.GUESS else None
        shows = x.get("shows", [])
        if not all(isinstance(m, dict) and set(m) == {"id", "learner_quote"} and isinstance(m["id"], str) for m in shows):
            raise BrainError("LEARNER_INPUT", "Each entry of `shows` needs `id` and `learner_quote`: the words that show this wrong idea")
        for m in shows:
            misconceptions.can_show(x["response"], m["learner_quote"], outcome, kind, x.get("learner_confidence"), x["assistance"])
        shown = [m["id"] for m in shows]
        if "key" in rubric and outcome == "incorrect" and not misconceptions.no_idea(kind, x.get("learner_confidence")) and x["assistance"] != "ai_produced":  # brain compares a predicted answer itself
            shown += [m["id"] for m in rubric.get("misconceptions", []) if _plain(m["predicts"], item["form"]) == _plain(x["response"], item["form"])]
        if shown:
            kind = "misconception"
        key = new_id("attempt")
        c.execute("""INSERT INTO attempt(attempt_id,session_id,item_id,item_version,response,criteria_json,outcome,assistance,assistance_basis,error_kind,learner_confidence,grader,grader_model,purpose,subject_version,seconds,at)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (key, session, item["item_id"], item["version"], x["response"], json.dumps(criteria, ensure_ascii=False), outcome, x["assistance"], "observed" if observed else "self_report", kind,
                   x.get("learner_confidence"), grader, x.get("grader_model") if grader == "llm" else None, x["purpose"], x.get("subject_version"), x.get("seconds"), at))
        for m in shown:
            misconceptions.see(c, m, key, item["competency_id"])
        update_level(c, item["competency_id"])
        return key, item["competency_id"]


def _judged(rubric: list[dict], x: dict) -> list[dict]:
    """The model says yes, no or "cannot judge" for each criterion. A yes needs the learner's own words."""
    given, response = x.get("criteria") or [], " ".join(x["response"].split())
    for r in given:
        if not isinstance(r, dict) or set(r) - {"id", "met", "learner_quote"} or r.get("met", 0) not in (True, False, None) or isinstance(r.get("met", 0), int) and not isinstance(r.get("met", 0), bool):
            raise BrainError("LEARNER_INPUT", "Each criterion needs `id` and `met` (true, false, or null for: cannot judge), and can have `learner_quote`")
    if sorted(str(r.get("id")) for r in given) != sorted(r["id"] for r in rubric):
        raise BrainError("LEARNER_INPUT", f"Judge each criterion once: {', '.join(r['id'] for r in rubric)}")
    for r in given:
        quote = r.get("learner_quote")
        if r["met"] and not (isinstance(quote, str) and quote.strip() and " ".join(quote.split()) in response):
            raise BrainError("QUOTE_NOT_IN_ANSWER", f"Criterion {r['id']} is met, but `learner_quote` is not in the answer", "Copy the words of the learner exactly", 2)
    return given


def _outcome(rubric: list[dict], met: dict) -> str:
    required = [met[r["id"]] for r in rubric if r["required"]]
    if None in required:
        return "void"  # until a person decides
    return "correct" if all(required) else "partial" if any(met.values()) else "incorrect"


def _plain(text: str, form: str = "") -> str:
    """Spaces at the end of a line and around the answer do not count. Case counts, except for the letter of a choice."""
    lines = "\n".join(line.rstrip() for line in text.strip().splitlines())
    return lines.casefold() if form == "mcq" else lines


def grade(cfg: Config, key: str) -> str:
    """The judgment of a person. It needs a terminal, so a tutor cannot send it."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise BrainError("NEEDS_A_PERSON", "Only the user can grade, in a terminal", f"Ask the user to run: brain learner grade {key[:60]}", 4)
    c = db.open_state(cfg.state)
    try:
        find(c, "attempt", key)
        a = c.execute("SELECT a.*, i.prompt, i.rubric, i.competency_id FROM attempt_effective a JOIN item i USING(item_id) WHERE attempt_id=?", (key,)).fetchone()
        rubric = json.loads(a["rubric"])
        judged = {r["id"]: r for r in json.loads(a["criteria_json"])}
        print(f"Question: {a['prompt']}\n\nYour answer: {a['response']}\n")
        for r in rubric.get("criteria", []):
            print(f"  {({True: 'yes', False: 'no', None: '?'})[judged[r['id']]['met']]:3} {r['text']}")
        if "key" in rubric:
            print(f"  Accepted: {' | '.join(rubric['key'])}")
        print(f"\nGrade now: {a['final_outcome']}")
        choice = input("The answer is [c]orrect, [p]artly correct, [i]ncorrect, a [s]lip, or [v]oid (bad question). Enter: no change. ").strip().lower()[:1]
        if choice not in OUTCOMES:
            raise BrainError("NOT_GRADED", "Nothing was changed", exit_code=4)
        reason = input("Reason (Enter: none): ").strip() or "judged by the user"
        with db.transaction(c):
            c.execute("INSERT INTO grade_revision(attempt_id,outcome,error_kind,basis,reason,by,at) VALUES(?,?,?,'human',?,'user',?)", (key, OUTCOMES[choice], "slip" if choice == "s" else None, reason, precise()))
            update_level(c, a["competency_id"])
        return a["competency_id"]
    except EOFError:
        raise BrainError("NOT_GRADED", "Nothing was changed", exit_code=4)
    finally:
        c.close()


def evidence(c, competency: str) -> tuple[list[dict], list[tuple], list[tuple]]:
    """(answers, teaching, rechecks after a source change) of one skill."""
    answers = [dict(r) for r in c.execute("""SELECT a.*, i.form, s.mode FROM attempt_effective a JOIN item i USING(item_id) LEFT JOIN session s USING(session_id)
                                             WHERE i.competency_id=? AND a.final_outcome<>'void' AND i.validity<>'invalid' ORDER BY a.at, a.attempt_id""", (competency,))]
    taught = [tuple(r) for r in c.execute("SELECT at, session_id FROM intervention WHERE competency_id=?", (competency,))]
    changes = [tuple(r) for r in c.execute("SELECT created_at, decided_at, status FROM reassessment WHERE competency_id=? AND reason='external_change'", (competency,))]
    return answers, taught, changes


def measure(c, competency: str) -> policy.Level:
    return policy.assess(*evidence(c, competency))


def stored_level(c, competency: str) -> int | None:
    row = c.execute("SELECT level FROM mastery_event WHERE competency_id=? ORDER BY at DESC LIMIT 1", (competency,)).fetchone()
    return row[0] if row else None


def update_level(c, competency: str) -> bool:
    """Add an event if the level is not the last one. Old events stay. The next checks follow from the same answers."""
    schedule.sync(c, competency)
    misconceptions.sync(c)
    new = measure(c, competency)
    if new.level is None or new.level == stored_level(c, competency):  # void answers alone cannot take a level away without a new answer
        return False
    c.execute("INSERT INTO mastery_event VALUES(?,?,?,?,?)", (competency, precise(), new.level, policy.VERSION, json.dumps(new.because)))
    return True


def _message(file: Path, contract: str, required: dict, optional: dict) -> dict:
    """Read one JSON object and refuse everything that the contract does not name, for example a grader or a level."""
    try:
        x = json.loads(file.read_text())
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BrainError("LEARNER_INPUT", f"{file.name} is not JSON: {e}")
    if not isinstance(x, dict) or x.get("contract") != contract:
        raise BrainError("LEARNER_INPUT", f"{file.name} needs one object with \"contract\": \"{contract}\"")
    if set(x) & {"grader", "assistance_basis", "outcome", "level"}:
        raise BrainError("SET_BY_BRAIN", "Only brain sets the outcome, the grader, the basis and the level", "Remove these fields")
    if unknown := set(x) - {"contract"} - set(required) - set(optional):
        raise BrainError("LEARNER_INPUT", f"Unknown field: {', '.join(sorted(unknown))}")
    for name, kind in {**required, **optional}.items():
        if name not in x:
            if name in required:
                raise BrainError("LEARNER_INPUT", f"`{name}` is missing")
        elif isinstance(kind, tuple):
            if x[name] not in kind:
                raise BrainError("LEARNER_INPUT", f"`{name}` must be one of: {', '.join(kind)}")
        elif not isinstance(x[name], kind) or isinstance(x[name], bool) or name in required and not x[name].strip():
            raise BrainError("LEARNER_INPUT", f"`{name}` is empty or has the wrong type")
    return x
