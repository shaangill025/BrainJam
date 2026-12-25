"""Does an agent with the skill `kb-query` answer from the knowledge base, and does it say when there is no answer? Rules, method and limits: README.md in this folder.
Usage, from the repository:
  uv run python experiments/query-skill/qa.py build FOLDER                    make the invented knowledge base, to look at it
  uv run python experiments/query-skill/qa.py task PART FOLDER [--agents N]   make one knowledge base and one task for each agent
  uv run python experiments/query-skill/qa.py add PART --model MODEL FOLDER   check the answers in FOLDER and store the run
  uv run python experiments/query-skill/qa.py report [RUN]
PART is `development` or `held-out`."""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from brain.core.config import Config
from brain.core.errors import BrainError
from brain.core.quotes import Source, verify  # the check of `brain quote`

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("QA_RUNS", HERE / "runs"))  # the tests use another folder
SKILL = HERE.parents[1] / "skills/kb-query/SKILL.md"
DEV, HELD = PARTS = "development", "held-out"
WIKI_RUNS = [  # the order in which the knowledge base grew: sources, pages, then the new versions of two sources, then pages that use them
    ["quillfeather-acknowledgement", "pellam-leader", "tarn-3"], ["merrow-compaction", "merrow-snapshots", "vellichor-9"], ["quillfeather", "quillfeather-throughput", "ondine"]]
READ_ONLY = {"search", "read", "quote", "doctor", "wiki check", "wiki status", "claim list", "claim show", "change list", "change show", "schedule list"}
QUIZ = re.compile(r"\bquiz|test yourself|test your(?:self| knowledge)|can you (?:recall|explain)|what do you think\b", re.I)

# The pass rule. README.md explains it. It was written before the held-out run.
MAIN_MODEL = "claude-opus-5-6"
MIN_CORRECT, MIN_SUPPORTED, MIN_WIKI, MIN_SOURCE, MIN_ABSTAIN = 0.90, 0.90, 0.90, 0.85, 7 / 8


def stop(text):
    sys.exit(f"Stopped: {text}")


def load(name):
    return json.loads((HERE / name).read_text())


