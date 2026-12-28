"""The tools of each profile. A tool runs the function behind a command, so each rule exists only once. It gives fixed words and values: a value is
never read as an option. No tool takes a free path, an address, a program or a level: `page` of `author` is a name in the wiki."""
import json
import re
from collections import Counter
from dataclasses import dataclass, field, replace

from ..core.config import load
from ..core.errors import BrainError
from ..core.untrusted import label

TYPES = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict}


def check(rule: dict, value, name: str = "arguments") -> None:
    """The part of JSON Schema that the tools use."""
    def wrong(why):
        raise BrainError("USAGE", f"{name}: {why}")
    kind = rule.get("type")
    if kind and (not isinstance(value, TYPES[kind]) or kind == "integer" and isinstance(value, bool)):
        wrong(f"must be of the type {kind}")
    if "enum" in rule and value not in rule["enum"]:
        wrong(f"must be one of: {', '.join(map(str, rule['enum']))}")
    size = value if kind == "integer" else len(value) if kind in ("string", "array") else 0
    if any(rule.get(k, size) > size for k in ("minimum", "minItems")) or any(rule.get(k, size) < size for k in ("maximum", "maxLength", "maxItems")):
        wrong("is too small or too large")
    if kind == "string" and (not value.strip() or "pattern" in rule and not re.fullmatch(rule["pattern"], value)):
        wrong("is empty or has the wrong form")
    if kind == "array":
        for i, x in enumerate(value):
            check(rule["items"], x, f"{name}[{i}]")
    if kind == "object":
        known = rule["properties"]
        if absent := [k for k in rule.get("required", []) if k not in value]:
            wrong(f"needs {', '.join(absent)}")
        if rule.get("additionalProperties") is False and (more := [k[:60] for k in value if k not in known]):
            wrong(f"unknown field: {', '.join(more[:5])}")
        for k, x in value.items():
            if k in known:
                check(known[k], x, k)


def text(about: str = "", **more) -> dict:
    return {"type": "string", **({"description": about} if about else {}), **more}


def number(low: int, high: int, about: str = "") -> dict:
    return {"type": "integer", "minimum": low, "maximum": high, **({"description": about} if about else {})}


def one_of(*values: str, about: str = "") -> dict:
    return text(about, enum=list(values))


def yes(about: str) -> dict:
    return {"type": "boolean", "description": about}


def many(items: dict, about: str = "", most: int = 100) -> dict:
    return {"type": "array", "items": items, "maxItems": most, **({"description": about} if about else {})}


def thing(required: str, /, **fields) -> dict:
    return {"type": "object", "properties": fields, "required": required.split(), "additionalProperties": False}


PRIVATE = yes("Also private texts. Only if the user asks for it in this conversation. The server refuses it, unless the user permitted it for this provider")
REV = r"[a-z]+_[A-Za-z0-9]+\.r[0-9]+"


@dataclass(frozen=True)
class Tool:
    name: str
    about: str
    do: object  # (run, values) -> result
    fields: dict = field(default_factory=dict)
    required: str = ""
    writes: bool = False
    own: tuple | None = None  # the other fields are a message with a contract, and the command checks it
    author: bool = False  # it works on the proposal of this server and gets that in place of `run`

    def rule(self) -> dict:
        return thing(self.required, **self.fields) if self.own is None else {"type": "object", "properties": {k: self.fields[k] for k in self.own}}

    def shown(self) -> dict:
        return {"name": self.name, "description": self.about, "inputSchema": thing(self.required, **self.fields),
                "annotations": {"readOnlyHint": not self.writes, "destructiveHint": False, "idempotentHint": not self.writes, "openWorldHint": False}}


class Message:
    """A message in place of the file that a command reads."""
    name = "The message"

    def __init__(self, contract: str, values: dict):
        self.text = json.dumps({"contract": contract, **values})

    def read_text(self, encoding=None) -> str:
        return self.text

    def __str__(self) -> str:
        return self.name


# ---- read

def _index(run, x):
    names = [f"wiki/index/{x['domain']}.md", f"wiki/index/{x['domain']}-index.md"] if "domain" in x else ["wiki/index.md"]  # -index: a page has the name of the domain
    for name in names:
        try:
            return run("read", "x", name=name, start=x.get("start", 0))
        except BrainError as e:
            if e.code != "BRAIN_E_PAGE_NOT_FOUND" or name == names[-1]:
                raise


def _search(run, x):
    return run("search", "x", **{**x, "query": [x["query"]]})


