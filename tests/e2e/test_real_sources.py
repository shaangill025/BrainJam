"""The questions to 20 real pages (experiments/real-sources). ALL ANSWERS HERE ARE INVENTED TEST DATA. The pages themselves are not in the repository."""
import json
import re
import shutil
import subprocess
import sys

import pytest
from conftest import ROOT

HERE = ROOT / "experiments/real-sources"
WANT = json.loads((HERE / "expected.json").read_text())


@pytest.fixture
def real(ready, tmp_path):
    """The program with a knowledge base of two invented pages in the place of the real ones."""
    private = tmp_path / "private"
    system = private / "system"
    system.mkdir(parents=True)
    f = ready.file("lock.md", "# Locks\n\nA PENDING lock keeps new readers out.\n")
    ready("ingest", f, "--url", "https://www.sqlite.org/lockingv3.html")
    shutil.copytree(ready.vault, system / "vault")
    shutil.copytree(ready.data, system / "data")

    def call(*args, code=0):
        r = subprocess.run([sys.executable, HERE / "real.py", *map(str, args)], capture_output=True, text=True, env={**ready.env, "REAL_PRIVATE": str(private), "REAL_RESULT": str(tmp_path / "result.json")})
        assert r.returncode == code, (r.stdout, r.stderr)
        return r.stdout + r.stderr
    call.tmp, call.rev = tmp_path, next((system / "vault/raw").glob("*/*.md")).stem
    return call


def answers(real, change=lambda q, a: a):
    """Each agent says that nothing is covered, except for the question about the lock."""
    folder = real.tmp / "tasks"
    real("task", folder)
    lock = next(q for q, w in WANT.items() if w["from"] == [["locking@1"]])
    for n in range(1, 6):
        own = folder / f"agent-{n}"
        ids = re.findall(r"^- `(r\d+)`:", (own / "TASK.md").read_text(), re.M)
        assert len(ids) == 8
        say = {q: {"answer": "Not in your knowledge base.", "covered": "no", "basis": [], "citations": []} for q in ids}
        if lock in say:
            say[lock] = {"answer": "The PENDING lock.", "covered": "yes", "basis": ["source"], "citations": [{"id": real.rev, "quote": "A PENDING lock keeps new readers out."}]}
        (own / "answers.json").write_text(json.dumps({q: change(q, a) for q, a in say.items()}))
    real("add", folder, "--model", "claude-opus-5-6")
    return lock, json.loads((real.tmp / "result.json").read_text()), real("report")


def test_the_stored_result_fits_the_frozen_set_and_has_no_text_of_a_page():
    result = json.loads((HERE / "result.json").read_text())
    assert (HERE / "frozen").read_text().strip() == result["set"]
    out = subprocess.run([sys.executable, HERE / "real.py", "report"], capture_output=True, text=True, check=True).stdout
    assert "PASSED, NOT PROVEN" in out and "NOTE" not in out
    assert not [x for x in re.findall(r'"([^"]*)"', (HERE / "result.json").read_text()) if len(x) > 64] and set(result["answers"]) == set(WANT)
    tracked = subprocess.run(["git", "ls-files", HERE], capture_output=True, text=True, check=True, cwd=ROOT).stdout.split()
    assert not [f for f in tracked if "private" in f]
    assert all(set(v) == {"url", "body_sha256", "observed_at", "characters"} for v in json.loads((HERE / "sources.json").read_text()).values())


def test_a_right_and_a_missing_answer(real):
    lock, result, out = answers(real)
    assert all(result["answers"][lock]["checks"].values()) and re.search(r" 1 of 30 +0 +29 +90%  Correct", out) and re.search(r"10 of 10 +0 +0 +90%  Abstains", out) and "NOT PASSED" in out
    assert "PENDING" not in (real.tmp / "result.json").read_text()  # no answer and no quote


def test_a_false_quote_and_an_invented_answer_are_wrong(real):
    empty = next(q for q, w in WANT.items() if w["kind"] == "none")

    def change(q, a):
        if a["citations"]:
            a["citations"][0]["quote"] = "The PENDING lock stops everybody."
        return {**a, "answer": "It is 60.", "covered": "yes"} if q == empty else a
    lock, result, out = answers(real, change)
    assert result["answers"][lock]["checks"]["quotes"] is False and result["answers"][lock]["checks"]["correct"] is True and result["answers"][empty]["checks"]["abstains"] is False
    assert re.search(r" 9 of 10 +0 +1 +90%  Abstains", out) and f"{empty} abstains: wrong" in out
