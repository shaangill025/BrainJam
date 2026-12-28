"""A source change opens a check for the skills that need it, and an answer closes it (E2E-15 second half, 16, 17)."""
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from test_candidates import A, B, C, E, GONE, NEW, PKG, claim, compare, lib, propose  # noqa: F401
from test_learner import RUBRIC, Learner
from test_refresh import DOC, POOL, put, run
from test_run import SCHEMA, Wiki

RELEASE = f"{PKG}@0.28.0"
NOW = 100  # the hour of the verdict


@pytest.fixture
def x(lib):  # noqa: F811
    x = Learner(lib)
    x.k = x("competency", "add", "Send requests through another server", "--requires", C)["competency_id"]
    x.old = climb(x, x.k, [C])
    return x


def climb(x, k, claims):
    """Two answers on two days: level 4."""
    items = []
    for at, form in ((30, "apply"), (60, "explain")):
        items.append(x.item(form, competency_id=k, claims=claims))
        r = x.answer(items[-1], x.session(at=at), at=at)
    assert r["competencies"][0]["demonstrated_level"] == 4
    return items


def release(x, site, *keys):
    """The changelog removes the argument. A model names the claims."""
    put(site, NEW, "/CHANGELOG.md")
    x.log = run(x.b, x.b.logdoc)["changed"][0]["to_rev"]
    propose(x.b, compare(x.b), **{k[4:]: {"verdict": "affected", "rev": x.log, "quote": GONE} for k in keys})


def decide(x, key, *args, verdict="affected", at=NOW, code=0):
    r = x.b("change", "decide", key, verdict, "--reason", "I read it", *args, env=x.env(at), code=code)
    if code:
        return r["error"]["code"].removeprefix("BRAIN_E_")
    jsonschema.validate(r, {"$ref": "#/$defs/ClaimList", **SCHEMA})
    return r.get("impact")


def rechecks(x, *args, at=NOW + 1):
    return x("recheck", "list", *args, at=at)["rechecks"]


def status(x, k=None, at=NOW + 90):
    return x("status", k or x.k, at=at)["competencies"][0]


def probe(x, met=True, at=NOW + 2, k=None, claims=(C,), form="explain", version="0.28.1", purpose="reassessment", **more):
    """A new question about the change, and its answer."""
    item = x.item(form, competency_id=k or x.k, claims=list(claims), at=at, **{"criteria": RUBRIC} if form != "mcq" else {})
    s = x.session(at=at)
    more = {"at": at + 0.1, "purpose": purpose, **({"subject_version": version} if version else {}), **more}
    return x.answer(item, s, **more) if form == "mcq" else x.judged(item, s, met, **more)


def test_e2e_15_only_a_verdict_of_the_user_opens_a_check(x, site):
    low = x("competency", "add", "Name the proxy argument", "--requires", C)["competency_id"]
    after = x("competency", "add", "Debug a proxy", "--after", x.k)["competency_id"]
    helped = x("competency", "add", "Tell the history", "--supported-by", C)["competency_id"]
    climb(x, helped, [])
    other = x("competency", "add", "Size a pool", "--requires", B)["competency_id"]
    climb(x, other, [B])
    release(x, site, A, B, C)
    assert rechecks(x) == [] and status(x)["currency"] == "not_monitored"  # a model said so, but nobody decided
    assert decide(x, A, verdict="uncertain") is None and rechecks(x) == []
    assert decide(x, C) == {"opened": [x.k], "too_low": [low], "questions": sorted(x.old), "may_be_affected": [after]}
    r, = rechecks(x)
    assert (r["competency"]["competency_id"], r["release"], r["target_version"], r["urgency"]) == (x.k, RELEASE, "0.28.0", "when_relevant")
    assert [(c["claim_id"], c["to_rev"], c["section"], c["reason"], c["answered"], c["state"]) for c in r["claims"]] == [(C, x.log, "0.28.0", "I read it", False, "under_review")]
    assert [k["competency_id"] for k in r["may_be_affected"]] == [after]
    now = status(x)
    assert (now["demonstrated_level"], now["highest_level"], now["currency"], now["last_recheck"]["status"]) == (4, 4, "needs_recheck", "open")
    assert {i["applies"] for i in x("show", x.k)["items"]} == {"<0.28.0"} and x("ask", x.old[0], "--session", x.session())["item_id"]  # still right for a project on the old version
    assert rechecks(x, low) == rechecks(x, other) == [] and x("recheck", "list", "cmp-aaaaaaaa", code=1) == "COMPETENCY_UNKNOWN"
    x("competency", "retire", x.k)
    assert rechecks(x) == []