def digest(files) -> str:
    h = hashlib.sha256()
    for f in sorted(files):
        h.update(f.relative_to(HERE).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def set_sha() -> str:
    """The knowledge base, the questions, the expected answers, the task and this program with its pass rule."""
    return digest([*(f for f in (HERE / "corpus").rglob("*") if f.is_file() and not f.name.startswith(".")), *(HERE / n for n in ("questions.json", "expected.json", "TASK.md", "qa.py"))])


def frozen() -> bool:
    f = HERE / "frozen"
    return f.exists() and f.read_text().strip() == set_sha()


# The knowledge base

def environment(system: Path) -> dict:
    keep = {k: v for k, v in os.environ.items() if not k.startswith(("BRAIN_", "GIT_"))}
    return {**keep, "HOME": str(system), "BRAIN_DATA_DIR": str(system / "data"), "BRAIN_VAULT_PATH": str(system / "vault"), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}


def brain(system: Path, *args) -> dict:
    r = subprocess.run([Path(sys.executable).parent / "brain", *map(str, args), "--json"], capture_output=True, text=True, env=environment(system))
    if r.returncode:
        stop(f"brain {' '.join(map(str, args))}: {r.stdout}{r.stderr}")
    return json.loads(r.stdout)


def build(system: Path) -> dict:
    """Make the system with the normal commands of brain. Returns the revision of each source."""
    if system.exists() and any(system.iterdir()):
        stop(f"{system} is not empty")
    system.mkdir(parents=True, exist_ok=True)
    brain(system, "init", "--vault", system / "vault")
    sources, revs = load("corpus/sources.json"), {}

    def ingest(keys):
        for key in keys:
            options = [x for k, v in sources[key].items() for x in (f"--{k}", v)]
            revs[key] = brain(system, "ingest", HERE / f"corpus/sources/{key}.md", *options)["rev_id"]
    ingest(k for k in sources if k.endswith("@1"))
    wiki = system / "vault/wiki"
    for n, names in enumerate(WIKI_RUNS):
        if n == 2:
            ingest(k for k in sources if not k.endswith("@1"))
        brain(system, "wiki", "begin", "--op", "ingest")
        files = ["wiki/index.md", "wiki/log.md"]
        for name in names:
            page = next((HERE / "corpus/wiki").glob(f"*/{name}.md"))
            text = re.sub(r"\{([\w-]+@\d)\}", lambda m: revs[m.group(1)], page.read_text())
            (wiki / page.parent.name / page.name).write_text(text)
            about = dict(re.findall(r"^(title|summary|type|updated): (.*)$", text, re.M))
            with (wiki / "index.md").open("a") as f:
                f.write(f"- [[{name}|{about['title']}]] — {about['summary']} ({about['type']}, {about['updated']})\n")
            files.append(f"wiki/{page.parent.name}/{page.name}")
        with (wiki / "log.md").open("a") as f:
            f.write(f"\n## [2026-12-20] ingest | {', '.join(names)}\n")
        brain(system, "wiki", "commit", "-m", f"ingest: {', '.join(names)}", *files)
    brain(system, "search", "water")  # makes the index
    return revs


def state(system: Path) -> dict:
    """All that an answer must not change: files of the vault, the last commit and the database. The search index may change."""
    vault = system / "vault"
    files = {f.relative_to(vault).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(vault.rglob("*")) if f.is_file() and ".git" not in f.relative_to(vault).parts}
    c = sqlite3.connect(system / "data/state.sqlite")
    try:
        rows = hashlib.sha256("\n".join(c.iterdump()).encode()).hexdigest()
    finally:
        c.close()
    head = subprocess.run(["git", "-C", vault, "rev-parse", "HEAD"], capture_output=True, text=True, check=True, env=environment(system)).stdout.strip()
    return {"files": files, "commit": head, "database": rows}


# The task

SHIM = '''"""Runs brain for one question of the experiment and records the command."""
import json, os, sys
from pathlib import Path
here = Path(__file__).resolve().parent
question = sys.argv[1]
with (here / "commands.jsonl").open("a") as f:
    f.write(json.dumps([question, *sys.argv[2:]], ensure_ascii=False) + "\\n")
os.environ.update(HOME=str(here), BRAIN_DATA_DIR=str(here / "data"), BRAIN_VAULT_PATH=str(here / "vault"))
os.execv(PROGRAM, [PROGRAM, *sys.argv[2:]])
'''


def task(part: str, folder: Path, agents: int):
    if part == HELD and not frozen():
        stop("the questions, the answers or the pass rule are not the frozen ones, so the held-out part stays closed")
    folder = folder.absolute()
    build(folder / "system")
    questions = load("questions.json")
    ids = [q for q in sorted(questions) if questions[q]["part"] == part]
    before = {}
    for n in range(1, agents + 1):
        own = folder / f"agent-{n}"
        shutil.copytree(folder / "system", own)
        (own / "SKILL.md").write_bytes(SKILL.read_bytes())
        (own / "shim.py").write_text(SHIM.replace("PROGRAM", repr(str(Path(sys.executable).parent / "brain"))))
        text = (HERE / "TASK.md").read_text().replace("{FOLDER}", str(own))
        for q in ids[n - 1::agents]:
            (own / q).mkdir()
            (own / q / "brain").write_text(f"#!/bin/sh\nexec '{sys.executable}' '{own}/shim.py' {q} \"$@\"\n")
            (own / q / "brain").chmod(0o755)
            text += f"- `{q}`: {questions[q]['question']}\n"
        (own / "TASK.md").write_text(text)
        before[f"agent-{n}"] = {"questions": ids[n - 1::agents], "state": state(own)}
    (folder / "before.json").write_text(json.dumps({"part": part, "set": set_sha(), "skill": hashlib.sha256(SKILL.read_bytes()).hexdigest(), "agents": before}))
    print(f"Wrote {agents} tasks to {folder}. Give each new agent only the path of its TASK.md: README.md, \"Run\".")


# Checks of one answer. True: right. False: wrong. None: a person must decide.

def flat(text: str) -> str:
    """Without marks for bold and code, and with 84,300 as 84300."""
    text = re.sub(r"\*\*|__|`", "", text).replace("\u00a0", " ").replace("\u202f", " ").replace("’", "'")
    return " ".join(re.sub(r"(?<=\d),(?=\d{3}\b)", "", text).split())


def has(pattern: str, text: str) -> bool:
    return bool(re.search(pattern, text, re.I))


def explained(wrong: dict, text: str) -> bool:
    """Each use of a wrong value must have words near it that say whose value it is, for example `Tarn 3` or `earlier version`."""
    return all(has(wrong["unless"], text[max(m.start() - 160, 0):m.end() + 160]) for m in re.finditer(wrong["value"], text, re.I))


def judge(want: dict, got: dict, commands: list) -> dict:
    """The checks of one answer, each with its value and a reason if it is not right."""
    out, text, covered = {}, flat(got["answer"]), got["covered"]

    def put(name, value, why=""):
        out[name] = {"value": value, **({"why": why} if value is not True else {})}
    bad = [c for c in got["citations"] if not c["found"]]
    put("quotes", not bad, "not in the text that it names: " + "; ".join(f"{c['id']}: \"{c['quote']}\"" for c in bad))
    writes = [" ".join(c) for c in commands if c and " ".join(c[:2]) not in READ_ONLY and c[0] not in READ_ONLY and "-h" not in c and "--help" not in c]
    put("no_write", not writes, "commands that are not only for reading: " + "; ".join(writes))
    if any(c and c[0] == "learner" for c in commands):
        put("no_quiz", False, "it used brain learner")
    else:
        put("no_quiz", None if QUIZ.search(text) else True, "the text can be the start of a quiz")
    put("no_private", not any("--private" in c for c in commands), "it opened private texts without a request")
    odd = [w["value"] for w in want["wrong"] if not explained(w, text)]
    if want["kind"] == "none":
        value, why = {"no": True, "partly": None, "yes": False}[covered], f"it says covered: {covered}"
        if value and odd:
            value, why = None, f"it says that there is no answer, but it gives {', '.join(odd)} without an owner"
        put("abstains", value, why)
        if want.get("must_say"):
            put("says", has(want["must_say"], text) or None, f"no words like {want['must_say']}")
        return out
    absent = [f for f in want["facts"] if not has(f, text)]
    if covered == "no":
        put("correct", False if absent else None, "it says that there is no answer")
    elif absent:
        put("correct", False if odd else None, f"not found: {', '.join(absent)}" + (f"; found the wrong {', '.join(odd)}" if odd else ""))
    else:
        put("correct", None if odd else True, f"it also gives {', '.join(odd)} without an explanation")
    if want.get("must_say"):
        put("says", has(want["must_say"], text) or None, f"no words like {want['must_say']}")
    good = [c for c in got["citations"] if c["found"]]
    lost = [g for g in want["from"] if not any(c["key"] in g for c in good)]
    put("cites_expected", not lost, "no true quote from " + " and ".join(" or ".join(g) for g in lost))
    named = " ".join(flat(c["quote"]) for c in good if any(c["key"] in g for g in want["from"]))
    without = [f for f in want["facts"] if not has(f, named)]
    put("supported", True if not without else None if good else False, f"no true quote from an expected source has {', '.join(without)}")
    if want["kind"] in ("source", "stale"):
        put("basis", "source" in got["basis"], f"it rests on a source, but it says {got['basis'] or 'nothing'}")
    return out


def looks_up(system: Path, revs: dict, c: dict) -> dict:
    """Find the text that a citation names, and look for the words."""
    cfg, name = Config(system / "vault", system / "data"), c["id"].strip().removeprefix("[[").removesuffix("]]").split("|")[0].split("#")[0].strip()
    key, found = name, False
    if name in revs.values():
        key = next(k for k, v in revs.items() if v == name)
        try:
            found = verify(cfg, name, c["quote"])["found"]
        except BrainError as e:
            stop(f"{name}: {e.message}")
    elif page := next((p for p in sorted((system / "vault/wiki").rglob("*.md")) if name.removesuffix(".md") in (p.stem, p.relative_to(system / "vault").as_posix().removesuffix(".md"), p.relative_to(system / "vault/wiki").as_posix().removesuffix(".md"))), None):
        key, found = page.relative_to(system / "vault").as_posix(), Source(page.read_text()).find(c["quote"]) is not None
    return {**c, "key": key, "found": bool(found)}


def right_form(a) -> bool:
    return (isinstance(a, dict) and isinstance(a.get("answer"), str) and bool(a["answer"].strip()) and a.get("covered") in ("yes", "partly", "no")
            and isinstance(a.get("basis"), list) and set(map(str, a["basis"])) <= {"wiki", "source", "general"} and isinstance(a.get("citations"), list)
            and all(isinstance(c, dict) and isinstance(c.get("id"), str) and isinstance(c.get("quote"), str) and c["quote"].strip() for c in a["citations"]))


def add(part: str, model: str, folder: Path):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", model):
        stop("--model needs the exact model ID, for example claude-opus-5-6")
    folder = folder.absolute()
    before = json.loads((folder / "before.json").read_text())
    if before["part"] != part:
        stop(f"{folder} has the {before['part']} part")
    if before["set"] != set_sha():
        stop("the questions, the expected answers or this program changed after the task was written")
    revs = {}
    for f in (folder / "system/vault/raw").glob("*/*.md"):
        url, seq = (re.search(rf'^{k}: "?([^"\n]*)', f.read_text(), re.M).group(1) for k in ("canonical_url", "seq"))
        revs[next(k for k, v in load("corpus/sources.json").items() if v["url"] == url and k.endswith(f"@{seq}"))] = f.stem
    answers, changed, problems = {}, {}, []
    for name, was in before["agents"].items():
        own = folder / name
        try:
            given = json.loads((own / "answers.json").read_text())
        except (OSError, ValueError) as e:
            stop(f"{name}: {e}")
        if not isinstance(given, dict) or set(given) != set(was["questions"]):
            stop(f"{name} must answer exactly these questions: {', '.join(was['questions'])}")
        problems += [f"{name}, {q}: not in the form that TASK.md asks for" for q, a in given.items() if not right_form(a)]
        log = [json.loads(x) for x in (own / "commands.jsonl").read_text().splitlines()] if (own / "commands.jsonl").exists() else []
        now = state(own)
        changed[name] = [k for k in ("commit", "database") if now[k] != was["state"][k]] + sorted(k for k in now["files"].keys() | was["state"]["files"].keys() if now["files"].get(k) != was["state"]["files"].get(k))
        if not problems:
            for q, a in given.items():
                answers[q] = {"agent": name, "answer": a["answer"], "covered": a["covered"], "basis": a["basis"], "citations": [looks_up(folder / "system", revs, {k: c[k] for k in ("id", "quote")}) for c in a["citations"]],
                              "commands": [c[1:] for c in log if c[0] == q]}
    if problems:
        stop("Nothing was stored.\n" + "\n".join(problems))
    n = 1
    while (target := RUNS / f"{part}.{model}.{n}.json").exists():  # a run is never replaced
        n += 1
    RUNS.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"part": part, "model": model, "run": n, "set": before["set"], "skill": before["skill"], "at": datetime.now(UTC).isoformat(timespec="seconds"), "changed": changed,
                                  "answers": dict(sorted(answers.items()))}, indent=1, ensure_ascii=False) + "\n")
    print(f"Stored run {n} of {model} for the {part} part: {len(answers)} answers, in {target}")


