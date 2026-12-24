"""S5: load v0.5 DDL and run the reference scenario end to end on the S3 httpx claims. Interpretation verdicts are supplied by hand
(they stand in for an LLM/human); everything after the verdict is deterministic SQL. Usage: python s5_v05_impact_e2e.py"""
import sqlite3, sqlite_vec, json, pathlib
from packaging.specifiers import SpecifierSet as Spec
root = pathlib.Path(__file__).parents[2] / "docs/schemas"; T = "2026-12-23T00:00:00Z"
ix = sqlite3.connect(":memory:"); ix.enable_load_extension(True); sqlite_vec.load(ix); ix.enable_load_extension(False); [ix.executescript((root / f).read_text()) for f in ("index.sql", "index_vec.sql")]
c = sqlite3.connect(":memory:"); c.executescript((root / "state.sql").read_text()); x = c.execute; out = {}
sub = "pkg:pypi/httpx"
x("insert into document(doc_id,kind,origin,title,authority,subject,refresh_policy,last_checked_at,captured_at) values('res_ssl','web','url','HTTPX SSL','primary',?,'weekly',strftime('%Y-%m-%dT%H:%M:%SZ','now'),?)", (sub, T))
for n, v, cause in ((1, "0.27.2", "first_capture"), (2, "0.28.1", "source_changed")):
    x("insert into revision values(?,?,?,?,?,?,?,?,?,?,?)", (f"res_ssl.r{n}", "res_ssl", n, cause, f"b{n}", f"h{n}", "md@1", f"raw/web/res_ssl.r{n}.md", v, None, T))
claims = {"clm-verifystr": "TLS trust path", "clm-cert": "client certificate", "clm-timeout": "timeouts", "clm-http2": "HTTP/2 opt-in"}
for k, name in claims.items():
    comp = "cmp-" + k[4:]
    x("insert into claim(claim_id,page_id,text_sha256,class,subject,applies,updated_at) values(?,?,?,?,?,?,?)", (k, "pg-httpx", "h", "sourced", sub, ">=0.18", T))
    x("insert into claim_evidence(claim_id,rev_id,quote) values(?,?,?)", (k, "res_ssl.r1", "quote"))
    x("insert into competency(competency_id,statement,created_at) values(?,?,?)", (comp, f"Configure {name} in HTTPX", T))
    x("insert into competency_claim values(?,?,'required')", (comp, k))
    x("insert into item(item_id,competency_id,form,prompt,rubric,validator,created_at) values(?,?,'apply','p','r','tests',?)", ("itm-" + k, comp, T))
    x("insert into item_claim values(?,?)", ("itm-" + k, k))
    x("insert into attempt(attempt_id,item_id,item_version,response,outcome,assistance,assistance_basis,grader,purpose,at) values(?,?,1,'code','correct','independent','observed','tests','check',?)", ("att-" + k, "itm-" + k, "2026-01-01T00:00:00Z"))
    x("insert into mastery_event values(?,?,4,'p1','[]')", (comp, "2026-01-01T00:00:00Z"))
x("insert into competency(competency_id,statement,created_at) values('cmp-new','Never assessed',?)", (T,))
for p, v in (("legacy", "0.27.2"), ("service", "0.28.1")):
    x("insert into project values(?,?,?,1,?)", (p, p, "/x", T)); x("insert into project_dependency values(?,?,?,?)", (p, sub, v, "uv.lock"))
before = x("select count(*), group_concat(outcome) from attempt").fetchone()
x("insert into change_event values('chg-1','res_ssl','res_ssl.r1','res_ssl.r2','SSL','signal','deprecated','human','0.28.0','httpx@0.28.0',?)", (T,))
for k, v in (("clm-verifystr", "affected"), ("clm-cert", "affected"), ("clm-timeout", "unaffected"), ("clm-http2", "unaffected")):
    x("insert into claim_impact values('chg-1',?,'affected','llm','model proposal','agent','m',?)", (k, T))
    x("insert into claim_impact values('chg-1',?,?,'human','hand label','user',null,?)", (k, v, T))
versions = [r[0] for r in x("select version from project_dependency where subject=?", (sub,))]
urg = "now" if any(v in Spec(">=0.28.0") for v in versions) else "before_migration"
x("""insert into reassessment(reassessment_id,competency_id,reason,change_id,release_key,target_version,urgency,created_at)
  select 'rea-'||cc.competency_id, cc.competency_id,'external_change',ci.change_id,'httpx@0.28.0','0.28.0',?,? from claim_impact_effective ci join competency_claim cc using(claim_id)
  where ci.verdict='affected' and cc.role='required' and exists(select 1 from mastery_event m where m.competency_id=cc.competency_id and m.level>=2)""", (urg, T))
