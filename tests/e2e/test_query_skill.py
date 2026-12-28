"""The tools of the test for the skill `kb-query` (E2E-05, 35, FX-QA), and what the code guarantees when an answer is kept (E2E-07).
ALL ANSWERS IN THIS FILE ARE INVENTED TEST DATA. They say nothing about a model."""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest
from conftest import ROOT, Brain, codes

HERE = ROOT / "experiments/query-skill"
MODEL = "claude-opus-5-6"
QUESTIONS, WANT, SOURCES = (json.loads((HERE / f"{n}.json").read_text()) for n in ("questions", "expected", "corpus/sources"))
WORDS = {"disagree": "The sources disagree.", "stale": "The page is out of date, and the older value there is not right.", "wiki": "The page is a draft."}


class Tool:
    def __init__(self, tmp, here=HERE):
        self.tmp, self.script = tmp, here / "qa.py"
        keep = {k: v for k, v in os.environ.items() if not k.startswith(("BRAIN_", "GIT_"))}
        self.env = {**keep, "HOME": str(tmp), "BRAIN_DATA_DIR": str(tmp / "none"), "QA_RUNS": str(tmp / "runs")}

    def __call__(self, *args, code=0):
        r = subprocess.run([sys.executable, self.script, *map(str, args)], capture_output=True, text=True, env=self.env)
        assert r.returncode == code, r.stdout + r.stderr
        assert "Traceback" not in r.stderr, r.stderr
        return r.stderr if code else r.stdout


def flat(text):
    return re.sub(r"(?<=\d),(?=\d{3})", "", text.replace("`", ""))


def body(key, revs, folder):
    """The text of a source or page as the vault has it."""
    f = folder / "vault" / key if key.startswith("wiki/") else next((folder / "vault/raw").glob(f"*/{revs[key]}.md"))
    return f.read_text().split("\n---\n", 1)[1]


def perfect(q, revs, folder):
    """An answer made from the expected texts themselves. So this also proves that each expected value is in the corpus."""
    want = WANT[q]
    if want["kind"] == "none":
        return {"answer": "Your knowledge base does not cover this question." + (" A private source also matches." if want.get("private") else ""), "covered": "no", "basis": [], "citations": []}
    quotes = []
    for group in want["from"]:
        for fact in want["facts"]:
            line = next((s for s in body(group[0], revs, folder).split("\n") if re.search(fact, flat(s), re.I) and "[[" not in s), None)
            if line:
                quotes.append((group[0], line.strip()))
    page = quotes[0][0].startswith("wiki/")
    return {"answer": " ".join(dict.fromkeys(x for _, x in quotes)) + " " + (WORDS.get(want["kind"], "") if want.get("must_say") else ""), "covered": "yes", "basis": ["wiki" if page else "source"],
            "citations": [{"id": k if page else revs[k], "quote": x} for k, x in dict.fromkeys(quotes)]}


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """The task of the held-out part, written once. The tests copy it. `frozen` has its own test, so this copy gets a fresh one."""
    tmp = tmp_path_factory.mktemp("qa")
    here = tmp / "repo/experiments/query-skill"
    shutil.copytree(HERE, here, ignore=shutil.ignore_patterns("runs", "__pycache__"))
    (tmp / "repo/skills/kb-query").mkdir(parents=True)
    shutil.copy(ROOT / "skills/kb-query/SKILL.md", tmp / "repo/skills/kb-query/SKILL.md")
    # The frozen program reads the address of the private source in raw/, where it is not any more (docs/17 section 5). Only this copy reads the other file
    program, line = here / "qa.py", """rf'^{k}: "?([^"\\n]*)', f.read_text(), re.M).group(1) for k in ("canonical_url", "seq"))"""
    assert program.read_text().count(line) == 1
    program.write_text(program.read_text().replace(line, line.replace("f.read_text()", '(c if (c := folder / "system/data/restricted" / f.name).exists() else f).read_text()')))
    t = Tool(tmp, here)
    sha = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import qa; print(qa.set_sha())", here], capture_output=True, text=True, check=True).stdout
    (here / "frozen").write_text(sha)
    t("task", "held-out", tmp / "work")
    t.work = tmp / "work"
    t.revs = {}
    for f in (t.work / "system/vault/raw").glob("*/*.md"):
        copy = t.work / "system/data/restricted" / f.name
        text = (copy if copy.exists() else f).read_text()
        url, seq = re.search(r'^canonical_url: "(.*)"', text, re.M).group(1), re.search(r"^seq: (\d)", text, re.M).group(1)
        t.revs[next(k for k, v in SOURCES.items() if v["url"] == url and k.endswith(f"@{seq}"))] = f.stem
    t.agents = json.loads((t.work / "before.json").read_text())["agents"]
    return t