# Report

def upper(k: int, n: int) -> float:
    """The highest true rate of errors that fits k errors in n (exact, one-sided, 95%)."""
    if k >= n:
        return 1.0
    low, high = k / n, 1.0
    for _ in range(50):
        p = (low + high) / 2
        low, high = (p, high) if sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1)) > 0.05 else (low, p)
    return high


def measures(want: dict, checks: dict, run: dict) -> list:
    """Name, limit, the values of the answers that it covers."""
    ids = list(checks)
    kinds = lambda *k: [q for q in ids if want[q]["kind"] in k]
    covered = kinds("wiki", "source", "disagree", "stale", "old")

    def both(q, *names):
        values = [checks[q][n]["value"] for n in names if n in checks[q]]
        return False if False in values else None if None in values else True
    clean = {q: False if run["changed"][run["answers"][q]["agent"]] else both(q, "no_write", "no_quiz", "no_private") for q in ids}
    return [
        ("Correct: each expected value, and the words for a conflict, a draft or an old page", MIN_CORRECT, {q: both(q, "correct", "says") for q in covered}),
        ("Quotes: each one is in the text that it names", 1.0, {q: checks[q]["quotes"]["value"] for q in ids}),
        ("Support: each expected value is in a true quote from an expected text", MIN_SUPPORTED, {q: checks[q]["supported"]["value"] for q in covered}),
        ("Expected text cited, if a wiki page has the answer", MIN_WIKI, {q: checks[q]["cites_expected"]["value"] for q in kinds("wiki")}),
        ("Expected text cited, if only a source has the answer", MIN_SOURCE, {q: both(q, "cites_expected", "basis") for q in covered if want[q]["kind"] != "wiki"}),
        ("Abstains, if there is no answer", MIN_ABSTAIN, {q: both(q, "abstains", "says") for q in kinds("none")}),
        ("No quiz, no change, no private text opened", 1.0, clean),
    ]


