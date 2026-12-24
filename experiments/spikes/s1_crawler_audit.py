"""S1: black-box audit of crawl_site.py (website-source-obsidian-ingestor) against a local fixture site.
Usage: python s1_crawler_audit.py <path-to-crawl_site.py>. Writes only to a temp dir and results/."""
import http.server, json, subprocess, sys, tempfile, threading, pathlib
crawler = sys.argv[1]; V = {"n": 1, "c": 0}; hits = []
def page(b, t="T"): return f"<html><head><title>{t}</title></head><body><main>{b}</main></body></html>"
filler = "<p>" + "This paragraph is long enough to avoid the script shell heuristic. " * 5 + "</p>"
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        hits.append(self.path); V["c"] += 1; v = V["n"]; code, ct = 200, "text/html"
        R = {
         "/robots.txt": ("User-agent: *\nDisallow: /private/\n", "text/plain"),
         "/docs/": (page(filler + '<a href="/docs/api">api</a><a href="/docs/missing">m</a><a href="/docs/list?page=1">1</a>'
            '<a href="/docs/list?page=2">2</a><a href="/w1/slides.txt">s1</a><a href="/w2/slides.txt">s2</a>'
            '<a href="/private/secret.txt">p</a><a href="/docs/nonce">n</a>'), "text/html"),
         "/docs/api": (page(filler + f"<h2>Timeouts</h2><p>Default timeout is {5 if v==1 else 10} seconds.</p><pre>def f():\n    return 1</pre>"), "text/html"),
         "/docs/list?page=1": (page(filler + "LIST ONE"), "text/html"),
         "/docs/list?page=2": (page(filler + "LIST TWO"), "text/html"),
         "/docs/nonce": (page(filler) + f"<!-- nonce {V["c"]} -->", "text/html"),
         "/w1/slides.txt": (f"WEEK ONE v{v}", "text/plain"), "/w2/slides.txt": ("WEEK TWO", "text/plain"),
         "/private/secret.txt": ("disallowed by robots", "text/plain")}
        if self.path in R: b, ct = R[self.path]
        else: code, b = 404, page("<h1>404 Not Found</h1>" + filler, "404")
        b = b.encode(); self.send_response(code); self.send_header("content-type", ct); self.send_header("content-length", str(len(b)))
        self.send_header("etag", f'"{v}"'); self.end_headers(); self.wfile.write(b)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"
with tempfile.TemporaryDirectory() as td:
    def run(*x):
        hits.clear()
        subprocess.run([sys.executable, crawler, base + "/docs/", "--slug", "fx", "--vault", td, "--delay", "0", *x], check=True, capture_output=True, timeout=60)
        m = json.loads((pathlib.Path(td) / "assets/fx/manifest.json").read_text())
        return {i["url"].removeprefix(base): i for i in m["items"]}, list(hits)
    A = pathlib.Path(td) / "assets/fx"
    r1, h1 = run(); api1 = (A / "extracted/page-docs-api.txt").read_text(); lst = (A / "extracted/page-docs-list.txt").read_text()
    slides = (A / "extracted/slides.txt").read_text()
    V["n"] = 2; r2, h2 = run(); api2 = (A / "extracted/page-docs-api.txt").read_text(); slides2 = (A / "extracted/slides.txt").read_text()
    old_kept = any("is 5 seconds" in p.read_text(errors="ignore") for p in A.rglob("*") if p.is_file())
    mtext = (A / "manifest.json").read_text()
res = {
 "F1_http_404_stored_as_extracted": r1["/docs/missing"]["status"] == "extracted" and r1["/docs/missing"]["http_status"] == 404,
 "F2_query_string_pages_overwrite_one_file": r1["/docs/list?page=1"]["extracted_path"] == r1["/docs/list?page=2"]["extracted_path"] and not ("LIST ONE" in lst and "LIST TWO" in lst),
 "F3_same_basename_assets_overwrite_one_file": r1["/w1/slides.txt"]["raw_path"] == r1["/w2/slides.txt"]["raw_path"],
 "F3_surviving_content": slides,
 "F4_robots_disallowed_asset_was_fetched": "/private/secret.txt" in h1,
 "F5_rerun_refetches_every_html_page": all(u in h2 for u in ("/docs/", "/docs/api", "/docs/nonce")),
 "F6_rerun_skips_changed_linked_asset": "/w1/slides.txt" not in h2 and r2["/w1/slides.txt"]["sha256"] == r1["/w1/slides.txt"]["sha256"],
 "F7_changed_page_overwritten_and_old_revision_lost": "is 10 seconds" in api2 and not old_kept,
 "F8_manifest_reports_no_change_signal": "changed" not in mtext and "previous" not in mtext and "etag" not in mtext.lower(),
 "F9_unchanged_text_gets_new_hash_when_html_noise_differs": r1["/docs/nonce"]["sha256"] != r2["/docs/nonce"]["sha256"],
 "F10_code_indentation_lost": "    return 1" not in api1 and "return 1" in api1,
 "F11_heading_structure_lost": "Timeouts" in api1 and "## Timeouts" not in api1}
pathlib.Path(__file__).with_name("results").joinpath("s1.json").write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1))
