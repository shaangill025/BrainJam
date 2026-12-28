"""Does an agent with the skill `kb-query` answer from real, long pages, and does it say when there is no answer? Method, rule and limits: README.md in this
folder. The checks are those of ../query-skill/qa.py. The texts of the pages and all answers stay in `private/`, which Git ignores.
Usage, from the repository:
  uv run python experiments/real-sources/real.py load            get the 20 pages with `brain ingest` and compare them with the checksums. This uses the internet
  uv run python experiments/real-sources/real.py check           is each expected value in its page?
  uv run python experiments/real-sources/real.py task FOLDER     make five tasks in an empty folder
  uv run python experiments/real-sources/real.py add FOLDER --model MODEL
  uv run python experiments/real-sources/real.py report"""
import json
import os
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "query-skill"))
import qa  # noqa: E402

PRIVATE = Path(os.environ.get("REAL_PRIVATE", HERE / "private"))  # the tests use another folder
RESULT = Path(os.environ.get("REAL_RESULT", HERE / "result.json"))
SYSTEM = PRIVATE / "system"
own = {n: json.loads((HERE / f"{n}.json").read_text()) for n in ("sources", "questions", "expected")}


# The pass rule, written before the run: the limits of query-skill, but 9 of 10 for the questions without an answer
qa.MIN_ABSTAIN = 0.9
qa.RUNS = PRIVATE / "runs"
qa.load = lambda name: {"questions.json": own["questions"], "expected.json": own["expected"], "corpus/sources.json": {f"{k}@1": v for k, v in own["sources"].items()}}[name]


def set_sha() -> str:
    h = qa.hashlib.sha256()
    for f in [*(HERE / n for n in ("sources.json", "questions.json", "expected.json", "real.py")), qa.HERE / "qa.py", qa.HERE / "TASK.md"]:
        h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def frozen() -> bool:
    f = HERE / "frozen"
    return f.exists() and f.read_text().strip() == set_sha()


def build(system: Path):
    shutil.copytree(SYSTEM, system)


qa.set_sha, qa.frozen, qa.build = set_sha, frozen, build


def pages() -> dict:
    """{address: (checksum, text)} of what is stored"""
    out = {}
    for f in SYSTEM.glob("vault/raw/web/*.md"):
        url, sha = (re.search(rf'^{k}: "?([^"\n]*)', f.read_text(), re.M)[1] for k in ("canonical_url", "body_sha256"))
        out[url] = sha, f.read_text().split("\n---\n", 1)[1]
    return out


def load():
    if SYSTEM.exists():
        qa.stop(f"{SYSTEM} exists")
    SYSTEM.mkdir(parents=True)
    qa.brain(SYSTEM, "init", "--vault", SYSTEM / "vault")
    for v in own["sources"].values():
        qa.brain(SYSTEM, "ingest", v["url"])
    qa.brain(SYSTEM, "search", "lock")  # makes the index
    now = pages()
    changed = [k for k, v in own["sources"].items() if now.get(v["url"], ("",))[0] != v["body_sha256"]]
    print(f"{len(now)} pages stored. Not the text of the test: {', '.join(changed) or 'none'}")


def check():
    now, bad = pages(), []
    for k, v in own["sources"].items():
        if now.get(v["url"], ("",))[0] != v["body_sha256"]:
            bad.append(f"{k}: another text")
    for q, want in own["expected"].items():
        for key in (g for group in want["from"] for g in group):
            text = qa.flat(now[own["sources"][key.removesuffix("@1")]["url"]][1])
            bad += [f"{q}: {fact} is not in {key}" for fact in want["facts"] if not qa.has(fact, text)]
    print("\n".join(bad) or f"{len(own['expected'])} questions, {len(now)} pages: each expected value is in its page")
    sys.exit(bool(bad))


def add(folder: Path, model: str):
    qa.add(qa.HELD, model, folder)
    run = json.loads((qa.RUNS / f"{qa.HELD}.{model}.1.json").read_text())
    if RESULT.exists():
        qa.stop("there is a result. The first run counts.")
    checks = {q: qa.judge(own["expected"][q], a, a["commands"]) for q, a in run["answers"].items()}
    RESULT.write_text(json.dumps({"model": model, "at": run["at"], "set": run["set"], "skill": run["skill"], "changed": run["changed"], "answers": {
        q: {"agent": a["agent"], "commands": dict(Counter(c[0] for c in a["commands"] if c)), "checks": {k: c["value"] for k, c in checks[q].items()}} for q, a in run["answers"].items()}}, indent=1) + "\n")


def report():
    """From result.json, which has no words of a page and no answer"""
    run, want = json.loads(RESULT.read_text()), own["expected"]
    checks = {q: {k: {"value": v} for k, v in a["checks"].items()} for q, a in run["answers"].items()}
    found = [m for m in qa.measures(want, checks, run) if m[2]]
    print(f"Test of the skill kb-query with {len(own['sources'])} real pages: {run['model']}, {len(checks)} questions\n\n  Right  Unclear  Wrong  Limit")
    for name, limit, values in found:
        n = Counter(values.values())
        print(f"  {n[True]:>2} of {len(values):<2} {n[None]:>4} {n[False]:>6}  {limit:>5.0%}  {name}")
    print("\n  Result by the pass rule: " + qa.verdict(found))
    if run["set"] != set_sha():
        print("  NOTE: the questions, the expected values or a program changed after the run")
    for q, all_ in checks.items():
        for k, c in all_.items():
            if c["value"] is not True:
                print(f"  {q} {k}: {'wrong' if c['value'] is False else 'unclear, a person must decide'}. {own['questions'][q]['question']}")


def main(args):
    match args:
        case ["load"]:
            load()
        case ["check"]:
            check()
        case ["task", folder]:
            qa.task(qa.HELD, Path(folder), 5)
        case ["add", folder, "--model", model]:
            add(Path(folder), model)
        case ["report"]:
            report()
        case ["sha"]:
            print(set_sha())
        case _:
            qa.stop(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
