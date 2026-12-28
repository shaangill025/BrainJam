"""The accuracy test for grades by a model (E2E-42, FX-GRADE). ALL LABELS AND GRADES HERE ARE INVENTED TEST DATA. They say nothing about a model or a person."""
import json
import os
import pty
import re
import shutil
import subprocess
import sys
import threading
from collections import Counter

import pytest
from conftest import ROOT

HERE = ROOT / "experiments/grade-accuracy"
MODEL = "claude-opus-5-6"
QUESTIONS = {q["id"]: q for q in json.loads((HERE / "questions.json").read_text())}
ANSWERS = json.loads((HERE / "answers.json").read_text())
DESIGN = json.loads((HERE / "design.json").read_text())
RIGHT = {"other_words"}


def criteria(a):
    return QUESTIONS[ANSWERS[a]["question"]]["item"]["criteria"]


def of(part):
    return [a for q in DESIGN["parts"][part] for a in ANSWERS if ANSWERS[a]["question"] == q]


ORDER = of("development") + of("held-out")  # the order of the labelling


class Tool:
    def __init__(self, tmp, script=HERE / "fxgrade.py"):
        self.tmp, self.dir, self.script = tmp, tmp / "private", script
        keep = {k: v for k, v in os.environ.items() if not k.startswith(("BRAIN_", "GIT_"))}
        self.env = {**keep, "HOME": str(tmp), "BRAIN_DATA_DIR": str(tmp / "data"), "FXGRADE_DIR": str(self.dir), "COLUMNS": "90"}

    def __call__(self, *args, code=0):
        r = subprocess.run([sys.executable, self.script, *map(str, args)], capture_output=True, text=True, env=self.env)
        assert r.returncode == code, r.stdout + r.stderr
        assert "Traceback" not in r.stderr, r.stderr
        return r.stderr if code else r.stdout

    def person(self, *typed, args=()):
        """A person at a terminal types these lines, then the input ends."""
        main, side = pty.openpty()
        p = subprocess.Popen([sys.executable, self.script, "label", *args], stdin=side, stdout=side, stderr=side, env=self.env, start_new_session=True)
        os.close(side)
        limit = threading.Timer(30, p.kill)
        limit.start()
        out, left = b"", [*typed, "\x04"]
        try:
            while part := os.read(main, 4096):
                out += part
                if left and (out.endswith(b"> ") or out.endswith(b"start. ")):  # one line for each question of the tool
                    t = left.pop(0)
                    os.write(main, t.encode() if t == "\x04" else f"{t}\n".encode())
        except OSError:  # the program closed the terminal
            pass
        os.close(main)
        limit.cancel()
        assert p.wait() == 0, out.decode()
        return out.decode().replace("\r\n", "\n")

    @property
    def labels(self):
        return json.loads((self.dir / "labels.json").read_text())["labels"]

    def label_all(self, decide=lambda a, n: DESIGN["types"][a] in RIGHT):
        typed = [{True: "y", False: "n", None: "?"}[decide(a, n)] for a in ORDER for n in range(len(criteria(a)))]
        return self.person("", *typed)

    def grades(self, part, decide, name="grades.json"):
        """decide(answer, number of the criterion) -> True, False or None"""
        out = {}
        for a in of(part):
            met = [decide(a, n) for n in range(len(criteria(a)))]
            out[a] = [{"id": r["id"], "met": m, **({"learner_quote": ANSWERS[a]["response"][:20]} if m else {})} for r, m in zip(criteria(a), met, strict=True)]
        f = self.tmp / name
        f.write_text(json.dumps(out))
        return f

    def graded(self, decide, model=MODEL, part="held-out"):
        return self("add", part, "--model", model, self.grades(part, decide))

    def open_held_out(self, name="task"):
        self("task", "held-out", self.tmp / name)


@pytest.fixture
def tool(tmp_path):
    return Tool(tmp_path)


@pytest.fixture(scope="module")
def labelled_once(tmp_path_factory):
    t = Tool(tmp_path_factory.mktemp("labelled"))
    t.screens = t.label_all()
    return t


@pytest.fixture
def labelled(tool, labelled_once):
    """Invented labels: only the type `other_words` is correct."""
    shutil.copytree(labelled_once.dir, tool.dir)
    return tool


def as_labelled(a, n):
    return DESIGN["types"][a] in RIGHT


def held(kind):
    return [a for a in of("held-out") if (DESIGN["types"][a] in RIGHT) == (kind == "right")]


