"""Which claims wait for a decision of the user because a source changed? One rule: the exact words of a quote are gone. All other changes
need a reader: see comparison.py. Two more rules were removed after a test, because they gave many false alarms."""
import json
import re
from collections import defaultdict
from datetime import UTC, datetime

from ..core import db, forgotten
from ..core.config import Config
from ..core.errors import BrainError
from ..core.ids import precise
from ..core.quotes import Source
from ..core.revisions import read_revision
from .compare import compare

KEY = "candidates"  # revision -> the state of the claims for which it was compared


def evaluate(cfg: Config, c) -> None:
    """Look at each pair of a changed revision and an older claim once. A claim that is written later is compared too."""
    from ..wiki import claims
    commit = claims.synced(c)
    row = c.execute("SELECT value FROM meta WHERE key=?", (KEY,)).fetchone()
    done = json.loads(row[0]) if row else {}
    todo = [r for r in c.execute("""SELECT n.rev_id, n.doc_id, n.seq, o.rev_id AS old FROM revision n JOIN revision o ON o.doc_id=n.doc_id AND o.seq=n.seq-1
                                    WHERE EXISTS (SELECT 1 FROM change_event e WHERE e.to_rev=n.rev_id) ORDER BY n.rowid""").fetchall() if done.get(r["rev_id"]) != commit]
    if not todo:
        return
    known = known_claims(cfg, c)
    for r in todo:
        found = _lost(cfg, c, r, known)
        if found is None:
            continue
        with db.transaction(c):
            for change_id, claim_id, verdict, reason in found:
                c.execute("INSERT INTO claim_impact(change_id,claim_id,verdict,basis,rationale,decided_by,decided_at) VALUES(?,?,?,'rule',?,'brain',?)", (change_id, claim_id, verdict, reason, stamp()))
            done[r["rev_id"]] = commit
            c.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (KEY, json.dumps(done)))


def known_claims(cfg: Config, c) -> list[dict]:
    from ..wiki import claims
    texts = {f["claim_id"]: f["text"] for f in claims.read(cfg, claims.synced(c), quotes=False)}
    out = []
    for r in c.execute("SELECT * FROM claim WHERE state IN ('current','under_review') ORDER BY claim_id").fetchall():
        evidence = c.execute("SELECT v.rev_id, v.doc_id, v.seq, v.rowid AS place, e.quote, d.subject FROM claim_evidence e JOIN revision v USING(rev_id) JOIN document d USING(doc_id) WHERE claim_id=? ORDER BY v.rowid, e.quote", (r["claim_id"],)).fetchall()
        subjects = {r["subject"]} if r["subject"] else {e["subject"] for e in evidence if e["subject"]}
        born = c.execute("SELECT min(at) FROM claim_state_event WHERE claim_id=?", (r["claim_id"],)).fetchone()[0]
        out.append({"id": r["claim_id"], "text": texts.get(r["claim_id"], ""), "applies": r["applies"], "evidence": evidence, "subjects": subjects, "born": born, "place": max((e["place"] for e in evidence), default=None)})
    return out


def _lost(cfg: Config, c, r, known: list[dict]) -> list[tuple[str, str, str, str]] | None:
    """New candidates, and the end of older ones whose words came back. None: a text cannot be read, so try again later."""
    cites = {k["id"]: q for k in known if (q := [e["quote"] for e in k["evidence"] if e["doc_id"] == r["doc_id"] and e["seq"] < r["seq"]])}
    if not cites:
        return []
    try:
        old, new = (read_revision(cfg.vault, cfg.data, x)[1] for x in (r["old"], r["rev_id"]))
    except (BrainError, OSError):
        return None
    before, after, parts = Source(old), Source(new), [(x, Source(x.old)) for x in compare(old, new) if x.old and x.tier != "moved"]
    ids = {}
    for x in c.execute("SELECT change_id, section, tier FROM change_event WHERE to_rev=? ORDER BY rowid", (r["rev_id"],)):
        ids.setdefault((x["section"], x["tier"]), x["change_id"])
    out = []
    for claim, quotes in cites.items():
        gone, form = [], None
        for quote in quotes:
            if before.find(quote) is not None and after.find(quote) is None:  # else it was lost in an earlier revision
                change = next((x for x, text in parts if text.find(quote) is not None), None)
                if change and change.tier == "cosmetic":
                    form = quote
                else:
                    gone.append((ids.get((change.section, change.tier)) if change else None, f"quote_gone: the words \"{quote[:200]}\" are not in the new text"))
        known_already = c.execute("SELECT 1 FROM claim_impact i JOIN change_event e USING(change_id) WHERE i.claim_id=? AND e.to_rev=? AND i.basis='rule'", (claim, r["rev_id"])).fetchone()
        if form and not gone and not known_already:  # without this, a real change in another section would make it look as if nobody had compared the quote
            out.append((next(iter(ids.values())), claim, "unaffected", f"only the form of the words \"{form[:200]}\" changed"))
        if gone and not known_already:
            out.append((gone[0][0] or next(iter(ids.values())), claim, "candidate", "\n".join(dict.fromkeys(text for _, text in gone))))
        if all(after.find(q) is not None for q in quotes):
            for i in c.execute("""SELECT i.change_id FROM claim_impact i JOIN change_event e USING(change_id) JOIN revision v ON v.rev_id=e.to_rev WHERE i.claim_id=? AND v.doc_id=? AND v.seq<?
                                    AND i.basis='rule' GROUP BY i.change_id HAVING max(i.verdict='unaffected')=0""", (claim, r["doc_id"], r["seq"])).fetchall():
                out.append((i[0], claim, "unaffected", f"the words are in the text again since {r['rev_id']}"))
    return out


