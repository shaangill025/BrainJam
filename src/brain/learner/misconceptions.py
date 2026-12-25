"""Wrong ideas behind errors (docs/13 section 8). A status follows from the recorded answers, like a level, and nobody can set one.

A question that tests an idea stores the wrong answer that the idea predicts. It is stored before the learner answers, so an idea
cannot be fitted to an answer afterwards. A shared root is a record of its own: the answers of its members make it a suspicion, and
only a question that tests the root can confirm it."""
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import new_id, precise
from .policy import GUESS, TEACHING, two_days

ACTIVE = ("relapsed", "confirmed", "suspected")  # the most urgent first
NO_IDEA = ("gap", "guess", "slip")  # such an error says nothing about an idea


@dataclass
class State:
    status: str = "rejected"
    because: str = "no recorded answer shows it now"
    needs: str | None = None  # test: a question that it would get wrong. correction: teach it. check: ask on another day
    since: str = ""  # the last event
    items: set = field(default_factory=set)


def assess(answers: list[dict], taught: list[tuple[str, str | None]], root: bool = False) -> State:
    """`answers`: rows of attempt_effective with form and mode that show the idea (`shown`) or belong to a question that tests it (`tested`), oldest first."""
    x, logged, good, corrected, was_taught = State(), {s for _, s in taught}, [], None, False
    for at, _, a in sorted([(t, 1, None) for t, _ in taught] + [(a["at"], 0, a) for a in answers], key=lambda e: e[:2]):
        trial = root and x.status == "suspected"  # teaching about one member says nothing about a shared root
        if a is None:
            if x.status in ACTIVE and not trial:
                was_taught, x.since = True, at
            continue
        day, right, says_nothing = at[:10], a["final_outcome"] == "correct", a["final_outcome"] == "void" or a["final_outcome"] != "correct" and no_idea(a["final_error_kind"], a["learner_confidence"])
        if a["shown"] and not right and not says_nothing:
            if x.status == "corrected":
                x.status, x.because = "relapsed", f"it came back on {day}, after the correction on {corrected}"
            elif x.status == "rejected":
                x.status, x.because, x.items = "suspected", f"the answer on {day} shows it", set()
            elif x.status == "suspected" and a["tested"] and a["item_id"] not in x.items:
                x.status, x.because = "confirmed", f"it predicted the wrong answer to another question on {day}"
            x.items.add(a["item_id"])
            good, was_taught, x.since = [], False, at
        elif x.status in ACTIVE and a["tested"] and a["assistance"] == "independent" and a["assistance_basis"] == "observed" and a["form"] != "mcq" and not says_nothing:
            lesson = not trial and (was_taught or a["mode"] in TEACHING and a["session_id"] not in logged and a["purpose"] != "diagnostic")
            if x.status == "suspected" and not lesson:
                x.status, x.because, x.since = "rejected", f"it predicted a wrong answer on {day}, but the answer was {'correct' if right else 'a different one'}", at
            elif right:
                good, x.since = [*good, a], at
                if any(two_days(b, a) and b["item_id"] != a["item_id"] for b in good):
                    x.status, x.because, corrected = "corrected", f"correct answers without help to two questions that it would get wrong, the last on {day}", day
    if x.status in ACTIVE:
        x.needs = "check" if good or was_taught else "test" if x.status == "suspected" else "correction"
    return x


def no_idea(kind: str | None, confidence: int | None) -> bool:
    """A gap, a slip or a guess, also one that only the stated confidence shows."""
    return kind in NO_IDEA or confidence is not None and confidence <= GUESS


def state(c, key: str) -> State:
    members = _members(c, key)
    seen = {r[0] for r in c.execute(f"SELECT attempt_id FROM misconception_occurrence WHERE misconception_id IN ({_marks(key, *members)})", (key, *members))}
    tests = _tests(c, key)
    answers = [{**dict(r), "shown": r["attempt_id"] in seen, "tested": r["item_id"] in tests} for r in c.execute(
        """SELECT a.*, i.form, i.competency_id, s.mode FROM attempt_effective a JOIN item i USING(item_id) LEFT JOIN session s USING(session_id)
           WHERE i.validity<>'invalid' ORDER BY a.at, a.attempt_id""") if r["attempt_id"] in seen or r["item_id"] in tests]
    skills = {a["competency_id"] for a in answers}
    return assess(answers, [tuple(r) for r in c.execute(f"SELECT at, session_id FROM intervention WHERE competency_id IN ({_marks(*skills)})", tuple(skills))], bool(members))