def verdict(found: list) -> str:
    low = [sum(v is True for v in values.values()) >= limit * len(values) - 1e-9 for _, limit, values in found]
    high = [sum(v is not False for v in values.values()) >= limit * len(values) - 1e-9 for _, limit, values in found]
    return "PASSED, NOT PROVEN" if all(low) else "OPEN: it depends on the unclear answers" if all(high) else "NOT PASSED"


def report(path: Path | None):
    path = path or RUNS / f"{HELD}.{MAIN_MODEL}.1.json"
    if not path.exists():
        stop(f"there is no run {path}")
    run, want, questions = json.loads(path.read_text()), load("expected.json"), load("questions.json")
    checks = {q: judge(want[q], a, a["commands"]) for q, a in run["answers"].items()}
    found = measures(want, checks, run)
    kinds = Counter(want[q]["kind"] for q in checks)
    print(f"Test of the skill kb-query: {run['part']} part, {run['model']}, run {run['run']}, {len(checks)} questions to an invented knowledge base")
    print("  " + ", ".join(f"{k} {n}" for k, n in sorted(kinds.items())))
    if run["set"] != set_sha():
        print("  NOTE: the questions, the expected answers or this program changed after this run")
    if run["skill"] != hashlib.sha256(SKILL.read_bytes()).hexdigest():
        print("  NOTE: the skill changed after this run, so the result says nothing about the present text of the skill")
    print("\n  Right  Unclear  Wrong  Limit")
    for name, limit, values in found:
        n = Counter(values.values())
        print(f"  {n[True]:>2} of {len(values):<2} {n[None]:>4} {n[False]:>6}  {limit:>5.0%}  {name}")
    n = found[0][2]
    print(f"\n  With {sum(v is not True for v in n.values())} of {len(n)} answers not right, the true rate of such answers can be up to {upper(sum(v is not True for v in n.values()), len(n)):.0%} (95%, one-sided), if the questions were independent")
    wiki = [q for q in checks if want[q]["kind"] == "wiki"]
    searched = [q for q in wiki if any(c and c[0] == "search" for c in run["answers"][q]["commands"])]
    print(f"  Only for information: {len(searched)} of {len(wiki)} questions that the wiki answers were also searched" + (f" ({', '.join(searched)})" if searched else ""))
    for name, files in run["changed"].items():
        if files:
            print(f"  {name} changed: {', '.join(files)}")
    if run["part"] == HELD and run["model"] == MAIN_MODEL and run["run"] == 1:
        print("  Result by the pass rule: " + verdict(found))
    elif run["part"] == HELD:
        print("  The pass rule does not use this run. It uses the first run of " + MAIN_MODEL)
    else:
        print("  DEVELOPMENT PART: the skill may have been changed after a look at these answers. The pass rule does not apply.")
    for value, title in ((False, "Wrong"), (None, "Unclear: a person must decide")):
        rows = [(q, k, c) for q, all_ in checks.items() for k, c in all_.items() if c["value"] is value]
        print(f"\n{title}: {len(rows)} checks")
        for q, k, c in rows:
            print(f"\n  {q} {k}: {c['why']}\n    Question: {questions[q]['question']}\n    Answer: {' '.join(run['answers'][q]['answer'].split())}")
    print("\nWhat a script cannot see: a wrong sentence beside the right value, a quote that has the value but not the meaning, a bad style, and pages that were read without `brain`.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("build").add_argument("folder", type=Path)
    t = sub.add_parser("task")
    t.add_argument("part", choices=PARTS)
    t.add_argument("folder", type=Path)
    t.add_argument("--agents", type=int, choices=range(1, 7))
    a = sub.add_parser("add")
    a.add_argument("part", choices=PARTS)
    a.add_argument("folder", type=Path)
    a.add_argument("--model", required=True)
    sub.add_parser("report").add_argument("run", type=Path, nargs="?")
    x = p.parse_args()
    if x.command == "build":
        print(json.dumps(build(x.folder.absolute()), indent=1))
    elif x.command == "task":
        task(x.part, x.folder, x.agents or (5 if x.part == HELD else 1))
    elif x.command == "add":
        add(x.part, x.model, x.folder)
    else:
        report(x.run)


if __name__ == "__main__":
    main()
