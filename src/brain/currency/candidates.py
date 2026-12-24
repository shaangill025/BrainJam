"""Which claims can a source change affect? Rules name candidates and give the reason. They never decide: a person does, and a model can propose.

Three rules: the quote of the claim is gone; a number, code or a strong word changed in the section of the quote; a new changelog entry
names an identifier of the claim."""
import json
from collections import defaultdict
from datetime import UTC, datetime

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.quotes import Source
from ..core.revisions import read_revision
from .changelog import identifiers, is_changelog, named, new_entries, outside
from .compare import compare

KEY = "candidates"  # revision -> the state of the claims for which it was compared


def evaluate(cfg: Config, c) -> None:
    """Look at each pair of a changed revision and an older claim once. A claim that is written later is compared too."""
    from ..wiki import claims
    commit = claims.synced(c)
    row = c.execute("SELECT value FROM meta WHERE key=?", (KEY,)).fetchone()
    done = json.loads(row[0]) if row else {}
    todo = [r for r in c.execute("""SELECT n.rev_id, n.doc_id, n.seq, n.rowid AS place, n.observed_at, o.rev_id AS old, d.kind, d.title, d.canonical_url, d.subject FROM revision n
                                    JOIN revision o ON o.doc_id=n.doc_id AND o.seq=n.seq-1 JOIN document d ON d.doc_id=n.doc_id
                                    WHERE EXISTS (SELECT 1 FROM change_event e WHERE e.to_rev=n.rev_id) ORDER BY n.rowid""").fetchall() if done.get(r["rev_id"]) != commit]
    if not todo:
        return
    known = _claims(cfg, c, commit)
    for r in todo:
        found, back = _candidates(cfg, c, r, known)
        with db.transaction(c):
            for change_id, claim_id in back:
                c.execute("INSERT INTO claim_impact(change_id,claim_id,verdict,basis,rationale,decided_by,decided_at) VALUES(?,?,'unaffected','rule',?,'brain',?)", (change_id, claim_id, f"the words are in the text again since {r['rev_id']}", _stamp()))
            for change_id, claim_id, reasons in found or []:
                if not c.execute("SELECT 1 FROM claim_impact i JOIN change_event e USING(change_id) WHERE i.claim_id=? AND e.to_rev=?", (claim_id, r["rev_id"])).fetchone():
                    c.execute("INSERT INTO claim_impact(change_id,claim_id,verdict,basis,rationale,decided_by,decided_at) VALUES(?,?,'candidate','rule',?,'brain',?)", (change_id, claim_id, "\n".join(reasons), _stamp()))
            if found is not None:
                done[r["rev_id"]] = commit
                c.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (KEY, json.dumps(done)))


def _claims(cfg: Config, c, commit: str) -> list[dict]:
    from ..wiki import claims
    texts = {f["claim_id"]: f["text"] for f in claims.read(cfg, commit, quotes=False)}
    out = []
    for r in c.execute("SELECT * FROM claim WHERE state IN ('current','under_review') ORDER BY claim_id").fetchall():
        evidence = c.execute("SELECT v.doc_id, v.seq, v.rowid AS place, e.quote, d.subject FROM claim_evidence e JOIN revision v USING(rev_id) JOIN document d USING(doc_id) WHERE claim_id=? ORDER BY v.rowid, e.quote", (r["claim_id"],)).fetchall()
        subjects = {r["subject"]} if r["subject"] else {e["subject"] for e in evidence if e["subject"]}
        born = c.execute("SELECT min(at) FROM claim_state_event WHERE claim_id=?", (r["claim_id"],)).fetchone()[0]
        out.append({"id": r["claim_id"], "applies": r["applies"], "evidence": evidence, "subjects": subjects, "born": born, "place": max((e["place"] for e in evidence), default=None),
                    "text": "\n".join([texts.get(r["claim_id"], ""), *(e["quote"] for e in evidence)])})
    return out


def _candidates(cfg: Config, c, r, known: list[dict]) -> tuple[list[tuple[str, str, list[str]]] | None, list[tuple[str, str]]]:
    """The new candidates, and the older ones that are over because the lost words came back. None: a text cannot be read, so try again later."""
    cites = {k["id"]: [e["quote"] for e in k["evidence"] if e["doc_id"] == r["doc_id"] and e["seq"] < r["seq"]] for k in known}
    log = is_changelog(r["kind"], r["title"], r["canonical_url"])
    # a claim that already rests on something newer than this entry was written with it in view
    about = [k for k in known if log and (cites[k["id"]] or r["subject"] and r["subject"] in k["subjects"]) and (k["place"] < r["place"] if k["place"] else k["born"] < r["observed_at"])]
    if not about and not any(cites.values()):
        return [], []
    try:
        old, new = (read_revision(cfg.vault, cfg.data, x)[1] for x in (r["old"], r["rev_id"]))
    except (BrainError, OSError):
        return None, []
    changes, before, after = compare(old, new), Source(old), Source(new)
    rows = c.execute("SELECT change_id, section, tier FROM change_event WHERE to_rev=? ORDER BY rowid", (r["rev_id"],)).fetchall()
    ids = {(x["section"], x["tier"]): x["change_id"] for x in reversed(rows)}
    reasons, place = defaultdict(list), {}

    def add(claim, change, text):
        place.setdefault(claim, ids.get((change.section, change.tier)) if change else None)
        reasons[claim].append(text)
    parts = [(x, Source(x.old)) for x in changes if x.old and x.tier != "moved"]
    for k in known:
        for quote in cites[k["id"]]:
            if before.find(quote) is None:
                continue  # it was lost in an earlier revision
            gone, change = after.find(quote) is None, next((x for x, text in parts if text.find(quote) is not None), None)
            if gone and not (change and change.tier == "cosmetic"):
                add(k["id"], change, f"quote_gone: the words \"{quote[:200]}\" are not in the new text")
            elif not gone and change and change.tier == "signal":
                add(k["id"], change, f"section_signal: a number, code or a strong word changed in \"{change.section}\", the section of the quote")
    if about:
        fresh = new_entries(old, new)
        for e in fresh:
            change = next((x for x in changes if e.text in x.new), None)
            if e.version and change and (key := ids.get((change.section, change.tier))):
                c.execute("UPDATE change_event SET effective_version=? WHERE change_id=? AND effective_version IS NULL", (e.version, key))
        for k in about:
            sure, looks = identifiers(k["text"], r["subject"])
            for e in fresh:
                if not outside(k["applies"], e.version) and (names := named(e, sure, looks)):
                    add(k["id"], next((x for x in changes if e.text in x.new), None), f"changelog_term: {', '.join(names[:5])}{f' in {e.version}' if e.version else ''}: \"{e.flat[:300]}\"")
    back = [(i["change_id"], k["id"]) for k in known if cites[k["id"]] and all(after.find(q) is not None for q in cites[k["id"]])
            for i in c.execute("""SELECT i.change_id, i.rationale FROM claim_impact_effective i JOIN change_event e USING(change_id) JOIN revision v ON v.rev_id=e.to_rev
                                  WHERE i.claim_id=? AND v.doc_id=? AND v.seq<? AND i.basis='rule' AND i.verdict='candidate'""", (k["id"], r["doc_id"], r["seq"])).fetchall()
            if all(x.startswith("quote_gone") for x in i["rationale"].split("\n"))]
    return [(place[key] or rows[0]["change_id"], key, list(dict.fromkeys(text))[:5]) for key, text in reasons.items()], back


