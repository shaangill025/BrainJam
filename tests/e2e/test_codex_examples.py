"""The Codex examples in docs/examples/host-permissions/codex. The real program is tested by experiments/injection/codex_rules.py, because it is not in this project."""
import re
import subprocess
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from conftest import ROOT

HERE = ROOT / "docs/examples/host-permissions/codex"
STRICT = ["allow", "prompt", "forbidden"]


def decision(rules, words):
    """The strictest rule whose pattern is the start of the command, or None. This is how Codex compares."""
    hit = [r["decision"] for r in rules if len(r["pattern"]) <= len(words) and all(w == p or isinstance(p, list) and w in p for p, w in zip(r["pattern"], words, strict=False))]
    return max(hit, key=STRICT.index, default=None)


def test_each_command_of_brain_has_a_rule_and_private_text_never_comes_without_a_question(ready):
    rules = []
    exec((HERE / "brain.rules").read_text(), {"prefix_rule": lambda **r: rules.append(r)})  # the file is a small subset of Python

    def tell(words):
        return subprocess.run([Path(sys.executable).parent / "brain", *words, "--help"], capture_output=True, text=True, env=ready.env, check=True).stdout

    def leaves(level):
        with ThreadPoolExecutor(4) as pool:
            texts = list(pool.map(tell, level))
        below, found = [], {}
        for words, text in zip(level, texts, strict=True):
            m = re.search(r"\{([\w,\s-]+)\}\s+\.\.\.", text)
            if m:
                below += [[*words, x.strip()] for x in m[1].split(",")]
            else:
                found[" ".join(words)] = text
        return found | (leaves(below) if below else {})
    commands = leaves([[]])
    assert len(commands) > 60 and {"search", "wiki commit", "learner attempt add"} <= set(commands)
    got = {c: decision(rules, ["brain", *c.split()]) for c in commands}
    assert not [c for c, d in got.items() if d is None]
    assert {c for c, d in got.items() if d == "allow"} == {"quote", "wiki status", "wiki check"}
    assert not [c for c, text in commands.items() if "--private" in text and got[c] == "allow"]
    assert "forbidden" == got["restore"] == got["mcp"] and got["forget"] == got["ingest"] == got["change decide"] == "prompt"
    for r in rules:
        assert all(decision([r], re.findall(r"'[^']*'|\S+", x)) for x in r["match"]) and not any(decision([r], x.split()) for x in r.get("not_match", []))


def test_a_profile_opens_only_the_folder_of_its_skill():
    writes = {"kb-query": set(), "kb-ingest": {"wiki"}, "tutor": {"/tmp/brain-tutor"}}
    for name, open_ in writes.items():
        c = tomllib.loads((HERE / f"{name}.config.toml").read_text())
        p = c["permissions"][name]
        files = p["filesystem"] | p["filesystem"][":workspace_roots"]
        assert {k for k, v in files.items() if v == "write"} == open_ and files["."] == files[":slash_tmp"] == "read" and "deny" not in files.values()
        assert c["default_permissions"] == name and c["approval_policy"] == "on-request" and c["approvals_reviewer"] == "user" and c["web_search"] == "disabled"
        assert p["network"] == {"enabled": False} and "extends" not in p and not any(c["features"].values()) and not {"sandbox_mode", "sandbox_workspace_write"} & set(c)