def _marks(*values) -> str:
    return ",".join("?" * len(values))


def _members(c, root: str) -> list[str]:
    return [r[0] for r in c.execute("SELECT misconception_id FROM misconception WHERE root_hypothesis=? ORDER BY created_at, misconception_id", (root,))]


def _tests(c, key: str) -> list[str]:
    """The questions that test an idea, oldest first."""
    return [r["item_id"] for r in c.execute("SELECT item_id, rubric FROM item WHERE instr(rubric, ?) ORDER BY created_at, item_id", (key,)) if any(m["id"] == key for m in json.loads(r["rubric"]).get("misconceptions", []))]


def sync(c) -> list[str]:
    """Make each stored status equal to what the answers say."""
    changed = []
    for r in c.execute("SELECT misconception_id, status FROM misconception").fetchall():
        if (now := state(c, r["misconception_id"]).status) != r["status"]:
            c.execute("UPDATE misconception SET status=? WHERE misconception_id=?", (now, r["misconception_id"]))
            changed.append(r["misconception_id"])
    return changed


def add(cfg: Config, x: dict) -> str:
    """Record an idea that one answer shows, or a possible shared root of several ideas."""
    if ("members" in x) == ("attempt_id" in x) or ("learner_quote" in x) != ("attempt_id" in x):
        raise BrainError("LEARNER_INPUT", "Send `attempt_id` with `learner_quote`, or `members`", "`attempt_id`: the answer that shows the idea. `members`: two or more ideas that can have one cause")
    c = db.open_state(cfg.state)
    try:
        with db.transaction(c):
            same = c.execute("SELECT misconception_id FROM misconception WHERE status<>'rejected' AND lower(statement)=lower(?)", (x["statement"].strip(),)).fetchone()
            if same:
                raise BrainError("MISCONCEPTION_EXISTS", f"This idea is {same[0]}", "Name it in `shows` when you record an answer", 4)
            key = new_id("misconception")
            c.execute("INSERT INTO misconception(misconception_id,statement,why_wrong,correction,status,created_at) VALUES(?,?,?,?,'suspected',?)", (key, x["statement"].strip(), x["why_wrong"], x["correction"], precise()))
            if "members" in x:
                _group(c, key, x["members"])
            else:
                a = c.execute("SELECT a.*, i.competency_id FROM attempt_effective a JOIN item i USING(item_id) WHERE attempt_id=?", (x["attempt_id"],)).fetchone()
                if not a:
                    raise BrainError("ATTEMPT_UNKNOWN", f"No attempt {x['attempt_id'][:60]}", "Use the attempt_id that this command returned: brain learner attempt add")
                can_show(a["response"], x["learner_quote"], a["final_outcome"], a["final_error_kind"], a["learner_confidence"], a["assistance"])
                see(c, key, a["attempt_id"], a["competency_id"])
            sync(c)
            return key
    finally:
        c.close()


def _group(c, root: str, members: list) -> None:
    if not all(isinstance(m, str) for m in members) or len(set(members)) < 2:
        raise BrainError("LEARNER_INPUT", "`members` needs two or more IDs")
    for m in members:
        row = find(c, m)
        if row["status"] == "rejected" or _members(c, m) or row["root_hypothesis"] and find(c, row["root_hypothesis"])["status"] != "rejected":
            raise BrainError("LEARNER_INPUT", f"{m} is rejected, is a root, or has a root", exit_code=4)
    if c.execute(f"SELECT count(DISTINCT competency_id) FROM misconception_occurrence WHERE misconception_id IN ({_marks(*members)})", members).fetchone()[0] < 2:
        raise BrainError("LEARNER_INPUT", "The members are errors in one skill", "A shared root needs answers from two skills")
    c.executemany("UPDATE misconception SET root_hypothesis=? WHERE misconception_id=?", [(root, m) for m in members])


def can_show(response: str, quote, outcome: str, kind: str | None, confidence: int | None, assistance: str) -> None:
    if outcome not in ("incorrect", "partial") or no_idea(kind, confidence) or assistance == "ai_produced":
        raise BrainError("SHOWS_NO_IDEA", "Only a wrong answer of the learner can show a wrong idea, and not a gap, a guess or a slip", exit_code=4)
    if not (isinstance(quote, str) and quote.strip() and " ".join(quote.split()) in " ".join(response.split())):
        raise BrainError("QUOTE_NOT_IN_ANSWER", "`learner_quote` is not in the answer", "Copy the words of the learner exactly", 2)