def waiting(c, private: bool = False) -> dict[str, list[dict]]:
    """Open candidates of each claim. A verdict of a person closes one, except `uncertain`. So does newer evidence from the same source."""
    out = defaultdict(list)
    for r in c.execute("""SELECT i.claim_id, i.change_id, i.verdict, i.basis, i.rationale, i.model, e.to_rev, e.section, e.effective_version, v.doc_id, v.seq, d.sensitivity,
                            (SELECT x.rationale FROM claim_impact x WHERE x.change_id=i.change_id AND x.claim_id=i.claim_id AND x.basis='rule' AND x.verdict='candidate' LIMIT 1) AS reasons
                          FROM claim_impact_effective i JOIN claim k USING(claim_id) JOIN change_event e USING(change_id) JOIN revision v ON v.rev_id=e.to_rev JOIN document d ON d.doc_id=v.doc_id
                          WHERE k.state IN ('current','under_review') AND i.basis||i.verdict NOT IN ('ruleunaffected','humanunaffected','humanaffected') ORDER BY v.rowid, i.claim_id"""):
        seqs = [x[0] for x in c.execute("SELECT v.seq FROM claim_evidence e JOIN revision v USING(rev_id) WHERE e.claim_id=? AND v.doc_id=?", (r["claim_id"], r["doc_id"]))]
        if seqs and min(seqs) >= r["seq"]:
            continue
        hidden = r["sensitivity"] == "private" and not private
        one = {"change_id": r["change_id"], "to_rev": r["to_rev"], "section": "(hidden)" if hidden else r["section"], "effective_version": r["effective_version"],
               "reasons": [x.partition(":")[0] if hidden else x for x in (r["reasons"] or "").split("\n")]}
        if r["basis"] != "rule":
            one["opinion"] = {"verdict": r["verdict"], "by": r["model"] or "user", "rationale": r["rationale"]}
        out[r["claim_id"]].append(one)
    return out


def judged(c, claim_id: str, doc_id: str, seq: int) -> bool:
    """Did the rules or a person already treat what happened to this source after this evidence? Only changes of form need no candidate."""
    rows = c.execute("""SELECT e.tier, EXISTS (SELECT 1 FROM claim_impact i JOIN change_event x USING(change_id) WHERE i.claim_id=?1 AND x.to_rev=e.to_rev) AS seen
                        FROM change_event e JOIN revision v ON v.rev_id=e.to_rev WHERE v.doc_id=?2 AND v.seq>?3""", (claim_id, doc_id, seq)).fetchall()
    return any(r["seen"] for r in rows) or all(r["tier"] == "cosmetic" for r in rows)


def decide(cfg: Config, key: str, verdict: str, reason: str, model: str | None = None) -> dict:
    """Record a verdict for all open candidates of a claim. With `model` it is only a proposal, and the claim stays in the list."""
    from ..wiki import claims
    from .changes import update
    reason = " ".join(reason.split())
    if not reason:
        raise BrainError("USAGE", "--reason is empty")
    c = db.open_state(cfg.state)
    try:
        update(cfg, c)
        if not c.execute("SELECT 1 FROM claim WHERE claim_id=?", (key,)).fetchone():
            raise BrainError("CLAIM_UNKNOWN", f"No claim {key[:40]}", "List them with: brain claim list")
        with db.transaction(c):
            rows = waiting(c, private=True).get(key, [])
            if not rows:
                raise BrainError("NO_CANDIDATE", f"No source change waits for a verdict on {key}", "List them with: brain claim list --recheck", 4)
            for r in rows:
                c.execute("INSERT INTO claim_impact(change_id,claim_id,verdict,basis,rationale,decided_by,model,decided_at) VALUES(?,?,?,?,?,?,?,?)",
                          (r["change_id"], key, verdict, "llm" if model else "human", reason, "agent" if model else "user", model, _stamp()))
            if verdict == "affected" and not model:
                claims.review(c, key, rows[-1]["change_id"])
    finally:
        c.close()
    return claims.report(cfg, only=key)


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