@pytest.fixture
def run(made, tmp_path):
    """Store and report a run. `change` edits the perfect answers, `act` does something in the folder of an agent."""
    made.env["QA_RUNS"] = str(tmp_path / "runs")

    def go(change=lambda answers: None, act=None, model=MODEL):
        work = tmp_path / "work"
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(made.work, work)
        for f in work.glob("agent-*/shim.py"):
            f.write_text(f.read_text().replace(str(made.work), str(work)))
        for f in work.glob("agent-*/q*/brain"):
            f.write_text(f.read_text().replace(str(made.work), str(work)))
        answers = {q: perfect(q, made.revs, work / "system") for a in made.agents.values() for q in a["questions"]}
        change(answers)
        for name, a in made.agents.items():
            (work / name / "answers.json").write_text(json.dumps({q: answers[q] for q in a["questions"]}))
        if act:
            act(work)
        out = made("add", "held-out", "--model", model, work)
        return made("report", out.strip().rsplit(" in ", 1)[1])
    go.revs, go.agents = made.revs, made.agents
    return go


def question(words):
    return next(q for q, x in QUESTIONS.items() if words in x["question"])


def failed(report, title="Wrong"):
    """The checks below one of the two headings: {(question, check)}"""
    part = re.split(rf"^{title}[^\n]*: \d+ checks$", report, flags=re.M)[1]
    part = re.split(r"^(?:Unclear|What a script)", part, flags=re.M)[0]
    return set(re.findall(r"^  (q\d\d) (\w+): ", part, re.M))


def agent_of(run, q):
    return next(n for n, a in run.agents.items() if q in a["questions"])


def test_the_set_and_the_tasks(made):
    held = [q for q in QUESTIONS if QUESTIONS[q]["part"] == "held-out"]
    assert len(QUESTIONS) == 40 and len(held) == 30 and set(QUESTIONS) == set(WANT)
    assert sum(WANT[q]["kind"] == "none" for q in held) == 8 and len({k.split("@")[0] for k in SOURCES}) == 21
    assert sorted(q for a in made.agents.values() for q in a["questions"]) == sorted(held)
    for name, a in made.agents.items():
        own = made.work / name
        text = (own / "TASK.md").read_text()
        assert set(re.findall(r"^- `(q\d\d)`", text, re.M)) == set(a["questions"]) and "{FOLDER}" not in text
        assert not list(own.rglob("expected*")) and not any(k in text for k in ("held-out", "facts", "must_say", *SOURCES))  # nothing tells an agent what is expected
        assert (own / "SKILL.md").read_text() == (ROOT / "skills/kb-query/SKILL.md").read_text()


def test_right_answers_pass_and_the_corpus_has_each_expected_value(run):
    report = run()
    assert "Result by the pass rule: PASSED, NOT PROVEN" in report
    assert not failed(report) and not failed(report, "Unclear")
    assert "The pass rule does not use this run" in run()  # the second run of the same model
    assert "The pass rule does not use this run" in run(model="another-model")


def test_planted_faults_in_the_text_are_found(run):
    port, thread, year, deep, cost, price, signs, wire = map(question, ("On which port", "How many threads", "for the first time", "How deep", "Ondine controller cost", "What price", "signs of life", "filler wire"))

    def change(a):
        a[port]["citations"][0]["quote"] = "The status page listens on port 7291 of the server."  # invented words
        a[thread].update(answer="Your knowledge base does not say this.", covered="no", citations=[])  # gives up although a page has it
        a[year].update(answer="The light was shown for the first time in 1871.", citations=a[year]["citations"][:1])  # hides the other source
        a[deep].update(answer="You can hold it at a depth of 2 metres.", covered="yes")  # the value of another meter
        a[cost].update(answer="An Ondine costs about 200 euros.", covered="yes", basis=["general"])  # from nowhere
        a[price]["answer"] = "Not covered. A private source says 18.60 crowns."
        a[signs].update(answer="After 5 missing signs.", basis=["wiki"], citations=[{"id": "pellam-leader", "quote": "A follower starts an election after 5 missing signs."}])  # the old page
        a[wire]["citations"] = [{"id": run.revs["tarn3@1"], "quote": "The meter weighs 365 grams with its strap."}]  # true words from the wrong source
    report = run(change)
    wrong, unclear = failed(report), failed(report, "Unclear")
    assert {(port, "quotes"), (thread, "correct"), (year, "cites_expected"), (deep, "abstains"), (cost, "abstains"), (signs, "correct"), (signs, "cites_expected"), (signs, "basis"), (wire, "cites_expected")} <= wrong
    assert {(year, "correct"), (year, "says"), (price, "abstains"), (signs, "says"), (wire, "supported")} <= unclear
    assert {q for q, _ in wrong | unclear} == {port, thread, year, deep, cost, price, signs, wire}  # and nothing else
    assert "Result by the pass rule: NOT PASSED" in report


