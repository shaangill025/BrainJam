"""S2: sqlite-vec exact scan, IN(...) pre-filter, over-fetch and FTS5 latency. Synthetic unit vectors (latency only, not relevance).
Usage: python s2_vec_bench.py <n_chunks>"""
import sqlite3, sqlite_vec, numpy as np, time, sys, json, os, tempfile, pathlib
n = int(sys.argv[1]); D = 384; rng = np.random.default_rng(7)
d = tempfile.mkdtemp(); f = os.path.join(d, "b.sqlite"); c = sqlite3.connect(f)
c.enable_load_extension(True); sqlite_vec.load(c); c.enable_load_extension(False); c.execute("pragma journal_mode=wal")
c.execute("create virtual table v using vec0(chunk_id integer primary key, embedding float[384] distance_metric=cosine)")
c.execute("create virtual table t using fts5(raw_text, tokenize='porter unicode61')")
words = np.array([f"w{i}" for i in range(20000)]); p = 1 / np.arange(1, 20001); p /= p.sum()
t0 = time.perf_counter()
for s in range(0, n, 5000):
    m = min(5000, n - s); X = rng.standard_normal((m, D), dtype=np.float32); X /= np.linalg.norm(X, axis=1, keepdims=True)
    c.executemany("insert into v values(?,?)", ((s + i + 1, X[i].tobytes()) for i in range(m)))
    W = rng.choice(words, size=(m, 220), p=p); c.executemany("insert into t(rowid,raw_text) values(?,?)", ((s + i + 1, " ".join(W[i])) for i in range(m)))
c.commit(); ins = time.perf_counter() - t0
Q = rng.standard_normal((40, D), dtype=np.float32); Q /= np.linalg.norm(Q, axis=1, keepdims=True)
def lat(fn, k=40):
    fn(0); xs = []
    for i in range(k): a = time.perf_counter(); fn(i); xs.append((time.perf_counter() - a) * 1e3)
    return {"p50_ms": round(float(np.percentile(xs, 50)), 2), "p95_ms": round(float(np.percentile(xs, 95)), 2)}
out = {"n": n, "insert_s": round(ins, 1), "db_mb": round(os.path.getsize(f) / 1e6, 1), "knn50": lat(lambda i: c.execute("select chunk_id from v where embedding match ? and k=50", (Q[i].tobytes(),)).fetchall())}
c.execute("create temp table sel(id integer primary key)"); c.executemany("insert into sel values(?)", [(int(x) + 1,) for x in rng.choice(n, n // 100, replace=False)])
pre = lambda i: c.execute("select chunk_id from v where embedding match ? and k=50 and chunk_id in (select id from sel)", (Q[i].tobytes(),)).fetchall()
over = lambda i: c.execute("select x.chunk_id from (select chunk_id from v where embedding match ? and k=500) x join sel on sel.id=x.chunk_id limit 50", (Q[i].tobytes(),)).fetchall()
out["prefilter_1pct"] = lat(pre) | {"rows": len(pre(0))}; out["overfetch500_1pct"] = lat(over) | {"rows": len(over(0))}
fq = [" OR ".join(rng.choice(words[50:5000], 4)) for _ in range(40)]
out["fts_top50"] = lat(lambda i: c.execute("select rowid from t where t match ? order by bm25(t) limit 50", (fq[i],)).fetchall())
print(json.dumps(out)); pathlib.Path(__file__).with_name("results").joinpath(f"s2_{n}.json").write_text(json.dumps(out, indent=1))
import shutil; shutil.rmtree(d)
