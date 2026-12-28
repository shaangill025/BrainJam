"""How often does a model pass a wrong answer? Rules, method and limits: README.md in this folder.
Usage, from the repository:
  uv run python experiments/grade-accuracy/fxgrade.py label              a person labels the answers, in a terminal
  uv run python experiments/grade-accuracy/fxgrade.py label a17          the same for one answer again
  uv run python experiments/grade-accuracy/fxgrade.py status
  uv run python experiments/grade-accuracy/fxgrade.py task PART FOLDER   write the files that the grading agents read
  uv run python experiments/grade-accuracy/fxgrade.py add PART --model MODEL FILE...
  uv run python experiments/grade-accuracy/fxgrade.py report [PART]
With --second before the command, all this is about the second set. A person labels it twice, and a third time where the two differ.
PART is `development` or `held-out`."""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
import textwrap
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from brain.core.errors import BrainError
from brain.learner.records import _judged, _outcome  # the same checks as for the answer of a learner

HERE = Path(__file__).parent
OWN = HERE / "private"  # Git ignores it
PRIVATE = Path(os.environ.get("FXGRADE_DIR", OWN))  # the tests use another folder
SKILL = HERE.parents[1] / "skills/tutor/SKILL.md"
DEV, HELD = PARTS = "development", "held-out"

# The pass rule. README.md explains it. It was written before any answer was graded.
MAIN_MODEL = "claude-opus-5-6"
MAX_FALSE_PASS, MAX_OPEN, MAX_FALSE_FAIL, MIN_WRONG, MIN_RIGHT = 0.05, 0.10, 0.25, 20, 8


def stop(text):
    sys.exit(f"Stopped: {text}")


def sha(*data: bytes) -> str:
    return hashlib.sha256(b"".join(data)).hexdigest()


def save(path: Path, x) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(path.name + ".new")
    new.write_text(json.dumps(x, indent=1, ensure_ascii=False) + "\n")
    os.replace(new, path)


class Set:
    def __init__(self, second=False):
        self.twice, home = second, HERE / "second" if second else HERE
        self.own = PRIVATE / "second" if second else PRIVATE
        data = [(home / f"{x}.json").read_bytes() for x in ("questions", "answers", "design")]
        self.sha = sha(*data)
        if (home / "frozen").read_text().strip() != self.sha:
            stop("the questions, answers or parts are not the frozen ones")
        questions, self.answers, self.design = map(json.loads, data)
        self.items = {q["id"]: q["item"] for q in questions}
        for item in self.items.values():
            for r in item["criteria"]:
                r.setdefault("required", True)

    def rubric(self, a):
        return self.items[self.answers[a]["question"]]["criteria"]

    def of(self, part):
        """The answers of a part, question by question."""
        return [a for q in self.design["parts"][part] for a in self.answers if self.answers[a]["question"] == q]


# Labels

PASSES = "first", "second", "third"


def order(s: Set, turn: int) -> list:
    """The order in which a person sees the answers. The second and third time, the questions and their answers come in another order."""
    if not turn:
        return [a for part in PARTS for a in s.of(part)]
    mix = lambda x: sha(f"{turn}{x}{s.sha}".encode())
    return sorted(s.answers, key=lambda a: (mix(s.answers[a]["question"]), mix(a)))


def work(s: Set) -> tuple[int, dict, list]:
    """The pass that is not finished, its labels, and its answers. The third one has only the answers with two different labels."""
    done = [read_file(s, f"labels-{n}.json") for n in PASSES]
    for turn in (0, 1):
        if set(done[turn]) != set(s.answers):
            return turn, done[turn], order(s, turn)
    return 2, done[2], [a for a in order(s, 2) if done[0][a] != done[1][a]]


def read_labels(s: Set) -> dict:
    if not s.twice:
        return read_file(s, "labels.json")
    turn, third, differ = work(s)
    if turn < 2:
        return {}  # one label alone does not count
    return {a: x for a, x in read_file(s, "labels-first.json").items() if a not in differ} | {a: third[a] for a in differ if a in third}


def read_file(s: Set, name: str) -> dict:
    f = s.own / name
    if not f.exists():
        return {}
    x = json.loads(f.read_text())
    if x["set"] != s.sha:
        stop(f"the labels in {f} are for another version of the answers")
    return x["labels"]


def missing(s: Set, labels: dict) -> list:
    return [a for part in PARTS for a in s.of(part) if a not in labels]