x("update item set applies='<0.28' where item_id in (select item_id from item_claim join claim_impact_effective using(claim_id) where verdict='affected')")
st = lambda: {r[0]: r[1:] for r in x("select competency_id,demonstrated_level,highest_level,currency from competency_status")}
out["status_after_change"] = st()
out["project_applicability"] = {p: ("affected_now" if v in Spec(">=0.28.0") else "old_claim_still_applies") for p, v in x("select project_id,version from project_dependency")}
x("insert into item values('itm-new','cmp-cert',1,'apply','p2','r','tests','usable','>=0.28',?)", (T,))
ATT = "insert into attempt(attempt_id,item_id,item_version,response,outcome,assistance,assistance_basis,grader,purpose,subject_version,at) values(?,?,1,'c',?,?,?,'tests','reassessment',?,?)"
for a in (("att-hint", "itm-new", "correct", "hinted", "observed", "0.28.1", T), ("att-self", "itm-new", "correct", "independent", "self_report", "0.28.1", T), ("att-nover", "itm-new", "correct", "independent", "observed", None, T), ("att-other", "itm-clm-timeout", "correct", "independent", "observed", "0.28.1", T)): x(ATT, a)
x("insert into attempt(attempt_id,item_id,item_version,response,outcome,assistance,assistance_basis,grader,purpose,subject_version,at) values('att-new','itm-new',1,'c','correct','independent','observed','tests','reassessment','0.28.1',?)", (T,))
def blocked(q):
    try: x(q); return False
    except sqlite3.IntegrityError as e: return str(e)
out["close_refused"] = {a: bool(blocked(f"update reassessment set status='satisfied', satisfied_by='{a}' where competency_id='cmp-cert'")) for a in ("att-hint", "att-self", "att-nover", "att-other")}
out["close_without_attempt_refused"] = bool(blocked("update reassessment set status='satisfied' where competency_id='cmp-cert'"))
out["waive_without_reason_refused"] = bool(blocked("update reassessment set status='waived' where competency_id='cmp-cert'"))
x("update reassessment set status='satisfied', satisfied_by='att-new' where competency_id='cmp-cert'")
out["status_after_reassessment"] = st()
out["history_preserved"] = x("select count(*) from attempt where at<'2026-06'").fetchone()[0] == before[0]
out["grader_rewrite_blocked"] = blocked("update attempt set grader='human', assistance_basis='observed'")
out["replace_blocked"] = blocked("insert or replace into attempt select * from attempt where attempt_id='att-clm-cert'")
out["attempt_delete_blocked"] = blocked("delete from attempt where attempt_id='att-clm-cert'"); out["attempt_rewrite_blocked"] = blocked("update attempt set outcome='incorrect'")
out["revision_update_blocked"] = blocked("update revision set body_sha256='z'"); out["index_ddl_loads"] = True
x("insert into revision select 'res_ssl.r3',doc_id,3,'source_changed',blob_sha256,body_sha256,extractor,'raw/web/res_ssl.r3.md',subject_version,null,observed_at from revision where rev_id='res_ssl.r1'"); out["page_can_return_to_an_old_body"] = True
x("insert into run(run_id,op,actor,started_at,base_commit,workspace) values('run-p','ingest','agent','2026','c','proposal')"); x("insert into run(run_id,op,actor,started_at,base_commit) values('run-m','promote','agent','2026','c')"); out["second_main_writer_blocked"] = bool(blocked("insert into run(run_id,op,actor,started_at,base_commit) values('run-n','ingest','agent','2026','c')"))
x("update document set last_checked_at='2025-01-01'"); out["status_if_source_not_checked"] = st()["cmp-timeout"][2]
assert all(out["close_refused"].values()) and out["close_without_attempt_refused"] and out["waive_without_reason_refused"] and out["grader_rewrite_blocked"] and out["replace_blocked"] and out["second_main_writer_blocked"] and out["status_if_source_not_checked"] == "not_monitored"
assert out["status_after_change"]["cmp-timeout"][2] == "no_known_change" and out["status_after_change"]["cmp-cert"] == (4, 4, "needs_recheck") and out["status_after_change"]["cmp-new"][2] == "never_assessed"
assert out["status_after_reassessment"]["cmp-cert"][2] == "no_known_change" and out["history_preserved"]
print(json.dumps(out, indent=1)); pathlib.Path(__file__).with_name("results").joinpath("s5.json").write_text(json.dumps(out, indent=1))