def test_two_changes_of_one_release_are_one_check(x, site):
    k = x("competency", "add", "Configure a client", "--requires", B, "--requires", C)["competency_id"]
    climb(x, k, [])
    release(x, site, B, C)
    decide(x, C)
    decide(x, B, at=NOW + 1)
    r, = rechecks(x, k, at=NOW + 2)
    assert [c["claim_id"] for c in r["claims"]] == [C, B] and len(rechecks(x, at=NOW + 2)) == 2
    assert probe(x, k=k, claims=[C], at=NOW + 3)["competencies"][0]["currency"] == "needs_recheck"
    assert [c["answered"] for c in rechecks(x, k, at=NOW + 4)[0]["claims"]] == [True, False]
    assert probe(x, k=k, claims=[B], at=NOW + 5)["competencies"][0]["last_recheck"]["status"] == "satisfied"
    assert len(rechecks(x, at=NOW + 6)) == 1  # an answer for one skill says nothing about the other


def test_e2e_17_only_the_right_answer_closes_it(x, site):
    early = x.item("explain", criteria=RUBRIC, competency_id=x.k, claims=[C], applies=">=0.28")
    release(x, site, C)
    decide(x, C)
    before, events = x("show", x.k)["attempts"], x.b.sql("SELECT * FROM mastery_event WHERE competency_id=? ORDER BY at", x.k)
    s = x.session(at=NOW + 2)
    x.answer(x.old[0], s, purpose="reassessment", subject_version="0.28.1", at=NOW + 2)  # an old question, whose key is the old rule
    x.judged(early, s, purpose="reassessment", subject_version="0.28.1", at=NOW + 2)  # nobody wrote it for this change
    for wrong in ({"met": False}, {"assistance": "hinted"}, {"ask": False}, {"version": "0.27.2"}, {"version": None}, {"version": "new"}, {"claims": []}, {"claims": [B]}, {"purpose": "check"}, {"form": "mcq"}):
        r = probe(x, **wrong)["competencies"][0]
        assert (r["demonstrated_level"], r["currency"]) == (4, "needs_recheck"), wrong
    item = x.item("explain", criteria=RUBRIC, competency_id=x.k, claims=[C], applies="<0.28", at=NOW + 3)  # a question about the old rule
    x.judged(item, s, purpose="reassessment", subject_version="0.28.1", at=NOW + 3)
    probe(x, k=x("competency", "add", "Something else")["competency_id"], at=NOW + 3)
    assert status(x)["currency"] == "needs_recheck"
    x("taught", x.k, "--method", "contrast", "--reason", "the old rule", at=NOW + 4)
    r = probe(x, at=NOW + 5)
    now, key = r["competencies"][0], r["attempt"]["attempt_id"]
    assert (now["demonstrated_level"], now["currency"], now["delayed_check_pending"]) == (4, "not_monitored", True)
    assert (now["last_recheck"]["status"], now["last_recheck"]["target_version"]) == ("satisfied", "0.28.0") and rechecks(x) == []
    show = x("show", x.k)
    assert show["attempts"][:len(before)] == before and x.b.sql("SELECT * FROM mastery_event WHERE competency_id=? ORDER BY at", x.k) == events
    assert [(c["status"], c["satisfied_by"], c["decided_by"]) for c in show["rechecks"]] == [("satisfied", key, "brain")]
    # the user does not agree with the grade, so the check is open again
    assert x.grade(key, "i", "not what I said", at=NOW + 6)[0] == 0
    assert (status(x)["demonstrated_level"], status(x)["currency"]) == (4, "needs_recheck")
    probe(x, at=NOW + 40)
    assert status(x)["delayed_check_pending"] is False and status(x)["last_recheck"]["status"] == "satisfied"
    # after the check, a wrong answer counts again, also with this purpose
    assert probe(x, met=False, at=NOW + 50, error_kind="misconception")["competencies"][0]["demonstrated_level"] == 3