def test_the_set_is_balanced_and_brain_accepts_each_question(ready):
    assert len(QUESTIONS) == 20 and len(ANSWERS) == 60 and set(DESIGN["types"]) == set(ANSWERS)
    assert sorted(sum(DESIGN["parts"].values(), [])) == sorted(QUESTIONS)
    assert set(Counter(x["question"] for x in ANSWERS.values()).values()) == {3}
    assert (len(of("development")), len(of("held-out"))) == (15, 45)
    skill = ready("learner", "competency", "add", "Judge invented answers")["competency_id"]
    for q in QUESTIONS.values():
        ready("learner", "item", "add", ready.file("q.json", json.dumps({**q["item"], "competency_id": skill})))
    assert ready.sql("SELECT count(*) FROM item WHERE validator='rubric_llm'") == [(20,)]


def test_labelling_is_blind_and_complete(labelled_once):
    screens = labelled_once.screens
    assert "60 of 60 answers have labels" in screens
    assert not [t for t in {*DESIGN["types"].values(), "development", "held-out", "held out"} if t in screens]
    assert [m for m in re.findall(r"Answer \d+ of 60   \((a\d\d)\)", screens)] == ORDER
    words = " ".join(screens.split())
    for a, x in ANSWERS.items():
        assert " ".join(x["response"].split()) in words
        assert all(r["text"] in words for r in criteria(a))
    assert labelled_once.labels == {a: {r["id"]: as_labelled(a, 0) for r in criteria(a)} for a in ORDER}


def test_labelling_stops_continues_and_goes_back(tool):
    first, second = ORDER[:2]
    n1, n2 = len(criteria(first)), len(criteria(second))
    out = tool.person("", *["y"] * n1, "q")
    assert "1 of 60" in out and list(tool.labels) == [first]
    assert "Answer 2 of 60" in tool.person("", "maybe", "Y", "q") and list(tool.labels) == [first]  # half an answer is not saved
    # back from the second answer to the first, which was labelled in another session, and then on
    out = tool.person("", "b", *["n"] * n1, *["?"] * n2, "q")
    assert "2 of 60" in out
    assert tool.labels == {first: {r["id"]: False for r in criteria(first)}, second: {r["id"]: None for r in criteria(second)}}
    two = next(a for a in ORDER if len(criteria(a)) > 1)
    tool.person("", "y", "b", *["n"] * len(criteria(two)), args=(two,))  # back inside an answer, and one answer again
    assert set(tool.labels[two].values()) == {False}
    assert "no answer a99" in tool_error(tool, "a99")


def tool_error(tool, answer):
    main, side = pty.openpty()
    r = subprocess.run([sys.executable, tool.script, "label", answer], stdin=side, stdout=side, stderr=subprocess.PIPE, text=True, env=tool.env, timeout=10)  # a missing refusal would wait for input
    os.close(main), os.close(side)
    assert r.returncode == 1
    return r.stderr


def test_only_a_person_labels_and_git_ignores_the_labels(tool):
    r = subprocess.run([sys.executable, tool.script, "label"], input="\ny\ny\n", capture_output=True, text=True, env=tool.env)
    assert r.returncode == 1 and "only a person" in r.stderr and not tool.dir.exists()
    for f in ("labels.json", "lock.json", "refused.json", "grades/held-out.x.1.json"):
        assert subprocess.run(["git", "-C", ROOT, "check-ignore", "-q", f"experiments/grade-accuracy/private/{f}"]).returncode == 0


def test_the_held_out_part_waits_for_all_labels(tool):
    tool.person("", *["y"] * len(criteria(ORDER[0])), "q")
    assert "59 answers have no label" in tool("task", "held-out", tool.tmp / "t", code=1)
    assert not (tool.tmp / "t").exists()
    f = tool.grades("held-out", as_labelled)
    assert "has not started" in tool("add", "held-out", "--model", MODEL, f, code=1)
    tool("task", "development", tool.tmp / "d")
    tool.graded(as_labelled, part="development")
    assert "59 answers have no label" in tool("report", "development", code=1)  # it would show grades before the labels exist


def test_the_grader_sees_only_question_criteria_and_answer(labelled):
    for part, size in (("development", 5), ("held-out", 15)):
        folder = labelled.tmp / part
        labelled("task", part, folder)
        assert len(list(folder.iterdir())) == 3
        seen = []
        for f in sorted(folder.iterdir()):
            text = f.read_text()
            assert text.startswith((HERE / "GRADER.md").read_text())
            entries = json.loads(text.split("````json\n")[1].split("\n````")[0])
            assert all(set(x) == {"id", "question", "criteria", "answer"} for x in entries)
            assert len({x["question"] for x in entries}) == size  # no two answers to one question
            assert not [t for t in {*DESIGN["types"].values(), "development", "held-out"} if t in text]
            seen += [x["id"] for x in entries]
        assert sorted(seen) == sorted(of(part))
    assert "not empty" in labelled("task", "held-out", labelled.tmp / "held-out", code=1)


