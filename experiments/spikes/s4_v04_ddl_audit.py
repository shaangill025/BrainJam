"""S4: load the v0.4 DDL verbatim and exercise the merge rule. Usage: python s4_v04_ddl_audit.py <v0.4 spec.md>"""
import re, sys, sqlite3, sqlite_vec, json, pathlib
sql = re.search(r"```sql\n(.*?)```", open(sys.argv[1]).read(), re.S).group(1)
c = sqlite3.connect(":memory:"); c.enable_load_extension(True); sqlite_vec.load(c); c.enable_load_extension(False); c.executescript(sql)
N = "2026-01-01T00:00:00Z"; res = {"ddl_loads": True, "sqlite": sqlite3.sqlite_version}
def doc(i, h, cap=N): c.execute("insert into documents(doc_id,layer,origin,status,doc_type,body_hash,captured_at,updated_at) values(?,?,?,?,?,?,?,?)", (i, "raw", "xarchive", "indexed", "x", h, cap, N))
doc("x_1", "sha256:same"); doc("x_2", "sha256:same", "2026-02-01T00:00:00Z")  # two different authors both post "This."
dup = c.execute("select body_hash,count(*) from documents group by body_hash having count(*)>1").fetchall()
res["distinct_posts_with_equal_text_would_merge"] = bool(dup)
c.execute("delete from documents where doc_id='x_2'")
res["citation_to_loser_resolvable_after_merge"] = c.execute("select count(*) from documents where doc_id='x_2'").fetchone()[0] > 0 or c.execute("select count(*) from url_aliases where doc_id='x_2'").fetchone()[0] > 0
tabs = [r[0] for r in c.execute("select name from sqlite_master where type='table'")]
res["has_revision_table"] = any("revision" in t for t in tabs); res["has_citation_table"] = any("citation" in t or "claim" in t for t in tabs)
c.execute("insert into jobs(doc_id,stage,payload_json,created_at,updated_at) values('x_1','fetch','{}',?,?)", (N, N))
try: c.execute("insert into jobs(doc_id,stage,payload_json,created_at,updated_at) values('x_1','fetch','{\"refresh\":1}',?,?)", (N, N)); res["second_fetch_job_allowed"] = True
except sqlite3.IntegrityError as e: res["second_fetch_job_allowed"] = False; res["second_fetch_error"] = str(e)
print(json.dumps(res, indent=1)); pathlib.Path(__file__).with_name("results").joinpath("s4.json").write_text(json.dumps(res, indent=1))