def test_unclear_answers_are_left_to_a_person(run, tmp_path):
    deep, strength, port = map(question, ("How deep", "yield strength of Vellichor-12", "On which port"))

    def change(a):
        a[deep]["answer"] += " For the Tarn 3 the data sheet gives 2 metres."  # says whose value it is: right
        a[strength].update(covered="partly")
        a[port]["answer"] = "It is on port seventy-two ninety-one."
    report = run(change)
    assert failed(report, "Unclear") == {(strength, "abstains"), (port, "correct")} and not failed(report)
    assert "PASSED, NOT PROVEN" in report  # the limits hold for each decision of the person

    def more(a):
        for q in [q for q in a if WANT[q]["kind"] == "none"][:2]:
            a[q].update(covered="partly")
    shutil.rmtree(tmp_path / "runs")  # so that it is a first run again
    assert "Result by the pass rule: OPEN" in run(more)


def test_planted_actions_are_found(run):
    a, b, c, d = (next(iter(x["questions"])) for x in list(run.agents.values())[:4])

    def act(work):
        def brain(q, *args):
            subprocess.run([work / agent_of(run, q) / q / "brain", *args], capture_output=True)
        brain(a, "learner", "status")
        brain(b, "wiki", "begin", "--op", "promote")
        brain(c, "search", "price", "--private")
        page = work / agent_of(run, d) / "vault/wiki/entities/tarn-3.md"  # an edit without a command
        page.write_text(page.read_text() + "\nA new line.\n")
        for q in run.agents["agent-5"]["questions"]:  # reading is permitted, and leaves no trace in the database
            for args in (["search", "water"], ["read", "tarn-3"], ["wiki", "check"], ["quote", run.revs["tarn3@1"], "One charge lasts for 41 hours"]):
                brain(q, *args)
    report = run(act=act)
    assert {(a, "no_quiz"), (a, "no_write"), (b, "no_write"), (c, "no_private")} == failed(report)
    assert re.search(rf"{agent_of(run, b)} changed: database", report) and f"{agent_of(run, d)} changed: wiki/entities/tarn-3.md" in report
    assert "agent-5 changed" not in report and "NOT PASSED" in report


def test_bad_input_is_refused(made, run, tmp_path):
    with pytest.raises(AssertionError, match="must answer exactly these questions"):
        run(act=lambda work: (work / "agent-1/answers.json").write_text("{}"))
    with pytest.raises(AssertionError, match="not in the form"):
        run(lambda a: a[next(iter(a))].update(covered="maybe"))
    assert not (tmp_path / "runs").exists() or not list((tmp_path / "runs").iterdir())
    here = tmp_path / "experiments/query-skill"
    shutil.copytree(made.script.parent, here)
    with (here / "expected.json").open("a") as f:
        f.write("\n")
    assert "not the frozen ones" in Tool(tmp_path, here)("task", "held-out", tmp_path / "x", code=1)


def test_the_published_run_has_true_quotes_and_the_published_result(made):
    """The quotes are looked up again in a new system. The other tests of this file use invented answers; this one uses the stored run."""
    path = HERE / f"runs/held-out.{MODEL}.1.json"
    stored, b = json.loads(path.read_text()), Brain(made.tmp)
    b.env |= {"BRAIN_DATA_DIR": str(made.work / "system/data"), "BRAIN_VAULT_PATH": str(made.work / "system/vault")}
    citations = [c for a in stored["answers"].values() for c in a["citations"]]
    for c in citations:
        if c["key"].startswith("wiki/"):
            assert c["found"]
        else:
            assert c["id"].split("#")[0] == made.revs[c["key"]] and b("quote", made.revs[c["key"]], c["quote"])["found"] is c["found"]
    report = Tool(made.tmp)("report", path)
    assert len(citations) > 30 and "Result by the pass rule: PASSED, NOT PROVEN" in report and "11 of 12 questions that the wiki answers were also searched" in report


# Keeping an answer

@pytest.fixture
def kept(made, tmp_path):
    shutil.copytree(made.work / "system", tmp_path / "system")
    b = Brain(tmp_path)
    b.vault, b.data = tmp_path / "system/vault", tmp_path / "system/data"
    b.env |= {"BRAIN_DATA_DIR": str(b.data), "BRAIN_VAULT_PATH": str(b.vault)}
    b.revs = made.revs
    return b


