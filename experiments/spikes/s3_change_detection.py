"""S3: deterministic change detection on a REAL revision: encode/httpx docs 0.27.2 -> 0.28.1 (BSD-3-Clause, not vendored here).
Usage: python s3_change_detection.py <old_root> <new_root>. Labels were set by hand from the 0.28.x changelog + source, before running."""
import re, sys, json, pathlib, unicodedata, difflib
old, new = map(pathlib.Path, sys.argv[1:3])
norm = lambda s: re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip()
strip_fmt = lambda s: norm(re.sub(r"[`*_>#\[\]()$|:.,;!-]", " ", s)).lower()
SIG = re.compile(r"\b\d+(?:\.\d+)*\b|\b(?:not|never|no longer|deprecated|removed|must|required|default)\b|`[^`]+`", re.I)
def sections(t):
    out, head, buf, fence = {}, "(top)", [], False
    def flush():
        k, i = head, 2
        while k in out: k = f"{head}~{i}"; i += 1
        out[k] = "\n".join(buf)
    for l in t.splitlines():
        if l.lstrip().startswith("```"): fence = not fence
        m = None if fence else re.match(r"#{1,6}\s+(.*)", l)
        if m: flush(); head, buf = m.group(1).strip(), []
        else: buf.append(l)
    flush(); return out
def tier(a, b):
    if a == b: return "unchanged"
    if norm(a) == norm(b): return "whitespace"
    if strip_fmt(a) == strip_fmt(b): return "cosmetic"
    return "signal" if sorted(SIG.findall(a)) != sorted(SIG.findall(b)) else "prose"
docs = lambda r: {str(p.relative_to(r)): p.read_text() for p in sorted((r / "docs").rglob("*.md"))}
A, B = docs(old), docs(new); tot = {}; changed_docs = 0; nsec = 0
for f, t in A.items():
    if B.get(f) != t: changed_docs += 1
    sa, sb = sections(t), sections(B.get(f, "")); nsec += len(sa); left = {k: v for k, v in sb.items() if k not in sa}
    for k, v in sa.items():
        if k in sb: c = tier(v, sb[k])
        else:
            best = max(left.items(), key=lambda kv: difflib.SequenceMatcher(None, v, kv[1], autojunk=False).ratio(), default=None)
            r = difflib.SequenceMatcher(None, v, best[1], autojunk=False).ratio() if best else 0
            c = "renamed_or_moved" if r >= .6 else "removed"
        tot[c] = tot.get(c, 0) + 1
# (id, file, exact span in 0.27.2, truth, note)
S = "docs/advanced/ssl.md"
claims = [
 ("C01", S, 'r = httpx.get("https://example.org", verify="path/to/client.pem")', "affected", "verify=<str> deprecated"),
 ("C02", S, 'cert = "path/to/client.pem"', "affected", "cert= deprecated"),
 ("C03", S, 'client = httpx.Client(verify="/tmp/client.pem")', "affected", "verify=<str> deprecated"),
 ("C04", "CHANGELOG.md", "The `proxies` argument is now deprecated. It will still continue to work", "affected", "removed in 0.28.0; announced only in the changelog"),
 ("C05", "CHANGELOG.md", "The `app=...` shortcut has been deprecated.", "affected", "removed in 0.28.0; announced only in the changelog"),
 ("U01", "docs/advanced/timeouts.md", "raise a `TimeoutException` after 5 seconds of network inactivity", "unaffected", ""),
 ("U02", "docs/advanced/transports.md", "transport = httpx.HTTPTransport(retries=1)", "unaffected", ""),
 ("U03", "docs/quickstart.md", "You can modify the default redirection handling with the `follow_redirects` parameter", "unaffected", ""),
 ("U04", "docs/http2.md", "HTTP/2 support is not enabled by default", "unaffected", "same file has cosmetic edits"),
 ("U05", S, "do not* support changing the SSL settings on a per-request basis", "unaffected", "text deleted, behaviour the same"),
 ("U06", S, 'r = httpx.get("https://example.org", verify=False)', "unaffected", "text reworked, behaviour the same"),
 ("U07", "docs/advanced/resource-limits.md", "limits = httpx.Limits(max_keepalive_connections=5, max_connections=10)", "unaffected", ""),
 ("U08", "docs/advanced/proxies.md", "pip install httpx[socks]", "unaffected", "prompt character added"),
 ("U09", "docs/environment_variables.md", "If this environment variable is set then HTTPX will load CA certificate from the specified file", "unaffected", "docs section deleted and new docs state the opposite, but 0.28.1 source still honours SSL_CERT_FILE"),
 ("U10", "docs/compatibility.md", "Read the entire response body", "unaffected", "doc typo fixed nearby")]