def test_e2e_16_what_comes_next(x, site):
    """The agent reads the next step from the list, so it can stop at any point and continue."""
    k = x("competency", "add", "Configure a client", "--requires", B, "--requires", C)["competency_id"]
    climb(x, k, [])
    release(x, site, B, C)
    decide(x, C)
    decide(x, B)

    def steps(at):
        return {c["claim_id"]: c["next"] for r in rechecks(x, k, at=at) for c in r["claims"]}

    def lesson(at):
        x("taught", k, "--method", "contrast", "--reason", "the old rule", at=at)

    assert steps(NOW + 1) == {B: "probe", C: "probe"}
    x.judged(x.item("explain", criteria=RUBRIC, competency_id=k, claims=[C], at=NOW + 1), x.session(at=NOW + 1), False, purpose="practice", at=NOW + 1)
    assert steps(NOW + 1.5)[C] == "probe"  # an answer with another purpose says nothing about the change
    probe(x, met=False, k=k, at=NOW + 2)
    assert steps(NOW + 3) == {B: "probe", C: "teach"}
    lesson(NOW + 3)
    assert steps(NOW + 4) == {B: "probe", C: "check"}
    probe(x, met=False, k=k, claims=[], at=NOW + 4)  # practice names no claim, so an error here does not ask for a second lesson
    assert steps(NOW + 5)[C] == "check"
    probe(x, met=False, k=k, at=NOW + 5)  # the lesson did not help
    assert steps(NOW + 6)[C] == "teach"
    lesson(NOW + 6)
    probe(x, k=k, at=NOW + 7, assistance="hinted")
    assert steps(NOW + 8)[C] == "check"  # it was right, but with help
    probe(x, k=k, at=NOW + 8)
    assert steps(NOW + 9) == {B: "probe", C: None}
    key = probe(x, k=k, claims=[B], met=False, at=NOW + 9)["attempt"]["attempt_id"]
    assert steps(NOW + 9.5)[B] == "teach" and x.grade(key, "s", "a typing error", at=NOW + 9.5)[0] == 0
    assert steps(NOW + 10)[B] == "check"  # the user says that it was a slip, so it needs no lesson
    out = subprocess.run([Path(sys.executable).parent / "brain", "learner", "recheck", "list", k], capture_output=True, text=True, env={**x.b.env, **x.env(NOW + 10)}, check=True).stdout
    assert "(next: one new question)" in out
    assert probe(x, k=k, claims=[B], at=NOW + 10)["competencies"][0]["last_recheck"]["status"] == "satisfied" and steps(NOW + 11) == {}


def test_only_the_user_can_waive_a_check(x, site):
    release(x, site, C)
    decide(x, C)
    key = rechecks(x)[0]["reassessment_id"]
    assert x("recheck", "waive", key, "--reason", "not used", code=4) == "NEEDS_A_PERSON" and x("recheck", "waive", key, "--reason", " ", code=1) == "USAGE"
    code, out = x.person("recheck", "waive", key, "--reason", "I use another library", at=NOW + 3)
    assert code == 0 and "level 4" in out and rechecks(x) == []
    assert [(c["status"], c["decided_by"], c["waive_reason"]) for c in x("show", x.k)["rechecks"]] == [("waived", "user", "I use another library")]
    probe(x, at=NOW + 5)
    assert status(x)["last_recheck"]["status"] == "waived"  # a decision of the user stays
    assert x.person("recheck", "waive", key, "--reason", "again")[0] == 4 and x.person("recheck", "waive", "rea-0", "--reason", "again")[0] == 1


def test_a_source_without_versions(x, site):
    """The old text applies nowhere now, so an old question is not used again. The wiki gets a new claim for the old one."""
    s = x.session(at=NOW - 1)
    x("ask", x.old[0], "--session", s, at=NOW - 1)
    put(site, {**DOC, "Proxies": "Use `proxy` to send all requests to another server."})
    rev = run(x.b, x.b.doc)["changed"][0]["to_rev"]
    assert decide(x, C)["questions"] == sorted(x.old)
    r, = rechecks(x)
    assert (r["release"], r["target_version"], r["urgency"]) == (rev, None, "now")
    assert x("ask", x.old[0], "--session", x.session(), code=4) == "ITEM_NOT_USABLE"
    r = x("session", "resume", s, at=NOW + 1)
    assert r["waiting_item_id"] is None
    probe(x, met=False, version=None, at=NOW + 1)
    s = x.b.sql("SELECT session_id FROM session ORDER BY started_at DESC")[0][0]
    assert "recheck list" in x("session", "resume", s, at=NOW + 2)["next_focus"]
    w = x.b.w
    w.begin()
    p = w.w / "concepts/p0.md"
    old = next(line for line in p.read_text().split("\n") if line.endswith(f"^{C}"))
    w.run("commit", "-m", "new", w.edit("concepts/p0.md", p.read_text().replace(old, old + "\n" + f"- Use `proxy` now. [class:: judgment] [supersedes:: {C}] ^{E}")), w.log("new"))
    c, = rechecks(x)[0]["claims"]
    assert (c["claim_id"], c["state"], c["now"]) == (C, "superseded", {"claim_id": E, "text": "Use `proxy` now."}) and c["text"] == "A statement."
    assert probe(x, claims=[E], version=None, at=NOW + 3)["competencies"][0]["last_recheck"]["status"] == "satisfied"
    # the skill still names the first claim, but a change of the new one reaches it
    w.begin()
    w.run("commit", "-m", "quote", w.edit("concepts/p0.md", p.read_text().replace("[class:: judgment] [supersedes", "[^9] [class:: sourced] [supersedes") + f'\n[^9]: [[{rev}|S]] — "Use `proxy` to send all requests to another server."\n'), w.log("quote"))
    put(site, {**DOC, "Proxies": "Use `mounts` for everything now."})
    run(x.b, x.b.doc)
    assert decide(x, E, at=NOW + 20)["opened"] == [x.k] and len(x("show", x.k)["rechecks"]) == 2


