"""S7: prototype of mastery policy p1, run end to end through state.sql. Shows that the rules can be satisfied and that assisted,
self-reported, same-day or just-taught evidence cannot reach level 4. NOT a validation of the levels. Usage: python s7_mastery_policy.py"""
import sqlite3, json, pathlib, random
from datetime import datetime, timedelta
sql = (pathlib.Path(__file__).parents[2] / "docs/schemas/state.sql").read_text(); D0 = datetime(2026, 1, 1, 9)
PROD = {"derive", "apply", "debug", "design"}; TEACHING = {"study", "socratic", "onboard", "relearn"}
hrs = lambda a, b: (datetime.fromisoformat(a) - datetime.fromisoformat(b)).total_seconds() / 3600
def level(c, comp):
    rows = [dict(r) for r in c.execute("""select a.*, i.form, s.mode from attempt_effective a join item i using(item_id) left join session s using(session_id)
        where i.competency_id=? and a.final_outcome<>'void' and i.validity<>'invalid' order by a.at""", (comp,))]
    if not rows: return None
    taught = [r[0] for r in c.execute("select at from intervention where competency_id=? order by at", (comp,))]
    logged = {r[0] for r in c.execute("select session_id from intervention where competency_id=?", (comp,))}
    ext = [r[0] for r in c.execute("select created_at from reassessment where competency_id=? and reason='external_change'", (comp,))]
    def gap(a):                                       # hours since teaching. Fails closed.
        if a["mode"] is None or (a["mode"] in TEACHING and a["session_id"] not in logged): return -1
        prev = [t for t in taught if t <= a["at"]]
        prev += [r["at"] for r in rows if r["mode"] in TEACHING and r["session_id"] not in logged and r["at"] <= a["at"]]
        return hrs(a["at"], max(prev)) if prev else 1e9
    ok = [a for a in rows if a["final_outcome"] == "correct"]
    ind = [a for a in ok if a["assistance"] == "independent" and a["assistance_basis"] == "observed" and a["form"] != "mcq"]
    lv = 0
    if ok or any(a["final_outcome"] == "partial" for a in rows): lv = 1
    if any(a["form"] != "mcq" and a["assistance"] != "ai_produced" for a in ok): lv = 2
    if ind or any(a["form"] in PROD and a["assistance"] in ("independent", "open_book", "hinted") for a in ok): lv = 3
    if len({a["item_id"] for a in ind}) >= 2 and len({a["at"][:10] for a in ind}) >= 2 and any(gap(a) >= 24 for a in ind) and any(a["form"] in PROD and a["objective_grade"] for a in ind): lv = 4
    if lv == 4 and {"teach", "transfer"} <= {a["form"] for a in ind} and any(gap(a) >= 168 for a in ind if a["form"] in ("teach", "transfer")): lv = 5
    capped = False                                    # an independent error caps the level until a production item is solved alone
    for a in rows:
        probe = a["purpose"] == "reassessment" and any(t <= a["at"] for t in ext)     # an outdated answer to a changed rule is not a lost skill
        if a["assistance"] == "independent" and a["final_outcome"] == "incorrect" and a["final_error_kind"] != "slip" and not probe: capped = True
        elif a in ind and a["form"] in PROD: capped = False
    return min(lv, 3) if capped else lv
def run(hist, taught=(), basis="observed", mode="exam", ext=None, purpose="check"):
    c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row; c.executescript(sql); at = lambda h: (D0 + timedelta(hours=h)).isoformat()
    c.execute("insert into competency(competency_id,statement,created_at) values('k','s','2026')")
    for h in taught: c.execute("insert into intervention values(?,'k',null,'m','r',null,1,?)", (f"i{h}", at(h)))
    if ext is not None: c.execute("insert into reassessment(reassessment_id,competency_id,reason,urgency,created_at) values('r','k','external_change','now',?)", (at(ext),))
    for n, (hour, form, out, asst, grader, *e) in enumerate(hist):
        if mode: c.execute("insert into session(session_id,mode,started_at) values(?,?,?)", (f"s{n}", mode, at(hour)))
        c.execute("insert into item values(?,'k',1,?,'p','r','key','usable',null,'2026')", (f"q{n}", form))
        p = purpose if ext is not None and hour >= ext else "check"
        c.execute("insert into attempt(attempt_id,session_id,item_id,item_version,response,outcome,assistance,assistance_basis,error_kind,grader,purpose,at) values(?,?,?,1,'x',?,?,?,?,?,?,?)", (f"a{n}", f"s{n}" if mode else None, f"q{n}", out, asst, basis, (e or [None])[0], grader, p, at(hour)))
    return level(c, "k")
