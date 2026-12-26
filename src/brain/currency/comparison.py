"""The comparison of claims with new revisions. `brain` calls no model. It gives an agent the changed sections and the claims that they can
affect, and it checks and stores the answers as proposals. The user decides.

A test on real releases chose this method: see experiments/claim-rules/MODEL.md."""
import difflib
import hashlib
import json
from pathlib import Path

from ..core import db
from ..core.config import Config
from ..core.errors import BrainError
from ..core.quotes import Source, check_length
from ..core.revisions import read_revision
from . import candidates
from .compare import compare

CHANGED = ("prose", "signal", "added", "removed")
VERDICTS = ("affected", "unaffected", "uncertain")
AROUND = 3  # lines without a change that stay before and after each changed line


def pending(cfg: Config, c) -> dict[str, dict]:
    """For each package, or source without one: the new revisions, and which claims were not compared with them yet."""
    known, out = candidates.known_claims(cfg, c), {}
    seen = {(r[0], r[1]) for r in c.execute("SELECT i.claim_id, e.to_rev FROM claim_impact i JOIN change_event e USING(change_id) WHERE i.basis<>'rule'")}
    for r in c.execute("""SELECT n.rev_id, n.doc_id, n.seq, n.rowid AS place, n.observed_at, o.rev_id AS old, d.title, d.canonical_url, d.subject, d.sensitivity FROM revision n
                          JOIN revision o ON o.doc_id=n.doc_id AND o.seq=n.seq-1 JOIN document d ON d.doc_id=n.doc_id
                          WHERE EXISTS (SELECT 1 FROM change_event e WHERE e.to_rev=n.rev_id AND e.section IS NOT NULL AND e.tier IN ('prose','signal','added','removed')) ORDER BY n.rowid""").fetchall():
        about = [k for k in known if (k["id"], r["rev_id"]) not in seen and _about(k, r)]
        if about:
            group = out.setdefault(r["subject"] or r["doc_id"], {"revisions": [], "claims": {}})
            group["revisions"].append((r, [k["id"] for k in about]))
            group["claims"].update({k["id"]: k for k in about})
    return out


def _about(k: dict, r) -> bool:
    """A claim that already rests on this revision, or on something newer, was written with it in view."""
    cited = [e["seq"] for e in k["evidence"] if e["doc_id"] == r["doc_id"]]
    if cited:
        return min(cited) < r["seq"]
    return bool(r["subject"] and r["subject"] in k["subjects"]) and (k["place"] < r["place"] if k["place"] else k["born"] < r["observed_at"])


def task(cfg: Config, name: str | None = None, private: bool = False) -> dict:
    from .changes import find, update
    c = db.open_state(cfg.state)
    try:
        update(cfg, c)
        groups = pending(cfg, c)
        if name and name not in groups:
            doc = find(c, name) if not name.startswith("pkg:") else None
            name = next((g for g, x in groups.items() if any(r["doc_id"] == doc for r, _ in x["revisions"])), name)
        made = {g: _task(cfg, g, x, private) for g, x in groups.items() if not name or g == name}
        # a package that has only hidden texts must not stand before one that can be compared
        first = next((t for t in made.values() if t["claims"]), next(iter(made.values()), None))
        empty = {"contract": "ComparisonTask/1", "ok": True, "task": None, "about": name, "changes": [], "claims": [], "hidden": []}
        return (first or empty) | {"other": [g for g in groups if g != (first or empty)["about"]]}
    finally:
        c.close()


def shorten(old: str, new: str) -> tuple[str, str, bool]:
    """Both texts without the long parts that are equal in them. A line shows how many were left out, so nobody takes the rest for the complete section."""
    if not old or not new:
        return old, new, False
    a, b = old.split("\n"), new.split("\n")
    blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    left, right, cut = [], [], False
    for n, (kind, i, j, k, m) in enumerate(blocks):
        first, last = 0 if n == 0 else AROUND, 0 if n == len(blocks) - 1 else AROUND
        if kind == "equal" and (gone := j - i - first - last) > 1:
            part = [*a[i:i + first], f"[{gone} lines without a change are not shown]", *a[j - last:j]]
            left += part
            right += part
            cut = True
        else:
            left += a[i:j]
            right += b[k:m]
    return "\n".join(left), "\n".join(right), cut


def _task(cfg: Config, about: str, group: dict, private: bool) -> dict:
    changes, hidden, pairs = [], [], []
    for r, ids in group["revisions"]:
        found = None
        if r["sensitivity"] != "private" or private:
            try:
                found = compare(*(read_revision(cfg.vault, cfg.data, r[k])[1] for k in ("old", "rev_id")))
            except (BrainError, OSError):
                pass  # the text is not on this computer
        if found is None:
            hidden.append(r["rev_id"])
            continue
        pairs += [(r["rev_id"], i) for i in ids]
        changes.append({"to_rev": r["rev_id"], "from_rev": r["old"], "title": r["title"], "url": r["canonical_url"],
                        "sections": [{"section": x.section, "tier": x.tier, **dict(zip(("untrusted_old", "untrusted_new", "cut"), shorten(x.old, x.new)))} for x in found if x.section and x.tier in CHANGED]})
    used = {i for _, i in pairs}
    claims = [{"claim_id": i, "text": k["text"], "applies": k["applies"], "quotes": [{"rev_id": e["rev_id"], "quote": e["quote"]} for e in k["evidence"]]} for i, k in sorted(group["claims"].items()) if i in used]
    mark = hashlib.sha256(json.dumps([about, sorted(pairs), [(x["claim_id"], x["text"]) for x in claims]]).encode()).hexdigest()[:16]
    return {"contract": "ComparisonTask/1", "ok": True, "task": mark if pairs else None, "about": about, "changes": changes, "claims": claims, "hidden": hidden}