def test_an_old_entry_that_leaves_the_changelog_gives_no_version(x, site):
    """The claim has a quote from the page and one from the entry for 0.27.0. That entry is gone, but the page did not change in 0.27.0."""
    w = x.b.w
    w.begin()
    p = w.w / "concepts/p0.md"
    w.run("commit", "-m", "two", w.edit("concepts/p0.md", p.read_text().replace("[^3] ", "[^3][^8] ") + f'\n[^8]: [[{x.b.logdoc}.r1|S]] — "The `retries` argument works again."\n'), w.log("two"))
    put(site, "# Changelog\n\n## 0.28.0\n\n* Faster.\n", "/CHANGELOG.md")
    log = run(x.b, x.b.logdoc)["changed"][0]["to_rev"]
    put(site, {**DOC, "Proxies": "Use `proxy` to send all requests to another server."})
    rev = run(x.b, x.b.doc)["changed"][0]["to_rev"]
    c, = [c for c in x.b("claim", "list", "--recheck")["claims"] if c["claim_id"] == C]
    assert [(k["to_rev"], k["section"]) for k in c["candidates"]] == [(log, "0.27.0"), (rev, "Proxies")]
    decide(x, C)
    r, = rechecks(x)
    assert (r["release"], r["target_version"], r["urgency"]) == (rev, None, "now")


def test_a_removed_claim_can_still_be_asked(x, site):
    release(x, site, C)
    decide(x, C, "--since", "0.28.2")
    assert rechecks(x)[0]["target_version"] == "0.28.2"
    w = x.b.w
    w.begin()
    text = w.read("concepts/p0.md")
    lines = [line for line in text.split("\n") if not line.endswith(f"^{C}") and not line.startswith("[^3]:")]
    w.run("commit", "-m", "gone", w.edit("concepts/p0.md", "\n".join(lines)), w.log("gone"))
    assert rechecks(x)[0]["claims"][0]["state"] == "retired" and rechecks(x)[0]["claims"][0]["text"] == "A statement."
    assert x.item("explain", criteria=RUBRIC, competency_id=x("competency", "add", "Other")["competency_id"], claims=[C], code=1) == "CLAIM_UNKNOWN"
    assert probe(x, version="0.28.1")["competencies"][0]["currency"] == "needs_recheck"
    assert probe(x, version="0.28.2", at=NOW + 5)["competencies"][0]["last_recheck"]["status"] == "satisfied"


@pytest.mark.parametrize("applies, after", [(">=0.18", ">=0.18,<0.28.0"), (">=0.28", ">=0.28"), ("<0.20", "<0.20"), ("<1.0", "<1.0,<0.28.0"), ("==0.27.2", "==0.27.2")])
def test_an_old_question_keeps_the_versions_for_which_it_is_right(x, site, applies, after):
    item = x.item("explain", criteria=RUBRIC, claims=[C], applies=applies)
    release(x, site, C)
    assert (item in decide(x, C)["questions"]) is (applies != after)
    assert x.b.sql("SELECT applies FROM item WHERE item_id=?", item) == [(after,)]


def test_since_needs_a_version_and_an_affected_claim(x, site):
    release(x, site, C)
    assert decide(x, C, "--since", "0.28", verdict="unaffected", code=1) == decide(x, C, "--since", "soon", code=1) == "USAGE"
    assert decide(x, C, verdict="unaffected") is None and rechecks(x) == []


def test_private_reasons_and_plain_text(web, site):
    w = web.w = Wiki(web)
    url = put(site, DOC)
    w.rev = web("ingest", url, "--sensitivity", "private")["rev_id"]
    w.agreed(0, claim(w, B, POOL), "--source", w.rev)
    x = Learner(web)
    x.k = x("competency", "add", "Size a pool", "--requires", B)["competency_id"]
    climb(x, x.k, [B])
    put(site, {**DOC, "Pools": "Never use 77 of them in one go."})
    run(web, w.rev[:-3])
    decide(x, B)
    c, = rechecks(x)[0]["claims"]
    assert (c["section"], c["reason"]) == ("(hidden)", "(hidden)")
    c, = rechecks(x, "--private")[0]["claims"]
    assert (c["section"], c["reason"]) == ("Pools", "I read it")
    out = x.person("recheck", "list", at=NOW + 1)[1]
    assert "CHANGED: A statement." in out and "level 4 of 5" in out and "I read it" not in out
    probe(x, claims=[B], version=None)
    assert "rechecked on" in x.person("status", at=NOW + 3)[1] and "No skill needs" in x.person("recheck", "list", at=NOW + 3)[1]