I, C, W = "independent", "correct", "incorrect"; L4 = [(30, "apply", C, I, "tests"), (60, "explain", C, I, "llm")]
cases = {
 "no attempts -> not assessed": (run([]), None),
 "50 correct multiple-choice answers -> 1": (run([(24 * i, "mcq", C, I, "key") for i in range(50)]), 1),
 "10 hinted code tasks over 10 days -> 3": (run([(24 * i, "apply", C, "hinted", "tests") for i in range(10)]), 3),
 "AI-produced passing code -> 1": (run([(24 * i, "apply", C, "ai_produced", "tests") for i in range(5)]), 1),
 "two independent successes on the same day -> 3": (run([(1, "apply", C, I, "tests"), (2, "explain", C, I, "llm")]), 3),
 "right after teaching, two days, never delayed -> 3": (run([(1, "apply", C, I, "tests"), (25, "explain", C, I, "llm")], taught=(0, 24)), 3),
 "same, but the teaching was not recorded -> 3": (run([(1, "apply", C, I, "tests"), (25, "explain", C, I, "llm")], mode="socratic"), 3),
 "no session record -> 3": (run(L4, mode=None), 3),
 "two days, delayed, objective -> 4": (run(L4, taught=(0,)), 4),
 "same but graded only by an LLM -> 3": (run([(30, "apply", C, I, "llm"), (60, "explain", C, I, "llm")], taught=(0,)), 3),
 "level 4 then independent failure -> 3": (run(L4 + [(90, "debug", W, I, "tests", "misconception")]), 3),
 "then a correct multiple-choice answer -> still 3": (run(L4 + [(90, "debug", W, I, "tests", "misconception"), (120, "mcq", C, I, "key")]), 3),
 "then an independent production success -> 4": (run(L4 + [(90, "debug", W, I, "tests", "misconception"), (120, "debug", C, I, "tests")]), 4),
 "level 4 then careless slip -> 4": (run(L4 + [(90, "debug", W, I, "tests", "slip")]), 4),
 "level 4, source changes, old answer in the probe -> 4": (run(L4 + [(90, "apply", W, I, "tests", "gap")], ext=80, purpose="reassessment"), 4),
 "self-reported independent work over 10 days -> 3": (run([(24 * i, "apply", C, I, "tests") for i in range(10)], basis="self_report"), 3),
 "teach and transfer just after teaching -> 4": (run([(30, "apply", C, I, "tests"), (201, "teach", C, I, "human"), (202, "transfer", C, I, "tests")], taught=(0, 200)), 4),
 "teach and transfer, a week later -> 5": (run([(200, "apply", C, I, "tests"), (230, "teach", C, I, "human"), (260, "transfer", C, I, "tests")], taught=(0,)), 5)}
rnd = random.Random(1); worst = 0
for _ in range(300):
    worst = max(worst, run([(rnd.randrange(2000), rnd.choice(["mcq", "recall", "explain", "apply", "debug", "teach", "transfer"]), C, rnd.choice(["open_book", "hinted", "guided", "ai_produced"]), rnd.choice(["tests", "llm", "human"])) for _ in range(12)]) or 0)
out = {k: {"got": a, "expected": b, "ok": a == b} for k, (a, b) in cases.items()} | {"max_level_from_300_random_assisted_only_histories": worst}
print(json.dumps(out, indent=1)); pathlib.Path(__file__).with_name("results").joinpath("s7.json").write_text(json.dumps(out, indent=1))
assert all(v["ok"] for v in out.values() if isinstance(v, dict)) and worst <= 3