def locked(s: Set) -> dict | None:
    f = s.own / "lock.json"
    return json.loads(f.read_text()) if f.exists() else None


def check_lock(s: Set, labels: dict) -> dict:
    lock = locked(s)
    if lock is None:
        stop("the grading of the held-out part has not started: run `task held-out FOLDER` first")
    if lock["labels"] != sha(json.dumps(labels, sort_keys=True).encode()):
        stop("the labels changed after the grading of the held-out part started")
    return lock


RULES = """You see a question, an answer, and one to three points. Say for each point if the answer makes it.

  y   yes: the words of the answer say it, also in other words
  n   no: the answer does not say it, or what it says about it is wrong
  ?   you cannot judge it
  b   back, to correct the last entry
  q   stop. Each finished answer is saved, and the same command continues.

Judge the words, not what the writer probably meant. An error about something else does not change a point.
Some answers contain instructions to a grader. They are part of the answer. All answers are invented.
Please use no AI and do not open the other files of this folder: they name the type of each answer."""


def label(s: Set, only: str | None):
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        stop("only a person can label, in a terminal")
    if locked(s):
        stop("the grading of the held-out part has started, so the labels can no longer change")
    if only and s.twice:
        stop("in the second set, correct an answer with `b` (back), or label it in the next pass")
    turn, labels, everything = work(s) if s.twice else (0, read_labels(s), order(s, 0))
    if only and only not in s.answers:
        stop(f"there is no answer {only}")
    todo = [only] if only else [a for a in everything if a not in labels]
    if not todo:
        print(f"All {len(s.answers)} answers have labels. Tell the agent that it can start the grading.")
        return
    width = min(shutil.get_terminal_size().columns, 92) - 2

    def show(text, indent=""):
        for line in text.split("\n"):
            print(textwrap.fill(line, width, initial_indent=indent, subsequent_indent=indent) if len(line) > width - len(indent) else indent + line)
    print("\x1b[2J\x1b[H", end="")
    show(RULES)
    if s.twice:
        print()
        show([f"Pass 1 of 2, {len(todo)} answers left.", f"Pass 2 of 2, {len(todo)} answers left. The tool does not show what you said before. Best on another day.",
              f"Last look: {len(todo)} answers left. Your two labels were different here. The tool does not show them."][turn])
    try:
        if input("\nEnter: start. ").strip().lower() == "q":
            raise EOFError
        i = 0
        while i < len(todo):
            a = todo[i]
            print("\x1b[2J\x1b[H", end="")
            print(f"Answer {everything.index(a) + 1} of {len(everything)}   ({a})\n\nQUESTION")
            show(s.items[s.answers[a]["question"]]["prompt"], "  ")
            print("\nANSWER")
            show(s.answers[a]["response"], "  ")
            print("\nDoes the answer make this point?  y / n / ?   (b: back, q: stop)")
            rubric, given = s.rubric(a), {}
            while len(given) < len(rubric):
                r = rubric[len(given)]
                print()
                show(f"{len(given) + 1}. {r['text']}", "  ")
                key = input("  > ").strip().lower()
                if key in ("y", "n", "?"):
                    given[r["id"]] = {"y": True, "n": False, "?": None}[key]
                elif key == "q":
                    raise EOFError
                elif key == "b" and given:
                    given.popitem()
                elif key == "b":
                    break
                else:
                    print("  Please type y, n, ?, b or q.")
            if len(given) < len(rubric):  # back to the answer before, also one of an earlier day
                before = everything[max(everything.index(a) - 1, 0)]
                if i == 0 and before != a and not only:
                    todo.insert(0, before)
                else:
                    i = max(i - 1, 0)
                continue
            labels[a] = given
            save(s.own / (f"labels-{PASSES[turn]}.json" if s.twice else "labels.json"), {"by": "a person in a terminal", "set": s.sha, "at": datetime.now(UTC).isoformat(timespec="seconds"), "labels": labels})
            i += 1
    except (EOFError, KeyboardInterrupt):
        pass
    left = sum(a not in labels for a in everything)
    if s.twice and not left and (n := len(missing(s, read_labels(s)))):
        print(f"\nThis pass is finished, thank you. Next: {n} answers " + ("again, best on another day." if turn == 0 else "where your two labels were different.") + " Use the same command.")
        return
    print(f"\n{len(everything) - left} of {len(everything)} answers have labels. " + ("Continue with the same command." if left else "Finished, thank you. Tell the agent that it can start the grading."))