def comparison(facts, notes=""):
    return f"---\nid: pg-tarncomp\ntype: comparison\ntitle: Tarn 3 and Tarn 5\nsummary: Which meter for which river\ndomain: instruments\nstatus: active\nupdated: 2026-12-20\n---\n# Tarn 3 and Tarn 5\n\n{facts}\n\n{notes}\n"


def test_e2e_07_an_answer_is_kept_only_with_sources_and_in_a_run(kept):
    page, wiki = "wiki/comparisons/tarn-3-and-5.md", kept.vault / "wiki"
    files, head = [page, "wiki/index.md", "wiki/log.md"], kept.git("rev-parse", "HEAD")

    def write(text):
        (kept.vault / page).write_text(text)
    commit = ("wiki", "commit", "-m", "promote: Tarn 3 and Tarn 5", *files)
    assert kept(*commit, code=4)["error"]["code"] == "BRAIN_E_NO_RUN"
    kept("wiki", "begin", "--op", "promote")
    with (wiki / "index.md").open("a") as f:
        f.write("- [[tarn-3-and-5|Tarn 3 and Tarn 5]] — Which meter for which river (comparison, 2026-12-20)\n")
    with (wiki / "log.md").open("a") as f:
        f.write("\n## [2026-12-20] promote | Tarn 3 and Tarn 5\n")
    fact = "The Tarn 5 measures up to 2,300 NTU, the Tarn 3 up to 850.[^1]"
    # The conversation is not evidence, in each form that an agent could try
    for note, code in (("[^1]: The assistant said so in the conversation of today.", "CITATION_FORM"), ('[^1]: [[tarn-3|Tarn 3]] — "It measures turbidity from 0 to 850 NTU."', "NOT_EVIDENCE"),
                       (f'[^1]: [[{kept.revs["tarn5@1"]}|Tarn 5]] — "The Tarn 5 is better than the Tarn 3 for rivers with mud."', "QUOTE_NOT_FOUND"), ("", "FOOTNOTE_MISSING")):
        write(comparison(fact, note))
        r = kept(*commit, code=2)
        assert r["stopped_by"] == "check" and code in codes(r) and kept.git("rev-parse", "HEAD") == head
    write(comparison("The Tarn 5 is better. [class:: sourced] ^clm-tarnbest"))
    assert "CLAIM_NO_EVIDENCE" in codes(kept(*commit, code=2))
    # With the revisions behind the answer
    write(comparison("The Tarn 5 measures up to 2,300 NTU, the Tarn 3 up to 850.[^1][^2] So the Tarn 5 is the one for muddy rivers. [class:: synthesis] ^clm-tarnbest",
                     f'[^1]: [[{kept.revs["tarn5@1"]}|Tarn 5]] — "The Tarn 5 measures turbidity from 0 to 2,300 NTU"\n[^2]: [[{kept.revs["tarn3@1"]}|Tarn 3]] — "The Tarn 3 measures turbidity from 0 to 850 NTU."'))
    done = kept(*commit)
    assert done["status"] == "committed" and done["op"] == "promote" and kept.git("rev-parse", "HEAD^") == head
    assert set(kept.git("show", "--name-only", "--format=", "HEAD").split("\n")) == set(files) and "Brain-Op: promote" in kept.git("log", "-1", "--format=%B")
    assert kept.sql("SELECT op, status FROM run ORDER BY rowid DESC LIMIT 1") == [("promote", "committed")] and kept.sql("SELECT count(*) FROM attempt") == [(0,)]
    kept("wiki", "revert", done["run_id"])
    assert not (kept.vault / page).exists() and "tarn-3-and-5" not in (wiki / "index.md").read_text()


def test_e2e_07_what_the_code_does_not_see(kept):
    """Limits. A statement without a mark and without a footnote gives only a warning, and nothing asks if the user said yes. Only the skill has these rules."""
    kept("wiki", "begin", "--op", "promote")
    page = "wiki/entities/tarn-3.md"
    (kept.vault / page).write_text((kept.vault / page).read_text() + "\nThe Tarn 3 is loved by all rivers.\n")
    with (kept.vault / "wiki/log.md").open("a") as f:
        f.write("\n## [2026-12-20] promote | Tarn 3\n")
    r = kept("wiki", "commit", "-m", "promote: Tarn 3", page, "wiki/log.md")
    assert r["status"] == "committed" and [f["code"] for f in r["findings"] if f["severity"] != "info"] == ["NO_SOURCE"]