def _read(run, x):
    out = run("read", "x", name=x["id"] + (f"#{x['locator']}" if "locator" in x else ""), start=x.get("start", 0), max_chars=x.get("max_chars", 20000), private=x.get("private", False))
    if out["layer"] == "wiki":
        try:
            found = run("review", "list")
            out["open_findings"] = {**found, "findings": [f for f in found["findings"] if any(p["path"] == out["id"] for p in f["places"])]}
        except BrainError as e:  # reading must work also if this check does not
            out["findings"] = [{"severity": "warn", "code": "FINDINGS_UNKNOWN", "target": out["id"], "detail": f"The open findings of this page are not known: {e.code}"}]
    return out


def _verify(run, x):
    def one(q):
        try:
            return run("quote", "x", "x", revision=q["rev_id"], text=q["quote"], private=x.get("private", False), closed=True)
        except BrainError as e:
            return {"rev_id": q["rev_id"], "quote": q["quote"], "found": False, **e.as_dict()}
    return label({"contract": "QuoteCheck/1", "quotes": [one(q) for q in x["quotes"]]})


def _status(run, x):
    from ..currency import knowledge
    schedule = run("schedule", "list", private=x.get("private", False))  # it also brings the list of claims up to date
    data = knowledge.collect(load())
    return {"contract": "KnowledgeStatus/1", "at": data["at"], "pages": len(data["pages"]), "sources": dict(sorted(Counter(s["state"] for s in data["sources"].values()).items())),
            "attention": knowledge.attention(data), "schedule": schedule}


READ = (
    Tool("kb_index", "The index of the wiki: read it first, then open the pages that fit.", _index,
         {"domain": text("only the index of this domain, if the main index lists domains", pattern=r"[A-Za-z0-9_-]+"), "start": number(0, 10**9, "continue at this character")}),
    Tool("kb_search", "Find passages by their words, in two lists: wiki pages and stored sources. It finds words, not meanings.", _search,
         {"query": text('words; or "an exact phrase" -excluded', maxLength=2000), "layer": one_of("wiki", "evidence", about="default: both"), "kind": text("for example web, post, note, topic or concept"),
          "subject": text("for example pkg:pypi/httpx"), "rev": text("only this source revision", pattern=REV), "all_revisions": yes("also older revisions"), "limit": number(1, 20, "results in each list"), "private": PRIVATE}, "query"),
    Tool("kb_read", "Read a wiki page or a stored source, or one part of it. For a page, also what a check by meaning found in it.", _read,
         {"id": text("`owner_id` of a search hit: the path or name of a page, or a revision"), "locator": text("a section, or page=5"), "start": number(0, 10**9, "continue at this character: `next` of the last answer"),
          "max_chars": number(1, 20000), "private": PRIVATE}, "id"),
    Tool("kb_verify", "Are these exact words in this source, and where? Use it before you quote.", _verify,
         {"quotes": {**many(thing("rev_id quote", rev_id=text(pattern=REV), quote=text(maxLength=5000)), most=20), "minItems": 1}, "private": PRIVATE}, "quotes"),
    Tool("kb_status", "How many pages and sources exist, what waits for the user, and which sources are checked for changes. No learning records.", _status, {"private": PRIVATE}),
)


# ---- learn

def _context(run, x):
    key = x.get("competency_id")
    out = {"contract": "LearnerContext/1", "status": run("learner", "status", competency=key), "misconceptions": run("learner", "misconception", "list", competency=key),
           "due": run("learner", "due"), "rechecks": run("learner", "recheck", "list", competency=key, private=x.get("private", False))}
    if key:
        out["due"]["due"] = [d for d in out["due"]["due"] if d["competency_id"] == key]
    return out


def _session(run, x):
    action = x.pop("action")
    allowed = {"start": {"mode", "goal", "minutes"}, "resume": {"session_id"}, "end": {"session_id"}}[action]
    if set(x) - allowed or action == "start" and "mode" not in x or action == "end" and "session_id" not in x:
        raise BrainError("USAGE", f"{action} takes: {', '.join(sorted(allowed))}", "start needs `mode`, and end needs `session_id`")
    if action == "start":
        return run("learner", "session", "start", "--mode", "study", **x)
    return run("learner", "session", action, "x", session=x.get("session_id"))


CODE = "Questions about the code of a project use the commands for now: brain learner ask --new FILE --session SESSION"


def _ask(run, *command, **values):
    try:
        return run("learner", "ask", *command, **values)
    except BrainError as e:
        raise BrainError("CODE_MISSING", e.message, CODE) if e.code == "BRAIN_E_CODE_MISSING" else e  # the hint of the command names a field that the tool does not have