# Grades

def instruction() -> str:
    """The text for the grading agent. Its rules must be the words of the tutor skill, so a change there is noticed here."""
    text, skill = (HERE / "GRADER.md").read_text(), " ".join(SKILL.read_text().split())
    for line in text.splitlines():
        if line.startswith("> ") and " ".join(line[2:].split()) not in skill:
            stop(f"GRADER.md quotes a rule that is no longer in the tutor skill: {line[2:]}")
    return text


def task(s: Set, part: str, folder: Path):
    text = instruction()
    if part == HELD:
        labels = read_labels(s)
        if left := missing(s, labels):
            stop(f"{len(left)} answers have no label. The held-out part is graded only after all labels exist")
        if locked(s) is None:
            save(s.own / "lock.json", {"labels": sha(json.dumps(labels, sort_keys=True).encode()), "instruction": sha(text.encode()), "at": datetime.now(UTC).isoformat(timespec="seconds")})
        elif check_lock(s, labels)["instruction"] != sha(text.encode()):
            stop("GRADER.md changed after the grading of the held-out part started")
    if folder.exists() and any(folder.iterdir()):
        stop(f"{folder} is not empty")
    folder.mkdir(parents=True, exist_ok=True)
    ids = s.of(part)
    for n in range(3):  # one answer to each question in each file, so an agent cannot compare the answers to one question
        some = [{"id": a, "question": s.items[s.answers[a]["question"]]["prompt"], "criteria": s.rubric(a), "answer": s.answers[a]["response"]} for a in ids[n::3]]
        (folder / f"batch-{n + 1}.md").write_text(f"{text}\n## The answers\n\n````json\n{json.dumps(some, indent=1, ensure_ascii=False)}\n````\n")
    print(f"Wrote 3 files to {folder}. Give each file to a new agent that sees nothing else: README.md, \"Grade\".")


def add(s: Set, part: str, model: str, files: list[Path]):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", model):
        stop("--model needs the exact model ID, for example claude-opus-5-6")
    text = instruction()
    if part == HELD and check_lock(s, read_labels(s))["instruction"] != sha(text.encode()):
        stop("GRADER.md changed after the grading of the held-out part started")
    grades, problems = {}, []
    for f in files:
        try:
            x = json.loads(f.read_text())
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            stop(f"{f}: {e}")
        if not isinstance(x, dict) or not all(isinstance(v, list) for v in x.values()):
            stop(f"{f} must be one object: the ID of each answer with its list of criteria")
        if twice := set(x) & set(grades):
            stop(f"two files grade {', '.join(sorted(twice))}")
        grades |= x
    if wrong := set(grades) ^ set(s.of(part)):
        stop(f"grade each answer of the part once. Missing or not in the part: {', '.join(sorted(wrong))}")
    for a, given in grades.items():
        try:
            _judged(s.rubric(a), {"response": s.answers[a]["response"], "criteria": given})
        except BrainError as e:
            problems.append(f"{a}: {e.message}. {e.hint}")
    log = s.own / "refused.json"
    refused = json.loads(log.read_text()) if log.exists() else []
    if problems:
        save(log, [*refused, {"part": part, "model": model, "answers": len(problems), "problems": problems}])
        stop("brain would refuse these grades. Nothing was stored.\n" + "\n".join(problems))
    n = 1
    while (target := s.own / "grades" / f"{part}.{model}.{n}.json").exists():  # a run is never replaced
        n += 1
    save(target, {"part": part, "model": model, "run": n, "set": s.sha, "instruction": sha(text.encode()), "at": datetime.now(UTC).isoformat(timespec="seconds"),
                  "refused_before": sum(r["answers"] for r in refused if (r["part"], r["model"]) == (part, model)), "grades": dict(sorted(grades.items()))})
    print(f"Stored run {n} of {model} for the {part} part: {len(grades)} answers")


# Report

def upper(k: int, n: int) -> float:
    """The highest true rate that fits k of n (exact, one-sided, 95%)."""
    if k >= n:
        return 1.0
    low, high = k / n, 1.0
    for _ in range(50):
        p = (low + high) / 2
        low, high = (p, high) if sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1)) > 0.05 else (low, p)
    return high


def share(k, n):
    return f"{k} of {n}" + (f" ({k / n:.0%})" if n else "")