def waiting(c, private: bool = False) -> dict[str, list[dict]]:
    """Open candidates of each claim: a lost quote, or an alarm of a model. A verdict of a person closes one, except `uncertain`. So does newer evidence."""
    out = defaultdict(list)
    for r in c.execute(f"""SELECT i.claim_id, i.change_id, i.verdict, i.basis, i.rationale, i.model, e.to_rev, e.section, v.doc_id, v.seq, v.rowid AS place, d.sensitivity,
                            (SELECT CASE x.verdict WHEN 'candidate' THEN x.rationale END FROM claim_impact x WHERE x.change_id=i.change_id AND x.claim_id=i.claim_id AND x.basis='rule' ORDER BY x.decided_at DESC LIMIT 1) AS reasons
                          FROM claim_impact_effective i JOIN claim k USING(claim_id) JOIN change_event e USING(change_id) JOIN revision v ON v.rev_id=e.to_rev JOIN document d ON d.doc_id=v.doc_id
                          WHERE k.state IN ('current','under_review') AND NOT {forgotten.gone('v')} ORDER BY v.rowid, i.claim_id"""):
        if r["basis"] == "human" and r["verdict"] != "uncertain" or r["verdict"] == "unaffected" and not r["reasons"]:
            continue
        evidence = c.execute("SELECT v.doc_id, v.seq, v.rowid FROM claim_evidence e JOIN revision v USING(rev_id) WHERE e.claim_id=?", (r["claim_id"],)).fetchall()
        seqs = [x[1] for x in evidence if x[0] == r["doc_id"]]
        if min(seqs) >= r["seq"] if seqs else max((x[2] for x in evidence), default=0) >= r["place"]:
            continue
        hidden = r["sensitivity"] == "private" and not private
        one = {"change_id": r["change_id"], "to_rev": r["to_rev"], "section": "(hidden)" if hidden else r["section"], "reasons": [x.partition(":")[0] if hidden else x for x in (r["reasons"] or "").split("\n") if x]}
        if r["basis"] != "rule":
            one["opinion"] = {"verdict": r["verdict"], "by": r["model"] or "user", "rationale": "(hidden)" if hidden else r["rationale"]}
        out[r["claim_id"]].append(one)
    return out


def only_words(rows: list[dict]) -> bool:
    """Is only the text of a quote gone, and did a model that read each of these changes say that the claim is still correct? Such an alarm is
    seldom right, so it is shown after the others. It stays open: only the user closes it."""
    return bool(rows) and all(x.get("opinion", {}).get("verdict") == "unaffected" for x in rows)


def judged(c, claim_id: str, doc_id: str, seq: int) -> bool:
    """Did the rule or a person already treat what happened to this source after this evidence? Only changes of form need no candidate."""
    rows = c.execute("""SELECT e.tier, EXISTS (SELECT 1 FROM claim_impact i JOIN change_event x USING(change_id) WHERE i.claim_id=?1 AND x.to_rev=e.to_rev AND i.basis<>'llm') AS seen
                        FROM change_event e JOIN revision v ON v.rev_id=e.to_rev WHERE v.doc_id=?2 AND v.seq>?3""", (claim_id, doc_id, seq)).fetchall()
    return any(r["seen"] for r in rows) or all(r["tier"] == "cosmetic" for r in rows)


def decide(cfg: Config, key: str, verdict: str, reason: str, version: str | None = None) -> dict:
    """The verdict of the user for all open candidates of a claim."""
    from ..wiki import claims
    from . import recheck
    from .changes import update
    impact, reason = None, " ".join(reason.split())
    if not reason:
        raise BrainError("USAGE", "--reason is empty")
    if version and (verdict != "affected" or not re.fullmatch(r"v?\d+(\.\d+)*\S*", version)):
        raise BrainError("USAGE", "--since needs the verdict `affected` and a version, for example 0.28.0")
    c = db.open_state(cfg.state)
    try:
        update(cfg, c)
        if not c.execute("SELECT 1 FROM claim WHERE claim_id=?", (key,)).fetchone():
            raise BrainError("CLAIM_UNKNOWN", f"No claim {key[:40]}", "List them with: brain claim list")
        with db.transaction(c):
            rows = waiting(c, private=True).get(key, [])
            if not rows:
                raise BrainError("NO_CANDIDATE", f"No source change waits for a verdict on {key}", "List them with: brain claim list --recheck", 4)
            at = precise()
            for r in rows:
                c.execute("INSERT INTO claim_impact(change_id,claim_id,verdict,basis,rationale,decided_by,decided_at) VALUES(?,?,?,'human',?,'user',?)", (r["change_id"], key, verdict, reason, at))
            if verdict == "affected":
                change = rows[-1]["change_id"] if version else recheck.newest(c, [r["change_id"] for r in rows])
                claims.review(c, key, change)
                if version:
                    c.execute("UPDATE change_event SET effective_version=? WHERE change_id=?", (version, change))
                impact = recheck.opened_by(c, key, change, at)
    finally:
        c.close()
    return claims.report(cfg, only=key) | ({"impact": impact} if impact else {})


def stamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