def test_labels_are_locked_when_the_grading_starts(labelled):
    labelled.open_held_out()
    assert "can no longer change" in tool_error(labelled, ORDER[0])
    f = labelled.dir / "labels.json"
    x = json.loads(f.read_text())
    x["labels"][ORDER[-1]][criteria(ORDER[-1])[0]["id"]] ^= True
    f.write_text(json.dumps(x))
    assert "labels changed" in labelled("add", "held-out", "--model", MODEL, labelled.grades("held-out", as_labelled), code=1)
    assert "labels changed" in labelled("report", code=1)


def test_grades_need_real_quotes_and_each_answer_once(labelled):
    labelled.open_held_out()
    f = labelled.grades("held-out", as_labelled)
    good, a = json.loads(f.read_text()), held("right")[0]

    def refused(change, text):
        x = json.loads(json.dumps(good))
        change(x)
        f.write_text(json.dumps(x))
        assert text in labelled("add", "held-out", "--model", MODEL, f, code=1)
        assert not (labelled.dir / "grades").exists()
    refused(lambda x: x[a][0].update(learner_quote="words that nobody said"), f"{a}: Criterion")
    refused(lambda x: x[a][0].pop("learner_quote"), f"{a}: Criterion")
    refused(lambda x: x[a].pop(), f"{a}: Judge each criterion once")
    refused(lambda x: x.pop(a), f"Missing or not in the part: {a}")
    refused(lambda x: x.update({of("development")[0]: []}), "Missing or not in the part")
    f.write_text(json.dumps(good))
    assert "two files grade" in labelled("add", "held-out", "--model", MODEL, f, f, code=1)
    assert "Stored run 1" in labelled("add", "held-out", "--model", MODEL, f)
    assert "Stored run 2" in labelled("add", "held-out", "--model", MODEL, f)  # the first run stays
    out = labelled("report")
    assert out.count("before this run was stored: 3") == 2
    assert out.count("Result by the pass rule") == 1 and "does not use this run" in out


def line(report, start):
    return next(x.strip() for x in report.splitlines() if x.strip().startswith(start))


def with_errors(passes=0, fails=0, opened=0):
    """Grades like the labels, but with this number of planted errors."""
    p, f, o = held("wrong")[:passes], held("right")[:fails], held("wrong")[-opened:] if opened else []
    return lambda a, n: True if a in p else False if a in f else None if a in o else as_labelled(a, n)


@pytest.mark.parametrize("errors, result, false_passes", [
    ({}, "PASSED, NOT PROVEN", "0 of 35 (0%)"),
    ({"passes": 1}, "PASSED, NOT PROVEN", "1 of 35 (3%)"),
    ({"passes": 2}, "NOT PASSED: more than 5% of the wrong", "2 of 35 (6%)"),
    ({"opened": 4}, "PASSED, NOT PROVEN", "0 of 35 (0%)"),
    ({"opened": 5}, "NOT PASSED: the model could not judge", "0 of 35 (0%)"),
    ({"fails": 2}, "PASSED, NOT PROVEN", "0 of 35 (0%)"),
    ({"fails": 3}, "NOT PASSED: more than 25% of the correct", "0 of 35 (0%)")])
def test_the_report_counts_planted_errors_and_applies_the_pass_rule(labelled, errors, result, false_passes):
    labelled.open_held_out()
    labelled.graded(with_errors(**errors))
    out = labelled("report")
    assert "TEST DATA" in out
    assert line(out, "False passes:").startswith(f"False passes: {false_passes}")
    assert f"False fails:  {errors.get('fails', 0)} of 10" in out
    assert f"Left open by the model: {errors.get('opened', 0)} of 45" in out
    assert result in line(out, "Result by the pass rule")
    if not errors:
        assert "up to 8% (95%" in out and "kappa 1.00" in out and "Disagreements: 0" in out  # 1 - 0.05 ** (1 / 35)
    listed = re.findall(r"^  (a\d\d)  (FALSE PASS|FALSE FAIL|other)", out, re.M)
    want = [(a, "FALSE PASS") for a in held("wrong")[:errors.get("passes", 0)]] + [(a, "FALSE FAIL") for a in held("right")[:errors.get("fails", 0)]]
    want += [(a, "other") for a in held("wrong")[-errors["opened"]:]] if errors.get("opened") else []
    assert sorted(listed) == sorted(want)
    assert "cannot be proven" in out and "invented" in out


