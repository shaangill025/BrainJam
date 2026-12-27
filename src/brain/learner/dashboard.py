"""dashboards/competency.md: what the recorded answers show about each skill (docs/13 section 5).

The dimensions stay apart: there is no total, no percentage and no rank. A skill without a valid answer is "not assessed", never level 0. The page has
no question, no answer, no wrong idea and no reason of a lesson. `collect` only reads, and `render` makes the page from the collected data alone."""
from collections import Counter

from ..core import db
from ..core.config import Config
from ..core.dashboards import link, plain, table
from ..core.ids import now
from . import misconceptions, policy, records

SHOWN = 10  # entries of a list; the tables have all skills
SOURCES = {"needs_recheck": "**a source changed: check again**", "no_known_change": "no known change", "not_monitored": "nobody looks for changes"}
WAITS = """SELECT a.attempt_id, i.competency_id FROM attempt_effective a JOIN item i USING(item_id) JOIN competency k USING(competency_id)
           WHERE k.active=1 AND i.validity<>'invalid' AND a.final_outcome='void' AND NOT EXISTS (SELECT 1 FROM grade_revision g WHERE g.attempt_id=a.attempt_id AND g.basis='human') ORDER BY a.at"""
# skills whose words can come from a private source or from the code of a project
PRIVATE = """SELECT cc.competency_id FROM (SELECT competency_id, claim_id FROM competency_claim UNION SELECT competency_id, claim_id FROM item_claim JOIN item USING(item_id)) cc
               JOIN claim_evidence USING(claim_id) JOIN revision USING(rev_id) JOIN document USING(doc_id) WHERE sensitivity='private'
             UNION SELECT competency_id FROM item WHERE json_extract(rubric,'$.code') IS NOT NULL
             UNION SELECT s.value FROM session, json_each(resume_json,'$.skills') s WHERE json_extract(resume_json,'$.code') IS NOT NULL"""


def collect(cfg: Config) -> dict:
    c = db.open_state(cfg.state)
    try:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")  # all numbers are from one moment
        at, private = now(), {r[0] for r in c.execute(PRIVATE)}
        ideas = Counter(m["competency_id"] for m in misconceptions.active(c))
        open_ = {}
        for r in c.execute("SELECT competency_id, reason FROM reassessment JOIN competency USING(competency_id) WHERE active=1 AND status='open'"):
            open_.setdefault(r["competency_id"], set()).add(r["reason"])
        skills = [_skill(c, r, r["competency_id"] in private, ideas, open_.get(r["competency_id"], set())) for r in c.execute("SELECT * FROM competency_status ORDER BY statement COLLATE NOCASE, competency_id").fetchall()]
        due = [r["skill"] for r in c.execute("""SELECT COALESCE(s.competency_id, i.competency_id) AS skill, s.scheduler FROM review_schedule s LEFT JOIN item i ON i.item_id=s.item_id
                                                JOIN competency k ON k.competency_id=COALESCE(s.competency_id, i.competency_id) WHERE k.active=1 AND s.due_at<=?""", (at,)) if r["scheduler"] != "ladder" or r["skill"] not in open_]
        ungraded = [dict(r) for r in c.execute(WAITS)]
        c.execute("ROLLBACK")
    finally:
        c.close()
    return {"at": at, "skills": skills, "due": len(due), "ungraded": ungraded, "changed": sum("external_change" in x for x in open_.values()), "failed": sum("forgotten" in x for x in open_.values()), "ideas": ideas.total()}


def _skill(c, r, private: bool, ideas: Counter, open_: set) -> dict:
    key = r["competency_id"]
    answers, taught, changes = records.evidence(c, key)
    level = policy.assess(answers, taught, changes)
    seen = [a for a in answers if a["assistance"] == "independent" and a["assistance_basis"] == "observed"]
    right = [a for a in answers if a["final_outcome"] == "correct"]
    alone = [a for a in right if a in seen and a["form"] != "mcq"]
    return {"competency_id": key, "statement": None if private else r["statement"], "private": private, "level": level.level, "highest_level": r["highest_level"], "goal": r["target_level"],
            "because": level.because, "missing": level.missing, "alone": len(alone), "alone_days": len({a["at"][:10] for a in alone}), "with_help": sum(a["assistance"] in ("open_book", "hinted", "guided") for a in right),
            "by_ai": sum(a["assistance"] == "ai_produced" for a in right), "not_observed": sum(a["assistance"] == "independent" and a not in seen for a in right), "practical_alone": sorted({a["form"] for a in alone} & policy.PRODUCTION),
            "checks": len(seen), "checks_right": sum(a["final_outcome"] == "correct" for a in seen), "judged_by": dict(sorted(Counter(_judge(c, a) for a in seen).items())),
            "last_alone_at": max((a["at"] for a in alone), default=None), "next_check_at": r["review_due_at"], "failed_check": "forgotten" in open_, "wrong_ideas": ideas[key], "sources": r["currency"],
            "projects": c.execute("SELECT count(DISTINCT json_extract(rubric,'$.code.project_id')) FROM item WHERE competency_id=?", (key,)).fetchone()[0]}


def _judge(c, a: dict) -> str:
    last = c.execute("SELECT basis FROM grade_revision WHERE attempt_id=? ORDER BY at DESC LIMIT 1", (a["attempt_id"],)).fetchone()
    return {"human": "you", "llm": "a model"}.get(last[0] if last else a["grader"], "a key")