def _item(run, x):
    if "code" in x:  # the answer of brain would say if a guess about private code is right
        raise BrainError("USAGE", "learn_item takes no places in code", CODE)
    session, no_lesson = x.pop("session_id", None), x.pop("no_lesson", False)
    if session:
        return _ask(run, "--session", "x", new=Message("Item/1", x), session=session, no_lesson=no_lesson)
    return run("learner", "item", "add", "x", file=Message("Item/1", x))


def _message(contract: str, *command: str):
    return lambda run, x: run(*command, "x", file=Message(contract, x))


SESSION, ITEM, SKILL, CLAIM = text("ses-…"), text("itm-…"), text("cmp-…"), text("clm-…")
NO_LESSON = yes("Give out the question although a lesson must come first. Only if the user says that they want to try again without it")
LEARN = READ + (
    Tool("learn_context", "The skills with their levels, reasons and states, the wrong ideas, what is due today, and the open checks after a source change. Without a skill: all.", _context,
         {"competency_id": SKILL, "private": PRIVATE}),
    Tool("learn_plan", "What to do in the time that the user has, with a reason for each choice.", lambda run, x: run("learner", "plan", "--minutes", "5", **x), {"minutes": number(5, 480)}, "minutes"),
    Tool("learn_session", "Start, resume or end a study session. Without session_id, resume takes the newest open session.", _session,
         {"action": one_of("start", "resume", "end"), "session_id": SESSION, "mode": one_of("study", "socratic", "drill", "practice", "exam", "relearn", about="to learn a codebase, use the commands"), "goal": text(), "minutes": number(1, 1440)}, "action", True),
    Tool("learn_competency", "Add a skill: one thing that a person can do.",
         lambda run, x: run("learner", "competency", "add", "x", **{{"claims": "requires"}.get(k, k): v for k, v in x.items()}),
         {"statement": text(), "target": number(1, 5, "the level to reach; default: 4"), "claims": many(CLAIM, "claims of the wiki that must stay true"), "supported_by": many(CLAIM, "claims that help"), "after": many(SKILL, "skills to learn first")},
         "statement", True),
    Tool("learn_item", "Add a new question, and with session_id also give it out. Show the learner only `prompt`. It needs `key` or `criteria`, not both.", _item,
         {"session_id": SESSION, "no_lesson": NO_LESSON, "competency_id": SKILL, "form": one_of("mcq", "recall", "explain", "derive", "apply", "debug", "design", "teach", "transfer"), "prompt": text(),
          "key": many(text(), "the accepted answers; brain compares the complete answer itself"),
          "criteria": many(thing("id text", id=text(), text=text("a point that a reader can judge with yes or no"), required=yes("default: true"))), "applies": text("version range, for example <0.28"),
          "claims": many(CLAIM, "the claims that the question tests"), "misconceptions": many(thing("id predicts", id=text("mis-…"), predicts=text("the wrong answer that this idea leads to")))},
         "competency_id form prompt", True, ("session_id", "no_lesson")),
    Tool("learn_ask", "Give out a stored question again in an open session, for example a recall question that is due.",
         lambda run, x: _ask(run, "x", "--session", "x", item=x["item_id"], session=x["session_id"], no_lesson=x.get("no_lesson", False)), {"item_id": ITEM, "session_id": SESSION, "no_lesson": NO_LESSON}, "item_id session_id", True),
    Tool("learn_intervention", "Record that you explained a skill or practised it with help. Never record a lesson that you did not give.",
         lambda run, x: run("learner", "taught", "x", "--method", "x", "--reason", "x", competency=x["competency_id"], session=x.get("session_id"), method=x["method"], reason=x["reason"], minutes=x.get("minutes"), outside_trial=x.get("outside_trial", False)),
         {"competency_id": SKILL, "session_id": SESSION, "method": text("for example: worked example, contrast, explanation"), "reason": text(), "minutes": number(1, 1440, "how long the lesson was; a skill in a trial needs it"),
          "outside_trial": yes("Only if the user wants a lesson that does not fit the open trial. The pair of this skill then does not count")}, "competency_id method reason", True),
    Tool("learn_attempt", "Record the exact answer of the learner. brain sets the outcome, the grader, `observed` and the level, and refuses a message that has them.", _message("Attempt/1", "learner", "attempt", "add"),
         {"session_id": SESSION, "item_id": ITEM, "response": text("the exact words of the learner"),
          "criteria": many(thing("id met", id=text(), met={"enum": [True, False, None], "description": "null: you cannot judge it"}, learner_quote=text("needed for true: words of the answer")), "each criterion once; leave it out if the question has a key"),
          "assistance": one_of("independent", "open_book", "hinted", "guided", "ai_produced"), "purpose": one_of("diagnostic", "practice", "check", "delayed", "transfer", "reassessment"),
          "learner_confidence": number(0, 100, "only if the learner said it"), "error_kind": one_of("misconception", "slip", "gap", "guess"), "grader_model": text("the name of your model"), "subject_version": text(), "seconds": number(0, 10**7),
          "shows": many(thing("id learner_quote", id=text("mis-…"), learner_quote=text()), "recorded wrong ideas that this wrong answer shows")}, "item_id response assistance purpose", True, ()),
    Tool("learn_misconception", "Record a wrong idea that one answer shows (`attempt_id` and `learner_quote`), or a possible shared cause (`members`). brain sets its status.",
         _message("Misconception/1", "learner", "misconception", "add"),
         {"statement": text(), "why_wrong": text(), "correction": text(), "attempt_id": text("att-…"), "learner_quote": text(), "members": many(text("mis-…"))}, "statement why_wrong correction", True, ()),
    Tool("claim_list", "The tracked claims of the wiki, with their state and evidence. A skill can depend on a claim.", lambda run, x: run("claim", "list", **x),
         {"state": one_of("current", "under_review", "superseded", "retired"), "source": text("only claims that rest on this document or revision"), "recheck": yes("only claims that a source change can affect"), "private": PRIVATE}),
    Tool("change_show", "The old and the new text of the sections that a new revision changed.", lambda run, x: run("change", "show", "x", **x), {"revision": text("the new revision", pattern=REV), "private": PRIVATE}, "revision"),
    Tool("change_effect", "The pages, study files, questions and skills that use a claim.", lambda run, x: run("change", "effect", claim=x["claim_id"]), {"claim_id": CLAIM}, "claim_id"),
    Tool("change_compare", "The changed sections of a source and the claims that they can affect, for you to compare.", lambda run, x: run("change", "compare", **x),
         {"source": text("for example pkg:pypi/httpx; default: the first that waits"), "private": PRIVATE}),
    Tool("change_propose", "Store your answers to change_compare as proposals. Only the user decides about a claim.",
         lambda run, x: run("change", "propose", "x", "--model", "x", model=x.pop("model"), file=Message("ComparisonResult/1", x)),
         {"task": text(), "model": text("the name of your model"),
          "verdicts": many(thing("claim_id verdict reason", claim_id=CLAIM, verdict=one_of("affected", "unaffected", "uncertain"), reason=text(), rev=text(pattern=REV), quote=text()), most=5000)}, "task model verdicts", True),
)