def see(c, key: str, attempt: str, competency: str) -> None:
    c.execute("INSERT OR IGNORE INTO misconception_occurrence VALUES(?,?,?)", (find(c, key)["misconception_id"], attempt, competency))


def find(c, key: str):
    row = c.execute("SELECT * FROM misconception WHERE misconception_id=?", (key,)).fetchone()
    if not row:
        raise BrainError("MISCONCEPTION_UNKNOWN", f"No misconception {key[:60]}", "List them with: brain learner misconception list --all")
    return row


def predictions(c, given: list, key: list | None, plain) -> list[dict]:
    """The wrong answers that known ideas predict for a new question."""
    if not all(isinstance(m, dict) and set(m) == {"id", "predicts"} and all(isinstance(v, str) and v.strip() for v in m.values()) for m in given) or len({m["id"] for m in given}) < len(given):
        raise BrainError("LEARNER_INPUT", "Each entry of `misconceptions` needs a different `id`, and `predicts`: the wrong answer that this idea leads to")
    for m in given:
        if find(c, m["id"])["status"] == "rejected":
            raise BrainError("LEARNER_INPUT", f"{m['id']} is rejected", exit_code=4)
        if key and plain(m["predicts"]) in [plain(k) for k in key]:
            raise BrainError("LEARNER_INPUT", f"{m['id']} predicts the correct answer, so this question cannot test it")
    return given


def active(c) -> list[dict]:
    """The open ideas about active skills, the most urgent first, each with the skill of its last answer and the time to ask."""
    out = []
    for r in c.execute("SELECT * FROM misconception ORDER BY created_at, misconception_id").fetchall():
        x = state(c, r["misconception_id"])
        skill = x.status in ACTIVE and c.execute("""SELECT o.competency_id, k.statement FROM misconception_occurrence o JOIN misconception m USING(misconception_id) JOIN attempt a USING(attempt_id)
                                                    JOIN competency k ON k.competency_id=o.competency_id WHERE k.active=1 AND (m.misconception_id=?1 OR m.root_hypothesis=?1) ORDER BY a.at DESC LIMIT 1""", (r["misconception_id"],)).fetchone()
        if skill:
            at = datetime.fromisoformat(x.since) + timedelta(days=x.needs == "check")
            out.append({"misconception_id": r["misconception_id"], "idea": r["statement"], "status": x.status, "needs": x.needs, "because": x.because, "due_at": at.strftime("%Y-%m-%dT%H:%M:%S.%fZ"), **dict(skill)})
    return sorted(out, key=lambda m: ACTIVE.index(m["status"]))


def listing(cfg: Config, only: str | None = None, everything: bool = False) -> dict:
    from . import records
    c = db.open_state(cfg.state)
    try:
        if only:
            records.find(c, "competency", only)
        out = []
        for r in c.execute("SELECT * FROM misconception WHERE ? OR status<>'rejected' ORDER BY created_at, misconception_id", (everything,)).fetchall():
            key, members, x = r["misconception_id"], _members(c, r["misconception_id"]), state(c, r["misconception_id"])
            seen = [dict(o) for o in c.execute(f"""SELECT o.misconception_id, a.attempt_id, a.item_id, o.competency_id, k.statement AS skill, i.prompt, a.response, a.final_outcome AS outcome, a.at
                                                   FROM misconception_occurrence o JOIN attempt_effective a USING(attempt_id) JOIN item i USING(item_id) JOIN competency k ON k.competency_id=o.competency_id
                                                   WHERE o.misconception_id IN ({_marks(key, *members)}) ORDER BY a.at, a.attempt_id""", (key, *members))]
            if not only or only in {o["competency_id"] for o in seen}:
                out.append({"misconception_id": key, "statement": r["statement"], "why_wrong": r["why_wrong"], "correction": r["correction"], "status": x.status, "because": x.because, "needs": x.needs,
                            "root": r["root_hypothesis"], "members": members, "seen": seen, "tested_by": _tests(c, key)})
        return {"contract": "MisconceptionList/1", "misconceptions": out}
    finally:
        c.close()
