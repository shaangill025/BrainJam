"""Mastery policy p1 (docs/13 section 4). One pure function: recorded answers in, level and reasons out. It reads no clock and no database.
The levels are a defensible default. They are not validated."""
from dataclasses import dataclass
from datetime import datetime

VERSION = "p1"
PRODUCTION = {"derive", "apply", "debug", "design"}
TEACHING = {"study", "socratic", "onboard", "relearn"}  # session modes in which the learner is taught
GUESS = 25  # percent of confidence or less
DAY, WEEK, NIGHT = 24, 168, 8  # hours. Two dates count as two days only with NIGHT between the answers, so midnight in UTC is not a new day.


@dataclass(frozen=True)
class Level:
    level: int | None  # None: not assessed
    because: list[str]
    missing: list[str]  # what the next level needs
    delayed: bool  # an independent success at least a day after teaching, and since the last recheck


def assess(answers: list[dict], taught: list[tuple[str, str | None]], changes: list[tuple[str, str | None, str]]) -> Level:
    """`answers`: rows of attempt_effective with form and mode, oldest first, without void ones. `taught`: (time, session). `changes`: (opened, closed, status) of each recheck after a source change."""
    if not answers:
        return Level(None, ["no valid answer yet"], ["one answer"], False)
    logged = {session for _, session in taught}

    def unrecorded(a):
        return a["mode"] in TEACHING and a["session_id"] not in logged

    def gap(a) -> float:
        """Hours since teaching. An answer in a teaching session without a record of the teaching counts as taught at that moment, also itself."""
        before = [t for t, _ in taught if t <= a["at"]] + [b["at"] for b in answers if unrecorded(b) and b["at"] <= a["at"]]
        return hours(max(before), a["at"]) if before else float("inf")

    correct = [a for a in answers if a["final_outcome"] == "correct"]
    alone = [a for a in correct if a["assistance"] == "independent" and a["assistance_basis"] == "observed" and a["form"] != "mcq"]
    delayed = any(gap(a) >= DAY for a in alone)
    rechecked = max((end for _, end, state in changes if state == "satisfied"), default="")
    lasting = any(gap(a) >= DAY for a in alone if a["at"] >= rechecked)  # the check just after relearning is weak evidence
    if not correct and not any(a["final_outcome"] == "partial" for a in answers):
        return Level(0, [f"{_count(len(answers), 'answer')}, none correct"], ["one correct or partly correct answer"], False)
    if not any(a["form"] != "mcq" and a["assistance"] != "ai_produced" for a in correct):
        kinds = {"a partly correct answer": any(a["final_outcome"] == "partial" for a in answers), "multiple choice": any(a["form"] == "mcq" for a in correct),
                 "work of an AI": any(a["assistance"] == "ai_produced" for a in correct)}
        return Level(1, [f"only {' and '.join(k for k, seen in kinds.items() if seen)}"], ["a correct answer in your own words"], False)
    if not alone and not any(a["form"] in PRODUCTION and a["assistance"] in ("independent", "open_book", "hinted") for a in correct):
        return Level(2, ["a correct answer with guidance"], ["a practical task with at most hints, or a correct answer without help"], False)

    days = len({a["at"][:10] for a in alone})
    shown = [f"{_count(len(alone), 'correct answer')} without help, on {_count(days, 'day')}" if alone else "a practical task with help, or an answer that brain did not observe"]
    four = _open({"correct answers without help to two different questions on two days": any(two_days(a, b) and a["item_id"] != b["item_id"] for a in alone for b in alone),
                  "a correct answer without help at least 24 hours after teaching": delayed,
                  "a practical task without help that a key or you confirmed": any(a["form"] in PRODUCTION and a["objective_grade"] for a in alone)})
    five = _open({"teaching it to someone without help": any(a["form"] == "teach" for a in alone),
                  "a transfer task without help": any(a["form"] == "transfer" for a in alone),
                  "one of these at least 7 days after teaching": any(gap(a) >= WEEK for a in alone if a["form"] in ("teach", "transfer"))})
    level = 3 if four else 4 if five else 5
    if level > 3 and (wrong := _limit(answers, alone, changes)):
        return Level(3, [*shown, f"a wrong answer without help on {wrong['at'][:10]} limits the level to 3"], ["a correct practical task without help"], lasting)
    return Level(level, shown, four or five, lasting)


def _limit(answers, alone, changes) -> dict | None:
    """The independent error that still counts. Only a practical task without help removes it."""
    wrong = None
    for a in answers:
        old_rule = a["purpose"] == "reassessment" and any(start <= a["at"] <= (end or a["at"]) for start, end, _ in changes)  # the rule changed; the skill was not lost
        if a["assistance"] == "independent" and a["final_outcome"] == "incorrect" and a["final_error_kind"] != "slip" and not old_rule:
            wrong = a
        elif a in alone and a["form"] in PRODUCTION:
            wrong = None
    return wrong


def hours(start: str, end: str) -> float:
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 3600


def two_days(a: dict, b: dict) -> bool:
    return a["at"][:10] != b["at"][:10] and abs(hours(a["at"], b["at"])) >= NIGHT


def _open(rules: dict[str, bool]) -> list[str]:
    return [text for text, met in rules.items() if not met]


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"