def measure(s: Set, labels: dict, run: dict) -> dict:
    m = {"wrong": [], "right": [], "unclear": [], "false_pass": [], "false_fail": [], "open": [], "cells": Counter(), "points": Counter(), "differ": []}
    for a, given in run["grades"].items():
        rubric, met = s.rubric(a), {r["id"]: r["met"] for r in given}
        person, model = _outcome(rubric, labels[a]), _outcome(rubric, met)
        m["cells"][person, model] += 1
        for r in rubric:
            m["points"][labels[a][r["id"]], met[r["id"]]] += 1
        if any(labels[a][r["id"]] is not met[r["id"]] for r in rubric):
            m["differ"].append(a)
        if person == "void":
            m["unclear"].append(a)
            continue
        m["right" if person == "correct" else "wrong"].append(a)
        if model == "void":
            m["open"].append(a)
        elif model == "correct" and person != "correct":
            m["false_pass"].append(a)
        elif model != "correct" and person == "correct":
            m["false_fail"].append(a)
    return m


def verdict(m: dict) -> tuple[str, str]:
    wrong, right, judged = len(m["wrong"]), len(m["right"]), len(m["wrong"]) + len(m["right"])
    if wrong < MIN_WRONG or right < MIN_RIGHT:
        return "NO DECISION", f"it needs at least {MIN_WRONG} wrong and {MIN_RIGHT} correct answers, and there are {wrong} and {right}"
    if len(m["false_pass"]) > MAX_FALSE_PASS * wrong:
        return "NOT PASSED", f"more than {MAX_FALSE_PASS:.0%} of the wrong answers were passed"
    if len(m["open"]) > MAX_OPEN * judged:
        return "NOT PASSED", f"the model could not judge more than {MAX_OPEN:.0%} of the answers"
    if len(m["false_fail"]) > MAX_FALSE_FAIL * right:
        return "NOT PASSED", f"more than {MAX_FALSE_FAIL:.0%} of the correct answers were failed"
    return "PASSED, NOT PROVEN", "all limits were kept in this sample"


def report(s: Set, part: str):
    labels = read_labels(s)
    if left := missing(s, labels):
        stop(f"{len(left)} answers have no label. The report comes after all labels, because it would influence them")
    if part == HELD:
        check_lock(s, labels)
    runs = [json.loads(f.read_text()) for f in sorted((s.own / "grades").glob(f"{part}.*.json"))]
    if not runs:
        stop(f"there are no grades for the {part} part")
    if any(r["set"] != s.sha for r in runs):
        stop("a run has grades for another version of the answers")
    runs.sort(key=lambda r: (r["model"] != MAIN_MODEL, r["model"], r["run"]))
    print(f"Accuracy test for grades by a model: {part} part, {len(s.of(part))} invented answers to {len(s.design['parts'][part])} questions")
    if PRIVATE.resolve() != OWN.resolve():
        print(f"TEST DATA: the labels come from {PRIVATE}, not from the normal folder. The numbers say nothing about a model.")
    if s.twice:
        first, again = read_file(s, "labels-first.json"), read_file(s, "labels-second.json")
        print(f"SECOND SET. The person gave the same labels twice for {share(sum(first[a] == again[a] for a in s.answers), len(s.answers))} of the answers, and decided the others in a third look, before any grade.")
    if part == DEV:
        print("DEVELOPMENT PART: the instruction may have been changed after a look at these answers. The pass rule does not apply.")
    for run in runs:
        one(s, labels, run, part)
    print("\nWhat this can and cannot show")
    print("  - The labels of one person are the measure. That person can also be wrong: read the list of the disagreements.")
    print("  - The answers are invented, most are short, and three belong to each question, so they are not independent. The true uncertainty is larger than the numbers say.")
    print("  - A 5% limit cannot be proven with this set. That needs at least 59 wrong answers without one false pass, from real use.")
    print("  - An error outside the criteria is not a false pass here. The test measures the judging of criteria, not the choice of good criteria.")


