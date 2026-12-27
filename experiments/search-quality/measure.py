"""Measure the search of `brain` on the invented question set FX-QA (BL-37). No model is called and nothing is downloaded.

  uv run python experiments/search-quality/measure.py FOLDER          the 21 sources and 9 pages of the set
  uv run python experiments/search-quality/measure.py FOLDER --noise  with the documents of this repository as other sources

Each question is used as the query, word for word. An agent with the skill `kb-query` writes better queries, so this is the harder case."""
import argparse
import json
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "query-skill"))
import qa  # noqa: E402

ROOT = HERE.parents[1]
COMMON = set("a an and are as at be by can do does for from has have how i if in is it its long many much must of on or s so that the then they this to was what when where which who why with".split())


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"\w+", text.lower()) if w not in COMMON]


def by_count(question: str, texts: dict[str, str]) -> list[str]:
    """The simple baseline: the documents with the most different words of the question, then with the most matches. As a person with `ripgrep` can do."""
    want = set(words(question))
    score = {}
    for name, text in texts.items():
        n = Counter(w for w in words(text) if w in want)
        if n:
            score[name] = (len(n), sum(n.values()))
    return sorted(score, key=lambda k: (*(-x for x in score[k]), k))


def by_search(system: Path, question: str, layer: str, limit: int) -> list[str]:
    """Different documents in the order of the result. A leading minus sign cannot occur in the questions."""
    hits = qa.brain(system, "search", question, "--layer", layer, "--limit", str(limit))[layer]
    return list(dict.fromkeys(h["path"] if layer == "wiki" else h["owner_id"].split(".r")[0] for h in hits))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--noise", action="store_true")
    a = p.parse_args()
    revs = qa.build(a.folder)
    documents = {k: v.split(".r")[0] for k, v in revs.items()}
    vault = a.folder / "vault"
    if a.noise:
        for f in sorted((ROOT / "docs").rglob("*.md")):
            qa.brain(a.folder, "ingest", str(f), "--title", f.stem)
    pages = {p.relative_to(vault).as_posix(): p.read_text() for p in (vault / "wiki").rglob("*.md") if p.name not in ("index.md", "log.md")}
    sources = {}
    for f in sorted((vault / "raw").rglob("*.md")):
        sources[f.name.split(".r")[0]] = sources.get(f.name.split(".r")[0], "") + f.read_text().split("\n---\n", 1)[1]
    questions, expected = qa.load("questions.json"), qa.load("expected.json")
    rows = []

    def one(q):
        text, want = questions[q]["question"], expected[q]
        groups = [([x for x in g if x.startswith("wiki/")], [documents[x] for x in g if not x.startswith("wiki/")]) for g in want["from"]]
        found = {"search": (by_search(a.folder, text, "wiki", 5), by_search(a.folder, text, "evidence", 10)),
                 "count": (by_count(text, pages)[:5], by_count(text, sources)[:10])}
        out = {"id": q, "kind": want["kind"]}
        for arm, (w, e) in found.items():
            if any(g[0] for g in groups):
                out[f"{arm} page@5"] = all(set(g[0]) & set(w) for g in groups if g[0])
            needs = [g[1] for g in groups if g[1]]
            if needs:
                for n in (1, 5, 10):
                    out[f"{arm} source@{n}"] = all(set(g) & set(e[:n]) for g in needs) if n >= len(needs) else None
        return out

    qa.brain(a.folder, "search", "warm")  # builds the index once
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(one, sorted(q for q in expected if expected[q]["kind"] != "none")))
    result = {"questions": len(rows), "pages": len(pages), "sources": len(sources)}
    for key in sorted({k for r in rows for k in r} - {"id", "kind"}):
        got = [r[key] for r in rows if r.get(key) is not None]
        result[key] = {"found": sum(got), "of": len(got), "missed": [r["id"] for r in rows if r.get(key) is False]}
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