def propose(cfg: Config, file: Path, model: str) -> dict:
    """Store the answers of a model. All or nothing: a claim without an answer would look as if it was safe."""
    from .changes import update
    try:
        given = json.loads(file.read_text(encoding="utf-8"))
        answers = given["verdicts"]
        mark = given["task"]
        if given.get("contract") != "ComparisonResult/1" or not isinstance(answers, list) or not all(isinstance(x, dict) for x in answers):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise BrainError("ANSWER_INVALID", f"{file} is not a ComparisonResult/1 file", 'Example: {"contract": "ComparisonResult/1", "task": "…", "verdicts": [{"claim_id": "clm-…", "verdict": "unaffected", "reason": "…"}]}')
    if not model.strip():
        raise BrainError("USAGE", "--model is empty")
    c = db.open_state(cfg.state)
    try:
        update(cfg, c)
        groups = pending(cfg, c)
        fits = ((x, t) for g, x in groups.items() for private in (False, True) if (t := _task(cfg, g, x, private))["task"] == mark and mark)
        group, now = next(fits, (None, None))
        if not now:
            raise BrainError("TASK_CHANGED", "The claims or the sources changed since this task was made, or its answers are stored already", "Make a new task: brain change compare", 4)
        checked = _check(now, answers)
        with db.transaction(c):
            for r, ids in group["revisions"]:
                if r["rev_id"] in now["hidden"]:
                    continue
                rows = c.execute("SELECT change_id, section, tier FROM change_event WHERE to_rev=? ORDER BY rowid", (r["rev_id"],)).fetchall()
                for i in ids:
                    x, section = checked[i]
                    here = x["verdict"] != "unaffected" and x.get("rev") == r["rev_id"]
                    lost = c.execute("SELECT i.change_id FROM claim_impact i JOIN change_event e USING(change_id) WHERE i.claim_id=? AND e.to_rev=? AND i.basis='rule' LIMIT 1", (i, r["rev_id"])).fetchone()
                    key = lost[0] if lost else next((e["change_id"] for e in rows if here and e["section"] == section), rows[0]["change_id"])
                    reason = " ".join(x["reason"].split()) + (f" \"{x['quote']}\"" if here and x.get("quote") else "")
                    c.execute("INSERT INTO claim_impact(change_id,claim_id,verdict,basis,rationale,decided_by,model,decided_at) VALUES(?,?,?,'llm',?,'agent',?,?)",
                              (key, i, x["verdict"] if here or x["verdict"] == "unaffected" else "unaffected", reason if here or x["verdict"] == "unaffected" else f"see {x['rev']}", model.strip(), candidates.stamp()))
        by = {v: sorted(i for i, (x, _) in checked.items() if x["verdict"] == v) for v in VERDICTS}
        return {"contract": "ProposalResult/1", "ok": True, "affected": by["affected"], "uncertain": by["uncertain"], "unaffected": len(by["unaffected"]), "left": len(pending(cfg, c))}
    finally:
        c.close()


def _check(now: dict, answers: list[dict]) -> dict[str, tuple[dict, str | None]]:
    """Each claim has one answer, and each alarm says where: a revision of the task, and for `affected` words that are really there."""
    wanted, out, wrong = {x["claim_id"] for x in now["claims"]}, {}, []
    texts = {x["to_rev"]: [(s["section"], Source(s[side])) for s in x["sections"] for side in ("untrusted_new", "untrusted_old")] for x in now["changes"]}
    for x in answers:
        i, verdict, reason, rev, quote = (x.get(k) for k in ("claim_id", "verdict", "reason", "rev", "quote"))
        if i not in wanted or i in out:
            wrong.append(f"{str(i)[:40]}: {'two answers' if i in out else 'not in the task'}")
            continue
        out[i] = (x, None)
        if verdict not in VERDICTS or not isinstance(reason, str) or not reason.strip():
            wrong.append(f"{i}: it needs a verdict ({', '.join(VERDICTS)}) and a reason")
        elif verdict != "unaffected" and rev not in texts:
            wrong.append(f"{i}: `rev` must be one of {', '.join(texts)}")
        elif verdict == "affected" or verdict == "uncertain" and quote:
            section = next((s for s, text in texts[rev] if isinstance(quote, str) and check_length(quote) and text.find(quote) is not None), None)
            if section is None:
                wrong.append(f"{i}: `quote` must be at least 25 characters and 5 words from a changed section of {rev}, old or new, without a change")
            out[i] = (x, section)
    wrong += [f"{i}: no answer" for i in sorted(wanted - out.keys())]
    if wrong:
        raise BrainError("ANSWER_INVALID", f"{len(wrong)} answers are not usable. Nothing was stored. " + "; ".join(wrong[:10]), "Correct the file and run the command again")
    return out