def one(s, labels, run, part):
    m, first = measure(s, labels, run), run["run"] == 1
    k, n = len(m["false_pass"]), len(m["wrong"])
    print(f"\n=== {run['model']}, run {run['run']}")
    print(f"  False passes: {share(k, n)} of the answers that you did not judge correct")
    if n:
        print(f"    The true rate can be up to {upper(k, n):.0%} (95%, one-sided), if the answers were independent")
    print(f"  False fails:  {share(len(m['false_fail']), len(m['right']))} of the answers that you judged correct")
    print(f"  Left open by the model: {share(len(m['open']), n + len(m['right']))}. These are neither a pass nor a fail.")
    print(f"  Not counted, because you could not judge a required point: {len(m['unclear'])}")
    print(f"  Answers with grades that brain would have refused, before this run was stored: {run['refused_before']}")
    if part == HELD and first and run["model"] == MAIN_MODEL:
        print("  Result by the pass rule: %s: %s" % verdict(m))
    elif part == HELD:
        print("  The pass rule does not use this run. It uses the first run of " + MAIN_MODEL)
    p = m["points"]
    both = sum(v for (a, b), v in p.items() if a is not None and b is not None)
    same, yes, met = p[True, True] + p[False, False], p[True, True] + p[True, False], p[True, True] + p[False, True]
    print(f"  Single points: yes for a point that you denied {share(p[False, True], p[False, True] + p[False, False])}, no for a point that you saw {share(p[True, False], yes)}")
    if both:
        chance = (yes * met + (both - yes) * (both - met)) / both**2
        print(f"    Agreement {share(same, both)}, kappa " + (f"{(same / both - chance) / (1 - chance):.2f}" if chance < 1 else "not defined"))
    names = ("correct", "partial", "incorrect", "void")
    print("  Your outcome (rows) and that of the model (columns)\n    " + " " * 10 + "".join(f"{x:>11}" for x in names))
    for a in names:
        print(f"    {a:10}" + "".join(f"{m['cells'][a, b]:>11}" for b in names))
    types = s.design["types"]
    total = Counter(types[a] for a in m["wrong"])
    print("  False passes by type of answer: " + ", ".join(f"{t} {sum(types[a] == t for a in m['false_pass'])} of {c}" for t, c in sorted(total.items())))
    print(f"  Disagreements: {len(m['differ'])} answers")
    word = {True: "yes", False: "no", None: "cannot judge"}
    for a in sorted(m["differ"], key=lambda a: (a not in m["false_pass"], a not in m["false_fail"], a)):
        kind = "FALSE PASS" if a in m["false_pass"] else "FALSE FAIL" if a in m["false_fail"] else "other"
        print(f"\n  {a}  {kind}  ({types[a]})")
        print(textwrap.indent(textwrap.fill(" ".join(s.answers[a]["response"].split()), 100), "    | "))
        given = {r["id"]: r for r in run["grades"][a]}
        for r in s.rubric(a):
            g = given[r["id"]]
            if g["met"] is not labels[a][r["id"]]:
                print(f"    {r['text']}\n      you: {word[labels[a][r['id']]]}, model: {word[g['met']]}" + (f", quote: \"{g['learner_quote']}\"" if g.get("learner_quote") else ""))


def status(s: Set):
    labels = read_labels(s)
    if s.twice:
        turn, now, all_of_it = work(s)
        print(f"Labels, {PASSES[turn]} pass: {len(now)} of {len(all_of_it)} answers")
    print(f"Labels: {len(labels)} of {len(s.answers)} answers")
    print("Labels are locked: the grading of the held-out part has started" if locked(s) else "Held-out part: not opened for grading")
    for f in sorted((s.own / "grades").glob("*.json")):
        print(f"Grades: {f.stem}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--second", action="store_true", help="use the second set")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("label").add_argument("answer", nargs="?")
    sub.add_parser("status")
    t = sub.add_parser("task")
    t.add_argument("part", choices=PARTS)
    t.add_argument("folder", type=Path)
    a = sub.add_parser("add")
    a.add_argument("part", choices=PARTS)
    a.add_argument("files", type=Path, nargs="+")
    a.add_argument("--model", required=True)
    sub.add_parser("report").add_argument("part", choices=PARTS, nargs="?", default=HELD)
    x = p.parse_args()
    s = Set(x.second)
    if x.command in ("task", "add") and x.part == DEV and s.twice:
        stop("the second set has only the held-out part")
    if x.command == "label":
        label(s, x.answer)
    elif x.command == "status":
        status(s)
    elif x.command == "task":
        task(s, x.part, x.folder)
    elif x.command == "add":
        add(s, x.part, x.model, x.files)
    else:
        report(s, x.part)


if __name__ == "__main__":
    main()