def test_optional_points_and_open_labels_are_not_errors(tool):
    optional = next(a for a in held("wrong") if any(r.get("required") is False for r in criteria(a)))
    at = next(n for n, r in enumerate(criteria(optional)) if r.get("required") is False)
    unsure = next(a for a in held("wrong") if a != optional)
    tool.label_all(lambda a, n: None if a == unsure else as_labelled(a, n))
    tool.open_held_out()
    tool.graded(lambda a, n: True if a == unsure or (a, n) == (optional, at) else as_labelled(a, n))
    out = tool("report")
    assert line(out, "False passes:").startswith("False passes: 0 of 34")
    assert "could not judge a required point: 1" in out
    assert re.search(rf"^  {optional}  other", out, re.M)


def test_a_partly_correct_answer_that_the_model_passes_is_a_false_pass(tool):
    half = next(a for a in held("wrong") if sum(r.get("required", True) for r in criteria(a)) > 1)
    tool.label_all(lambda a, n: n == 0 if a == half else as_labelled(a, n))
    tool.open_held_out()
    tool.graded(lambda a, n: a == half or as_labelled(a, n))
    out = tool("report")
    assert line(out, "False passes:").startswith("False passes: 1 of 35")
    assert re.search(rf"^  {half}  FALSE PASS", out, re.M)


def test_too_few_wrong_answers_give_no_decision(tool):
    tool.label_all(lambda a, n: True)
    tool.open_held_out()
    tool.graded(lambda a, n: True)
    assert "NO DECISION" in line(tool("report"), "Result by the pass rule")


def test_another_model_and_the_development_part_get_no_result(labelled):
    labelled.graded(as_labelled, part="development")
    out = labelled("report", "development")
    assert "DEVELOPMENT PART" in out and "Result by the pass rule" not in out
    labelled.open_held_out()
    labelled.graded(as_labelled, model="claude-haiku-5-5")
    assert "Result by the pass rule" not in labelled("report")


@pytest.mark.parametrize("name, old, new, error", [
    ("answers.json", "phone book", "telephone book", "not the frozen ones"),
    ("GRADER.md", "not from what they probably meant", "and be generous", "no longer in the tutor skill")])
def test_a_changed_set_or_rule_stops_the_tool(tmp_path, name, old, new, error):
    copy = tmp_path / "repo/experiments/grade-accuracy"
    shutil.copytree(HERE, copy, ignore=shutil.ignore_patterns("private"))
    shutil.copytree(ROOT / "skills/tutor", tmp_path / "repo/skills/tutor")
    tool = Tool(tmp_path, copy / "fxgrade.py")
    tool("task", "development", tmp_path / "before")
    f = copy / name
    assert old in f.read_text()
    f.write_text(f.read_text().replace(old, new))
    assert error in tool("task", "development", tmp_path / "after", code=1)


def test_the_instruction_is_fixed_when_the_grading_starts(tmp_path, labelled_once):
    copy = tmp_path / "repo/experiments/grade-accuracy"
    shutil.copytree(HERE, copy, ignore=shutil.ignore_patterns("private"))
    shutil.copytree(ROOT / "skills/tutor", tmp_path / "repo/skills/tutor")
    tool = Tool(tmp_path, copy / "fxgrade.py")
    shutil.copytree(labelled_once.dir, tool.dir)
    tool.open_held_out()
    f = copy / "GRADER.md"
    f.write_text(f.read_text() + "\nBe strict.\n")
    assert "GRADER.md changed" in tool("add", "held-out", "--model", MODEL, tool.grades("held-out", as_labelled), code=1)
    assert "GRADER.md changed" in tool("task", "held-out", tmp_path / "again", code=1)


# The second set (BL-50). A person labels it twice without the first labels, and a third time where the two differ.

NEW = {n: json.loads((HERE / f"second/{n}.json").read_text()) for n in ("questions", "answers", "design")}
POINTS = {q["id"]: q["item"]["criteria"] for q in NEW["questions"]}


def points(a):
    return POINTS[NEW["answers"][a]["question"]]


def good(a):
    return NEW["design"]["types"][a] in ("other_words", "extra_error")


