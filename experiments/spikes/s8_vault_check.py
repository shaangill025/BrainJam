"""S8: prototype of `brain wiki check` on docs/examples/vault, then on damaged copies. Usage: python s8_vault_check.py
Shows that plain-file checks can enforce SCHEMA.md. NOT production code."""
import re, json, hashlib, pathlib, shutil, tempfile
SRC = pathlib.Path(__file__).parents[2] / "docs/examples/vault"
TYPES = {"topic": "topics", "concept": "concepts", "entity": "entities", "comparison": "comparisons", "project": "projects", "question": "questions"}
ws = lambda s: re.sub(r"\s+", " ", s).strip()
def split(t): _, f, b = t.split("---\n", 2); return dict(re.findall(r"^(\w+):[ ]?(.*)$", f, re.M)), b
def check(v):
    out = []; add = lambda code, where: out.append((code, where)); rev = {}; ids = {}
    for p in v.glob("raw/*/*.md"):
        f, b = split(p.read_text()); rev[f["rev_id"]] = ws(b)
        if hashlib.sha256(b.encode()).hexdigest() != f["body_sha256"] or p.stem != f["rev_id"]: add("L05_raw_changed", p.name)
    pages = [p for p in v.glob("wiki/*/*.md")]; names = {p.stem for p in v.rglob("*.md")}; idx = (v / "wiki/index.md").read_text()
    for p in pages:
        t = p.read_text(); f, b = split(t)
        for k in ("id", "type", "title", "summary", "domain", "status", "updated"):
            if not f.get(k): add("frontmatter_missing", f"{p.stem}:{k}")
        if {"mastery", "mastery_level", "next_review", "level"} & set(f): add("L12_learner_data", p.stem)
        if TYPES.get(f.get("type")) != p.parent.name: add("wrong_folder", p.stem)
        if not re.fullmatch(r"pg-[a-z2-7]{8}", f.get("id", "")): add("bad_id", p.stem)
        for i in [f.get("id")] + re.findall(r"\^(clm-\w+)$", b, re.M):
            if i in ids: add("L03_duplicate_id", i)
            ids[i] = p.stem
            if not re.fullmatch(r"(pg|clm)-[a-z2-7]{8}", i or ""): add("bad_id", str(i))
        if idx.count(f"[[{p.stem}|") != 1: add("L02_index", p.stem)
        for l in re.findall(r"\[\[([^\]|#]+)", t):
            if l not in names: add("L01_broken_link", f"{p.stem} -> {l}")
        notes = dict(re.findall(r"^\[\^(\d+)\]: (.+)$", b, re.M))
        for n, x in notes.items():
            m = re.match(r"\[\[([^|\]]+)\|[^\]]+\]\] — \"(.+)\"$", x)
            if not m: add("citation_form", f"{p.stem}^{n}"); continue
            r, q = m.group(1), ws(m.group(2))
            if r not in rev: add("L07_not_a_revision", f"{p.stem}^{n}")
            elif len(q) < 25 or len(q.split()) < 5: add("quote_short", f"{p.stem}^{n}")
            elif q not in rev[r]: add("L04_quote_not_found", f"{p.stem}^{n}")
        for n in set(re.findall(r"\[\^(\d+)\](?!:)", b)) ^ set(notes): add("footnote_mismatch", f"{p.stem}^{n}")
        for line in b.splitlines():
            if "[class:: sourced]" in line and not re.search(r"\[\^\d+\]", line): add("L06_no_evidence", p.stem)
    for l in re.findall(r"\[\[([^\]|#]+)", idx):
        if l not in names: add("L01_broken_link", f"index -> {l}")
    return sorted(out)
def damaged(path, a, b):
    with tempfile.TemporaryDirectory() as d:
        v = pathlib.Path(d) / "v"; shutil.copytree(SRC, v); p = v / path; t = p.read_text(); assert a in t, (path, a)
        p.write_text(t.replace(a, b, 1)); return sorted({c for c, _ in check(v)})
T = "wiki/concepts/httpx-timeouts.md"
res = {"clean_vault_findings": check(SRC), "damage": {
 "changed quote": (damaged(T, "after 5 seconds of network inactivity.\"", "after 9 seconds of network inactivity.\""), "L04_quote_not_found"),
 "wiki page as evidence": (damaged(T, "[[res_d971caabd13a.r2|HTTPX docs: Timeouts]] — \"HTTPX is", "[[httpx-tls-trust|Page]] — \"HTTPX is"), "L07_not_a_revision"),
 "edited raw file": (damaged("raw/web/res_d971caabd13a.r1.md", "after 5 seconds", "after 9 seconds"), "L05_raw_changed"),
 "broken link": (damaged(T, "part_of: [\"[[httpx-configuration]]", "part_of: [\"[[missing-page]]"), "L01_broken_link"),
 "page not in index": (damaged("wiki/index.md", "[[httpx-timeouts|", "[[httpx-tls-trust|"), "L02_index"),
 "sourced claim without quote": (damaged(T, "inactivity.[^2] [class", "inactivity. [class"), "L06_no_evidence"),
 "mastery in a wiki page": (damaged(T, "status: active", "status: active\nmastery_level: 4"), "L12_learner_data"),
 "duplicate claim ID": (damaged(T, "^clm-slwdrp37", "^clm-tmdflt25"), "L03_duplicate_id")}}
res["damage"] = {k: {"found": g, "expected": e, "ok": e in g} for k, (g, e) in res["damage"].items()}
print(json.dumps(res, indent=1)); assert not res["clean_vault_findings"] and all(x["ok"] for x in res["damage"].values())
pathlib.Path(__file__).with_name("results").joinpath("s8.json").write_text(json.dumps(res, indent=1))