def attention(d: dict) -> list[dict]:
    """What asks for work, the most important first."""
    rows = [("source_changed", d["changed"], "{} a new check, because a source changed", ("skill needs", "skills need"), "brain learner recheck list"),
            ("failed_checks", d["failed"], "{} not correct at a later check", ("skill was", "skills were"), "brain learner due"),
            ("due_checks", d["due"], "{} due", ("check or recall question is", "checks or recall questions are"), "brain learner due"),
            ("wrong_ideas", d["ideas"], "{} open", ("wrong idea is", "wrong ideas are"), "brain learner misconception list"),
            ("ungraded", len(d["ungraded"]), "{} for your judgement, because the tutor could not judge", ("answer waits", "answers wait"), "brain dashboards --json")]
    return [{"what": what, "count": n, "text": text.format(f"{n} {words[n != 1]}") + ".", "command": command} for what, n, text, words, command in rows if n]


def details(d: dict) -> dict:
    return {"skills": d["skills"], "ungraded": d["ungraded"]}


def _name(x: dict) -> str:
    return f"(private) `{x['competency_id']}`" if x["private"] else plain(x["statement"])


def _some(items: list, show) -> list[str]:
    return [f"- {show(x)}" for x in items[:SHOWN]] + ([f"- … and {len(items) - SHOWN} more"] if len(items) > SHOWN else [])


def render(d: dict, copies: list[str]) -> list[str]:
    todo, shown, unknown = attention(d), [x for x in d["skills"] if x["level"] is not None], [x for x in d["skills"] if x["level"] is None]
    out = ["# Competency", "", f"Made by `brain dashboards` at {d['at'][:10]} {d['at'][11:16]} UTC. It does not update itself. Do not edit it: the next run replaces it, and keeps your version as a copy.", "", "## Needs attention", ""]
    out += [f"- {x['text']} See: `{x['command']}`" for x in todo] or ["Nothing in the stored answers asks for work. This does not mean that you know everything here."]
    if copies:
        out += ["", f"You changed this page by hand. {'This copy has' if len(copies) == 1 else 'These copies have'} your text. Move what you need to `notes/`, then delete the copy:", *(f"- {link(x, x)}" for x in copies)]
    out += ["", "## Coverage", "", f"**Assessed:** {len(shown)} of {len(d['skills'])} skills." if d["skills"] else "There are no skills yet."]
    if n := sum(x["private"] for x in d["skills"]):
        out += ["", f"{n} of them {'is' if n == 1 else 'are'} about a private source or the code of a project. This page shows only {'its ID' if n == 1 else 'their IDs'}. See: `brain learner status ID`"]
    out += ["", *_level_part(shown), "", *_help_part(shown), "", *_evidence_part(shown), "", *_later_part(shown), "", *_unknown_part(d, unknown), "", "## How to read this page", ""]
    return out + ["- Each table is one kind of information. There is no total, because it would hide which skill needs work.", "- A level says what you showed on the day of an answer. It does not say what you remember today.",
                  "- Hours and the number of sessions are not here. They do not show that you learned something.", "- \"Not assessed\" means that nobody knows. It does not mean that you cannot do it."]


def _table(title: str, text: str, head: list[str], shown: list[dict], row) -> list[str]:
    return [f"## {title}", "", *([text, "", *table(["Skill", *head], [[_name(x), *row(x)] for x in shown])] if shown else ["Not assessed."])]


def _level_part(shown: list[dict]) -> list[str]:
    return _table("Shown level", "0 to 5, by the rules of `brain`.", ["Level now", "Highest", "Goal", "It rests on", "The next level needs"], shown,
                  lambda x: [x["level"], x["highest_level"], x["goal"], "; ".join(x["because"]), "; ".join(x["missing"]) if x["level"] < x["goal"] else "the goal is reached"])


def _help_part(shown: list[dict]) -> list[str]:
    return _table("Alone and with help", "Correct answers. Only those in the first two columns show what you can do alone.", ["Alone", "Practical tasks alone", "With help", "Made by an AI", "Not observed"], shown,
                  lambda x: [x["alone"], ", ".join(x["practical_alone"]) or "not shown", x["with_help"], x["by_ai"], x["not_observed"]])


def _evidence_part(shown: list[dict]) -> list[str]:
    return _table("How sure this is", "Questions that `brain` gave out and that you answered without help. A few answers are weak evidence. A model can judge wrongly.", ["Answers without help", "Of them correct", "Days with a correct one", "Judged by"], shown,
                  lambda x: [x["checks"], x["checks_right"], x["alone_days"], ", ".join(f"{who}: {n}" for who, n in x["judged_by"].items()) or "–"])


def _later_part(shown: list[dict]) -> list[str]:
    return _table("Later checks and changes", "\"No known change\" means that no checked source shows a change. It is not a proof.", ["Last correct answer alone", "Next check", "Wrong ideas", "Its sources", "Asks about code of"], shown,
                  lambda x: [(x["last_alone_at"] or "none")[:10], "**now: the last one was not correct**" if x["failed_check"] else (x["next_check_at"] or "no date")[:10], x["wrong_ideas"], SOURCES[x["sources"]],
                             f"{x['projects']} {'project' if x['projects'] == 1 else 'projects'}" if x["projects"] else "–"])


def _unknown_part(d: dict, unknown: list[dict]) -> list[str]:
    waits = {x["competency_id"] for x in d["ungraded"]}
    out = ["## Not assessed", "", *(_some(unknown, lambda x: f"{_name(x)}: {'an answer waits for your judgement' if x['competency_id'] in waits else 'no valid answer' if x['sources'] != 'never_assessed' else 'nobody asked yet'}") or ["Each skill has at least one valid answer." if d["skills"] else "There are no skills yet."])]
    return out + (["", "**Your judgement is needed.** Run in a terminal:", "", *_some(d["ungraded"], lambda x: f"`brain learner grade {x['attempt_id']}`")] if d["ungraded"] else [])
