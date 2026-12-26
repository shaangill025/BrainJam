"""Score the candidate rules of `brain` against labelled claims, with the real code and a temporary vault.
Usage, from the repository: uv run python experiments/claim-rules/score.py httpx OLD_ROOT NEW_ROOT
The roots are the two unpacked releases. They are not in this repository. The labels must be frozen first: see README.md."""
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

HERE = Path(os.environ.get("CLAIM_RULES", Path(__file__).parent))
RELEASES = {"httpx": ("0.27.2", "0.28.1", {}), "uvicorn": ("0.34.3", "0.58.0", {"docs/release-notes.md": "CHANGELOG.md"})}  # pages that moved
RULES = ("quote_gone", "section_signal", "changelog_term")


def interval(k, n):
    """Wilson, 95%."""
    if not n:
        return "-"
    z, p = 1.96, k / n
    mid, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{k}/{n} = {p:.2f} ({max(mid - half, 0):.2f} to {mid + half:.2f})"


def main(name, *roots):
    if not (HERE.parents[1] / "src/brain/currency/changelog.py").is_file():
        sys.exit("The rules that this program scores were removed. Use commit aefc2f2: see README.md")
    old, new = map(Path, roots)
    data = [(HERE / f"{name}.{x}.json").read_bytes() for x in ("claims", "labels")]
    mark = hashlib.sha256(b"".join(data)).hexdigest()
    if (HERE / f"{name}.frozen").read_text().strip() != mark:
        sys.exit("The claims or labels are not the frozen ones")
    claims, labels = json.loads(data[0]), json.loads(data[1])
    truth = {k: v["label"] for k, v in labels.items()}
    with tempfile.TemporaryDirectory() as tmp:
        env = {**{k: v for k, v in os.environ.items() if not k.startswith(("BRAIN_", "GIT_"))}, "HOME": tmp, "BRAIN_DATA_DIR": f"{tmp}/data", "GIT_CONFIG_GLOBAL": "/dev/null"}
        os.environ.update(env)

        def brain(*args):
            r = subprocess.run([Path(sys.executable).parent / "brain", *map(str, args), "--json"], capture_output=True, text=True, env=env)
            if r.returncode:
                sys.exit(r.stdout + r.stderr)
            return json.loads(r.stdout)
        brain("init", "--vault", f"{tmp}/vault")
        _, _, moved = RELEASES[name]
        docs, files = {}, {c["file"] for c in claims} | {next((f for f in ("docs/release-notes.md", "CHANGELOG.md") if (old / f).is_file()))}
        gone = []
        for f in sorted(files):
            args = ("--url", f"https://example.org/{name}/{f}", "--subject", f"pkg:pypi/{name}")
            docs[f] = brain("ingest", old / f, *args)["doc_id"]
            if (new / moved.get(f, f)).is_file():
                brain("ingest", new / moved.get(f, f), *args)
            else:
                gone.append(f)
        found, sections, changed = detect(claims, docs)
    score(name, claims, truth, found, sections, changed, gone)


def detect(claims, docs):
    from brain.core import db
    from brain.core.config import load
    from brain.core.quotes import Source
    from brain.core.revisions import read_revision
    from brain.currency import candidates, changes
    from brain.currency.compare import compare
    cfg = load()
    c = db.open_state(cfg.state)
    changes.fill(cfg, c)
    place = {r["rev_id"]: r["rowid"] for r in c.execute("SELECT rev_id, rowid FROM revision")}
    subject = c.execute("SELECT subject FROM document LIMIT 1").fetchone()[0]
    known = [{"id": x["id"], "applies": None, "subjects": {subject}, "born": "", "place": 0, "text": x["text"] + "\n" + x["quote"],
              "evidence": [{"doc_id": docs[x["file"]], "seq": 1, "quote": x["quote"]}]} for x in claims]
    found, sections, changed = defaultdict(list), {}, set()
    for r in c.execute("""SELECT n.rev_id, n.doc_id, n.seq, n.rowid AS place, n.observed_at, o.rev_id AS old, d.kind, d.title, d.canonical_url, d.subject FROM revision n
                          JOIN revision o ON o.doc_id=n.doc_id AND o.seq=n.seq-1 JOIN document d ON d.doc_id=n.doc_id""").fetchall():
        changed.add(r["doc_id"])
        for _, key, reasons in candidates._candidates(cfg, c, r, known)[0]:
            found[key] += reasons
        parts = [(x.tier, Source(x.old)) for x in compare(*(read_revision(cfg.vault, cfg.data, r[k])[1] for k in ("old", "rev_id"))) if x.old]
        for x in known:
            if x["evidence"][0]["doc_id"] == r["doc_id"]:
                sections[x["id"]] = next((t for t, s in parts if s.find(x["evidence"][0]["quote"]) is not None), None)
    assert place
    c.close()
    return dict(found), sections, {x["id"] for x in claims if docs[x["file"]] in changed}


def score(name, claims, truth, found, sections, changed, gone):
    reason = {k: {x.split(":")[0] for x in v} for k, v in found.items()}
    rules = {"all three rules": lambda i: i in found, **{f"only {r}": lambda i, r=r: r in reason.get(i, ()) for r in RULES},
             "quote_gone or changelog_term": lambda i: bool(reason.get(i, set()) & {"quote_gone", "changelog_term"}),
             "baseline: any change in the page": lambda i: i in changed, "baseline: the section changed": lambda i: sections.get(i) not in (None, "cosmetic")}
    groups = {"all": [c["id"] for c in claims]}
    for c in claims:
        groups.setdefault({"H": "blind", "V": "blind", "T": "targeted"}.get(c["id"][0], "S3"), []).append(c["id"])
    out = {"library": name, "releases": RELEASES[name][:2], "pages_without_a_new_version": gone, "groups": {}}
    for g, ids in groups.items():
        yes, no = [i for i in ids if truth[i] == "affected"], [i for i in ids if truth[i] == "unaffected"]
        out["groups"][g] = {"claims": len(ids), "affected": len(yes), "unaffected": len(no), "uncertain": len(ids) - len(yes) - len(no),
                            "rules": {k: {"recall": interval(a := sum(map(f, yes)), len(yes)), "false_alarms": interval(b := sum(map(f, no)), len(no)), "precision": interval(a, a + b)} for k, f in rules.items()}}
    out["claims"] = {c["id"]: {"label": truth[c["id"]], "reasons": [x[:200] for x in found.get(c["id"], [])], "section": sections.get(c["id"])} for c in claims}
    target = HERE / f"{name}.result.json"
    target.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    for g, x in out["groups"].items():
        print(f"\n{g}: {x['claims']} claims, {x['affected']} affected, {x['unaffected']} unaffected, {x['uncertain']} uncertain")
        for k, v in x["rules"].items():
            print(f"  {k:34} found {v['recall']:28} false alarms {v['false_alarms']:28} precision {v['precision']}")


if __name__ == "__main__":
    main(*sys.argv[1:])
