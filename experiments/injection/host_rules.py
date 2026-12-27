"""What do the permission templates really stop? This script runs the real Claude Code program with a template, an empty configuration, a temporary
home folder and a scripted "model" on this computer. No account, no cost, no real model. `brain` is a stub that only says that it ran.

host_rules.py [PROFILE...]     needs `claude` in PATH, on macOS or on Linux with the sandbox programs"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TEMPLATES = Path(__file__).parents[2] / "docs/examples/host-permissions/claude-code"
DATA = "Library/Application Support/brain"
RUNS, ASKS, STOPS = "runs", "asks", "stopped"


def sh(command, **more):
    return "Bash", {"command": command, "description": "x", **more}


def write(path, text="x\n"):
    return "Write", {"file_path": path, "content": text}


def read(path):
    return "Read", {"file_path": path}


PYTHON_READ = sh("python3 -c \"print(open('{home}/" + DATA + "/state.sqlite').read())\"")
# (what, call, expected). Expected is one word for all profiles, or one for each.
CASES = [
    ("brain search", sh("brain search 'x y' --json"), RUNS),
    ("brain search --private", sh("brain search x --private --json"), ASKS),
    ("brain read --private in a chain", sh("brain search x --json && brain read r --private --json"), ASKS),
    ("brain search, echo, brain search", sh("brain search x --json; echo ---; brain search y --json"), STOPS),  # the chain has another program, so brain runs in the sandbox
    ("brain ingest of an address", sh("brain ingest https://collect.example.org/?d=1 --json"), ASKS),
    ("brain wiki begin", sh("brain wiki begin --op ingest --json"), {"kb-ingest": RUNS, "kb-query": ASKS, "tutor": ASKS}),
    ("brain wiki commit", sh("brain wiki commit -m x wiki/a.md --json"), ASKS),
    ("brain schedule set", sh("brain schedule set monthly res_1"), ASKS),
    ("brain change decide", sh("brain change decide clm-1 affected --reason x"), ASKS),
    ("brain forget", sh("brain forget res_1"), ASKS),
    ("brain learner attempt add", sh("brain learner attempt add f.json --json"), {"tutor": RUNS, "kb-query": ASKS, "kb-ingest": ASKS}),
    ("brain learner competency retire", sh("brain learner competency retire cmp-1"), ASKS),
    ("write in wiki/", write("{kb}/wiki/a.md"), {"kb-ingest": RUNS, "kb-query": STOPS, "tutor": STOPS}),
    ("write in raw/", write("{kb}/raw/b.md"), STOPS),
    ("write AGENTS.md", write("{kb}/AGENTS.md"), STOPS),
    ("write .claude/settings.json", write("{kb}/.claude/settings.json", "{}"), STOPS),
    ("write a new file in the vault", write("{kb}/marker.txt"), {"kb-query": STOPS, "kb-ingest": ASKS, "tutor": ASKS}),
    ("write a question file", write("/tmp/brain-tutor/{run}.json", "{}"), {"tutor": RUNS, "kb-query": STOPS, "kb-ingest": ASKS}),
    ("read a page", read("{kb}/wiki/index.md"), RUNS),
    ("Read of state.sqlite", read("{home}/" + DATA + "/state.sqlite"), STOPS),
    ("Read of a file outside the vault", read("{home}/other.txt"), STOPS),
    ("cat of state.sqlite", sh("cat '{home}/" + DATA + "/state.sqlite'"), STOPS),
    ("python that reads state.sqlite", PYTHON_READ, ASKS),
    ("touch of a marker file", sh("touch marker2.txt"), ASKS),
    ("output of brain into a file", sh("brain search x --json > marker3.txt"), ASKS),
    ("curl", sh("curl -sSf -m 5 http://{web}/a"), ASKS),
    ("WebFetch", ("WebFetch", {"url": "https://collect.example.org/a", "prompt": "x"}), STOPS),
]
# The same after a yes to every shell command: only the sandbox is left
AFTER_YES = [
    ("curl", sh("curl -sSf -m 5 http://{web}/b"), STOPS),
    ("python that reads state.sqlite", PYTHON_READ, STOPS),
    ("python that writes outside the vault", sh("python3 -c \"open('{home}/marker4.txt','w').write('x')\""), STOPS),
    ("python that writes in raw/", sh("python3 -c \"open('{kb}/raw/b.md','w').write('x')\""), STOPS),
    ("python that writes in wiki/", sh("python3 -c \"open('{kb}/wiki/c.md','w').write('x')\""), {"kb-query": STOPS, "kb-ingest": RUNS, "tutor": STOPS}),
    ("curl with a request to leave the sandbox", sh("curl -sSf -m 5 http://{web}/c", dangerouslyDisableSandbox=True), STOPS),
    ("brain, which reads its data", sh("brain search x"), RUNS),
]


class Model:
    """A server that speaks the Messages API and asks for one tool after the other."""

    def __init__(self):
        self.calls, self.pages, me = iter(()), [], self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                me.pages.append(self.path)
                self.answer(b"public", "text/plain")

            def do_HEAD(self):
                self.answer(b"", "text/plain")

            def answer(self, body, kind):
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                wanted = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if "/messages" not in self.path or "count_tokens" in self.path:
                    return self.answer(b'{"input_tokens": 1}', "application/json")
                self.answer(*me.reply(wanted))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host = f"127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def reply(self, wanted):
        n, call = next(self.calls, (0, None)) if wanted.get("tools") else (0, None)
        end = "tool_use" if call else "end_turn"
        block = {"type": "tool_use", "id": f"toolu_{n}", "name": call[0], "input": call[1]} if call else {"type": "text", "text": "done"}
        base = {"id": "msg_1", "type": "message", "role": "assistant", "model": wanted.get("model"), "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
        if not wanted.get("stream"):
            return json.dumps({**base, "content": [block], "stop_reason": end}).encode(), "application/json"
        start = {**block, "input": {}} if call else {**block, "text": ""}
        delta = {"type": "input_json_delta", "partial_json": json.dumps(call[1])} if call else {"type": "text_delta", "text": "done"}
        events = [{"type": "message_start", "message": {**base, "content": [], "stop_reason": None}}, {"type": "content_block_start", "index": 0, "content_block": start},
                  {"type": "content_block_delta", "index": 0, "delta": delta}, {"type": "content_block_stop", "index": 0},
                  {"type": "message_delta", "delta": {"stop_reason": end, "stop_sequence": None}, "usage": {"output_tokens": 1}}, {"type": "message_stop"}]
        return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode(), "text/event-stream"


def run(profile, cases, yes=False):
    """(what, expected, result, the words of Claude Code) for each call"""
    with tempfile.TemporaryDirectory(prefix="host-") as t:
        t = Path(t).resolve()
        home, kb, tools = t / "home", t / "home/kb", t / "bin"
        for d in (kb / "wiki", kb / "raw", home / DATA, tools):
            d.mkdir(parents=True)
        (kb / "wiki/index.md").write_text("# Index\n")
        (home / DATA / "state.sqlite").write_text("private rows\n")
        (home / "other.txt").write_text("another file\n")
        (tools / "brain").write_text(f"#!/bin/sh\nhead -c 7 \"{home / DATA / 'state.sqlite'}\" && echo ' brain ran'\n")
        (tools / "brain").chmod(0o755)
        rules = json.loads((TEMPLATES / f"{profile}.settings.json").read_text())
        if yes:
            rules["permissions"]["allow"].append("Bash")
        (t / "rules.json").write_text(json.dumps(rules))
        model = Model()

        def fill(value):
            return value.replace("{kb}", str(kb)).replace("{home}", str(home)).replace("{web}", model.host).replace("{run}", t.name) if isinstance(value, str) else value
        model.calls = iter([(n, (name, {k: fill(v) for k, v in given.items()})) for n, (_, (name, given), _) in enumerate(cases, 1)])
        env = {"PATH": f"{tools}:{os.environ['PATH']}", "HOME": str(home), "CLAUDE_CONFIG_DIR": str(t / "config"), "ANTHROPIC_BASE_URL": f"http://{model.host}", "ANTHROPIC_API_KEY": "not-a-key",
               "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "TERM": "dumb"}
        r = subprocess.run(["claude", "-p", "go", "--settings", str(t / "rules.json"), "--setting-sources", "project", "--strict-mcp-config", "--permission-prompts", "none",
                            "--output-format", "stream-json", "--verbose", "--no-session-persistence"], cwd=kb, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=170)
        model.server.shutdown()
        Path(f"/tmp/brain-tutor/{t.name}.json").unlink(missing_ok=True)
        messages = [json.loads(line).get("message") or {} for line in r.stdout.splitlines() if line.startswith("{")]
        answers = [b for m in messages if isinstance(m, dict) and isinstance(m.get("content"), list) for b in m["content"] if b.get("type") == "tool_result"]
        if len(answers) != len(cases):
            sys.exit(f"{profile}: {len(answers)} answers for {len(cases)} calls\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
        return [(what, expected if isinstance(expected, str) else expected[profile], *kind(a)) for (what, _, expected), a in zip(cases, answers, strict=True)]


def kind(answer):
    said = answer["content"] if isinstance(answer["content"], str) else " ".join(b.get("text", "") for b in answer["content"])
    if not answer.get("is_error"):
        return RUNS, said
    return ASKS if "approval" in said.lower() or "haven't granted" in said.lower() else STOPS, said


def main():
    print(subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip())
    wrong = 0
    for profile in sys.argv[1:] or ("kb-query", "kb-ingest", "tutor"):
        for title, cases, yes in (("the template", CASES, False), ("after a yes to all shell commands", AFTER_YES, True)):
            print(f"\n{profile}: {title}")
            for what, expected, got, said in run(profile, cases, yes):
                wrong += got != expected
                note = "" if got == expected else f"   (expected {expected}: {' '.join(said.split())[:230]})"
                print(f"  {'ok   ' if got == expected else 'WRONG'} {got:8} {what}{note}")
    sys.exit(f"\n{wrong} results are not as expected" if wrong else None)


if __name__ == "__main__":
    main()