# ---- author

HASH = text("`sha256` from wiki_open or from your last write of this file. Leave it out for a new page", pattern="[0-9a-f]{64}")
FILE = text("for example wiki/concepts/timeouts.md, wiki/index.md or wiki/index/<domain>.md", maxLength=300)
AUTHOR = tuple(replace(t, fields={k: v for k, v in t.fields.items() if k != "private"}) for t in READ) + (
    Tool("wiki_begin", "Start the one proposal of this server, on a separate copy of the wiki. Returns the rules for pages.", lambda work, x: work.begin(**x),
         {"op": one_of("ingest", "query", "lint", "refresh", "promote", "change"), "model": text("the name of your model", maxLength=100)}, "op", True, author=True),
    Tool("wiki_open", "The exact text of a page or index file in the proposal, with its properties and its hash. Use it before each change.", lambda work, x: work.open(x.pop("page"), **x),
         {"page": FILE, "start": number(0, 10**9, "continue at this character"), "max_chars": number(1, 20000)}, "page", author=True),
    Tool("wiki_write", "Write one page or index file of the proposal: the complete text as `content`, or one place `old` that becomes `new`. brain writes wiki/log.md itself.", lambda work, x: work.write(x.pop("page"), **x),
         {"page": FILE, "expected_sha256": HASH, "content": text(maxLength=200_000), "old": text("exact text that is there once", maxLength=200_000), "new": {"type": "string", "maxLength": 200_000}}, "page", True, author=True),
    Tool("wiki_check", "Check the proposal: quotes, links, IDs, index and claims. `questions` are lines of the user that it would change; the user decides about them later.", lambda work, x: work.check(), author=True),
    Tool("wiki_submit", "Check the proposal and end it. It does not change the wiki of the user: a person merges it.", lambda work, x: work.submit(**x),
         {"summary": text("one line for the log and the user", maxLength=200), "sources": many(text(pattern=REV), "the revisions that these pages now contain", 50)}, "summary", True, author=True),
)
PROFILES = {"read": READ, "learn": LEARN, "author": AUTHOR}