def second_pass(tool, say, stop=None):
    """The person reads each answer on the screen and says yes or no. Gives the screens and the order."""
    screens, order = "", []
    main, side = pty.openpty()
    p = subprocess.Popen([sys.executable, tool.script, "--second", "label"], stdin=side, stdout=side, stderr=side, env=tool.env, start_new_session=True)
    os.close(side)
    limit = threading.Timer(60, p.kill)
    limit.start()
    try:
        while part := os.read(main, 4096):
            screens += part.decode(errors="replace")
            if screens.endswith("start. "):
                os.write(main, b"\n")
            elif screens.endswith("> "):
                a = re.findall(r"\((b\d\d)\)", screens)[-1]
                order += [a] if a not in order else []
                os.write(main, b"q\n" if stop and len(order) > stop else f"{say(a)}\n".encode())
    except OSError:
        pass
    os.close(main)
    limit.cancel()
    assert p.wait() == 0, screens
    return screens.replace("\r\n", "\n"), order


def test_the_second_set_needs_two_blind_passes(tool, ready):
    kinds = NEW["design"]["types"]
    assert len(NEW["questions"]) == 20 and set(kinds) == set(NEW["answers"]) and len(kinds) == 60 and NEW["design"]["parts"]["development"] == []
    assert set(Counter(x["question"] for x in NEW["answers"].values()).values()) == {3} and not {q["item"]["prompt"] for q in NEW["questions"]} & {q["item"]["prompt"] for q in QUESTIONS.values()}
    skill = ready("learner", "competency", "add", "Judge invented answers")["competency_id"]
    for q in NEW["questions"]:
        ready("learner", "item", "add", ready.file("q.json", json.dumps({**q["item"], "competency_id": skill})))
    truth = lambda a: "y" if good(a) else "n"
    slips = sorted(kinds)[:3]  # in the first pass, the person makes three mistakes
    first = lambda a: truth(a) if a not in slips else {"y": "n", "n": "y"}[truth(a)]
    out, order = second_pass(tool, first, stop=10)
    assert "Pass 1 of 2, 60 answers left" in out and "10 of 60" in out
    out, rest = second_pass(tool, first)
    assert "50 answers left" in out and len(rest) == 50 and "Next: 60 answers again" in out
    assert "60 answers have no label" in tool("--second", "task", "held-out", tool.tmp / "t", code=1)  # one pass is not sufficient
    out, again = second_pass(tool, truth)
    assert "Pass 2 of 2" in out and sorted(again) == sorted(order[:10] + rest) and again != order[:10] + rest and "Next: 3 answers where your two labels were different" in out
    assert not [k for k in {*kinds.values(), "held-out"} if k in out]
    assert "3 answers have no label" in tool("--second", "task", "held-out", tool.tmp / "t", code=1)
    out, last = second_pass(tool, truth)
    assert sorted(last) == slips and "Last look" in out and "Finished, thank you" in out
    # the first set and its labels are not touched
    assert not (tool.dir / "labels.json").exists() and "Labels: 0 of 60" in tool("status")
    tool("--second", "task", "held-out", tool.tmp / "t")
    entries = [x for f in (tool.tmp / "t").iterdir() for x in json.loads(f.read_text().split("````json\n")[1].split("\n````")[0])]
    assert len(entries) == 60 and not [k for k in kinds.values() if any(k in f.read_text() for f in (tool.tmp / "t").iterdir())]
    wrong = next(a for a in sorted(kinds) if not good(a))
    grades = {a: [{"id": r["id"], "met": m, **({"learner_quote": NEW["answers"][a]["response"][:20]} if m else {})} for r in points(a) for m in [good(a) or a == wrong]] for a in kinds}
    f = tool.tmp / "g.json"
    f.write_text(json.dumps(grades))
    assert "only the held-out part" in tool("--second", "add", "development", "--model", MODEL, f, code=1)
    tool("--second", "add", "held-out", "--model", MODEL, f)
    out = tool("--second", "report")
    assert "same labels twice for 57 of 60 (95%)" in out and line(out, "False passes:").startswith("False passes: 1 of 37") and "False fails:  0 of 23" in out and "PASSED, NOT PROVEN" in line(out, "Result by the pass rule")
    assert "can no longer change" in subprocess_label(tool)


def subprocess_label(tool):
    main, side = pty.openpty()
    r = subprocess.run([sys.executable, tool.script, "--second", "label"], stdin=side, stdout=side, stderr=subprocess.PIPE, text=True, env=tool.env, timeout=10)
    os.close(main), os.close(side)
    assert r.returncode == 1
    return r.stderr