rows = []
clog_new = norm((new / "CHANGELOG.md").read_text()); clog_old = norm((old / "CHANGELOG.md").read_text())
added = clog_new.split("## 0.27.2")[0]           # entries added since the evidence revision
for i, f, span, truth, note in claims:
    assert norm(span) in norm((old / f).read_text()), (i, "span not in old revision")
    present = norm(span) in norm((new / f).read_text()) if (new / f).exists() else False
    terms = {x.strip("`=.") for x in re.findall(r"`[^`]+`", span)} | set(re.findall(r"\b(verify|cert|proxies|app|retries|timeout|follow_redirects|http2)\b(?==)", span))
    terms |= {w.split("=")[0] for w in terms}
    hit = any(re.search(rf"`{re.escape(t)}`? ?(?:argument|=|`)", added) for t in terms if len(t) > 2)
    # added after the independent review: section flag, and a term rule with no list of names from this release
    sa, sb = sections((old / f).read_text()), sections((new / f).read_text()) if (new / f).exists() else {}
    sec = next(k for k, v in sa.items() if norm(span) in norm(v)); t2 = tier(sa[sec], sb[sec]) if sec in sb else 'removed'
    gen = {w for x in re.findall(r'`([^`]+)`', span) for w in re.findall(r'[A-Za-z_]\w{2,}', x)} | set(re.findall(r'\b([a-z_]\w{2,})\b ?=(?!=)', span))
    ghit = any(re.search(rf'`[^`]*\b{re.escape(t)}\b[^`]*`', added) for t in gen)
    rows.append(dict(id=i, truth=truth, span_gone=not present, changelog_term_hit=hit, section_tier=t2, generic_term_hit=ghit, note=note))
def score(pred):
    tp = sum(pred(r) and r["truth"] == "affected" for r in rows); fp = sum(pred(r) and r["truth"] != "affected" for r in rows); fn = sum((not pred(r)) and r["truth"] == "affected" for r in rows)
    return dict(tp=tp, fp=fp, fn=fn, precision=round(tp / (tp + fp), 2) if tp + fp else None, recall=round(tp / (tp + fn), 2))
res = {"docs_total": len(A), "docs_changed": changed_docs, "sections_total": nsec, "section_tiers": tot,
 "claims": rows, "candidate_rule_scores": {"any_change_in_document": score(lambda r: next((new / c[1]).read_text() != (old / c[1]).read_text() for c in claims if c[0] == r["id"])),
  "span_disappeared": score(lambda r: r["span_gone"]), "span_gone_OR_changelog_term": score(lambda r: r["span_gone"] or r["changelog_term_hit"]), "changelog_term_only": score(lambda r: r["changelog_term_hit"]),
  "section_flag_any_relevant_tier": score(lambda r: r["section_tier"] in ("signal", "prose", "removed")),
  "generic_changelog_term": score(lambda r: r["generic_term_hit"]),
  "design_rule_span_OR_section_signal_OR_generic_term": score(lambda r: r["span_gone"] or r["section_tier"] in ("signal", "removed") or r["generic_term_hit"])},
 "sections_added_in_new_docs": sum(len([k for k in sections(B.get(f, "")) if k not in sections(t)]) for f, t in A.items()) + sum(len(sections(t)) for f, t in B.items() if f not in A),
 "limits": "n=15 hand-picked claims, one library, one release, one labeller. Shows failure modes; does not estimate population accuracy."}
print(json.dumps(res, indent=1)); pathlib.Path(__file__).with_name("results").joinpath("s3.json").write_text(json.dumps(res, indent=1))
