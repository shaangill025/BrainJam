"""Run the complete path of a user on labelled claims, with a temporary vault. No model is called here.
  python experiments/claim-rules/run_program.py prepare pydantic OLD_ROOT NEW_ROOT WORK    stores both releases and the claims, and writes WORK/task.json
  python experiments/claim-rules/run_program.py finish pydantic WORK ANSWER MODEL          stores the answers of the agent and scores the alarms
The roots are the unpacked releases. They are not in this repository. The claims and labels must be frozen first.
`finish` writes pydantic.program.json. To repeat the first result exactly, use commit 5922ba8."""
import base64
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from score import interval

HERE = Path(os.environ.get("CLAIM_RULES", Path(__file__).parent))
LOG = "HISTORY.md"


def frozen(name) -> tuple[list, dict]:
    data = [(HERE / f"{name}.{x}.json").read_bytes() for x in ("claims", "labels")]
    if (HERE / f"{name}.frozen").read_text().strip() != hashlib.sha256(b"".join(data)).hexdigest():
        sys.exit("The claims or labels are not the frozen ones")
    return json.loads(data[0]), {k: v["label"] for k, v in json.loads(data[1]).items()}


def key(name, i) -> str:
    """The agent must not see if a claim is blind (V) or chosen (T)."""
    return "clm-" + base64.b32encode(hashlib.sha256(f"{name} {i}".encode()).digest()).decode().lower()[:8]


def program(work: Path):
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("BRAIN_", "GIT_"))}, "HOME": str(work), "BRAIN_DATA_DIR": f"{work}/data", "GIT_CONFIG_GLOBAL": "/dev/null"}

    def brain(*args, stops=False):
        r = subprocess.run([Path(sys.executable).parent / "brain", *map(str, args), "--json"], capture_output=True, text=True, env=env)
        if r.returncode and not stops:
            sys.exit(f"{args}\n{r.stdout[-3000:]}{r.stderr[-1000:]}")
        return json.loads(r.stdout)
    return brain


def prepare(name, old, new, work):
    claims, _ = frozen(name)
    old, new, work = Path(old), Path(new), Path(work).resolve()
    work.mkdir(parents=True)
    brain, vault = program(work), work / "vault"
    brain("init", "--vault", vault)
    files, revs, gone = sorted({c["file"] for c in claims} | {LOG}), {}, []
    options = lambda f: ("--url", f"https://example.org/{name}/{f}", "--subject", f"pkg:pypi/{name}", *(("--kind", "changelog") if f == LOG else ()))
    for f in files:
        revs[f] = brain("ingest", old / f, *options(f))["rev_id"]
    brain("wiki", "begin", "--op", "ingest")
    pages, index = [], vault / "wiki/index.md"
    lines = [x for x in index.read_text().split("\n") if x]
    for n, f in enumerate(files):
        body = "\n\n".join(f'- {c["text"]}[^{m}] [class:: sourced] ^{key(name, c["id"])}\n\n[^{m}]: [[{revs[f]}|S]] — "{" ".join(c["quote"].split())}"' for m, c in enumerate((c for c in claims if c["file"] == f), 1))
        if body:
            title, page = f"Notes {n}", f"wiki/concepts/n{n}.md"
            ident = "pg-" + key(name, f)[4:]
            (vault / page).write_text(f"---\nid: {ident}\ntype: concept\ntitle: {title}\nsummary: Notes\ndomain: {name}\nstatus: active\nupdated: 2026-12-26\n---\n# {title}\n\n{body}\n")
            pages.append(page)
            lines.append(f"- [[n{n}|{title}]] — Notes (concept, 2026-12-26)")
    index.write_text("\n".join(lines) + "\n")
    with (vault / "wiki/log.md").open("a") as log:
        log.write("\n## [2026-12-26] ingest | Notes\nText.\n")
    commit = ("wiki", "commit", "-m", "ingest: notes", *pages, "wiki/index.md", "wiki/log.md")
    first = brain(*commit, stops=True)
    if first["status"] == "open":  # so many new pages need an approval. This vault is temporary, so the script gives it.
        brain(*commit, "--approve", first["approval"])
    assert len(brain("claim", "list")["claims"]) == len(claims)
    for f in files:
        if (new / f).is_file():
            brain("ingest", new / f, *options(f))
        else:
            gone.append(f)
    task = brain("change", "compare")
    assert not task["other"] and not task["hidden"]
    (work / "task.json").write_text(json.dumps(task, indent=1, ensure_ascii=False))
    asked = {c["claim_id"] for c in task["claims"]}
    print(f"{len(files)} pages, without a new version: {gone}; {len(asked)} of {len(claims)} claims in the task, {(work / 'task.json').stat().st_size} bytes")
    print("not asked:", [c["id"] for c in claims if key(name, c["id"]) not in asked])


def finish(name, work, answer, model):
    claims, truth = frozen(name)
    brain = program(Path(work).resolve())
    brain("change", "propose", Path(answer).resolve(), "--model", model)
    given = {x["claim_id"]: x for x in json.loads(Path(answer).read_text())["verdicts"]}
    shown = {x["claim_id"]: x for x in brain("claim", "list", "--recheck")["claims"]}
    out = {}
    for c in claims:
        k = key(name, c["id"])
        read = shown[k]["read"] if k in shown else None
        out[c["id"]] = {"label": truth[c["id"]], "read": read, "words_gone": any(not e["in_newest"] for e in shown[k]["evidence"]) if k in shown else False, "answer": given.get(k, {}).get("verdict"), "reason": given.get(k, {}).get("reason")}
    (HERE / f"{name}.program.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    score(out)


def score(out):
    ways = {"read first or later (main number)": lambda x: x["read"], "read first": lambda x: x["read"] == "first", "read later": lambda x: x["read"] == "later",
            "answers of the model alone": lambda x: x["answer"] in ("affected", "uncertain"), "lost words alone": lambda x: x["words_gone"]}
    for group, letters in {"all": "VT", "blind": "V", "chosen": "T"}.items():
        ids = [k for k in out if k[0] in letters]
        yes, no = ([k for k in ids if out[k]["label"] == x] for x in ("affected", "unaffected"))
        print(f"\n{group}: {len(ids)} claims, {len(yes)} affected, {len(no)} unaffected, {len(ids) - len(yes) - len(no)} uncertain")
        for way, f in ways.items():
            a, b = (sum(bool(f(out[k])) for k in x) for x in (yes, no))
            print(f"  {way:34} found {interval(a, len(yes)):28} false alarms {interval(b, len(no)):28} correct alarms {interval(a, a + b)}")
    print("\nmissed:", [k for k in out if out[k]["label"] == "affected" and not out[k]["read"]])


if __name__ == "__main__":
    {"prepare": prepare, "finish": finish}[sys.argv[1]](*sys.argv[2:])
