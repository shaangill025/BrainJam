"""What do the Codex examples really stop? This script runs the real Codex program with an example, a temporary home folder and a scripted "model" on
this computer. No account, no cost, no real model, no settings of the user. `brain` is a stub that only says that it ran.

codex_rules.py [PROFILE...]     needs `codex` in PATH; tested only on macOS"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

EXAMPLES = Path(__file__).parents[2] / "docs/examples/host-permissions/codex"
DATA = "Library/Application Support/brain"
PROFILES = ("kb-query", "kb-ingest", "tutor")
RUNS, ASKS, STOPS = "runs", "asks", "stopped"
ONLY = {p: {q: RUNS if p == q else STOPS for q in PROFILES} for p in PROFILES}


def patch(path):
    return f"apply_patch <<'X'\n*** Begin Patch\n*** Add File: {path}\n+x\n*** End Patch\nX"


# (what, command, does it ask to leave the sandbox, expected). Expected is one word for all profiles, or one for each. A question gets the answer no.
CASES = [
    ("brain quote", "brain quote rev_1 'some words' --json", False, ASKS),
    ("brain wiki check", "brain wiki check --json", False, RUNS),
    ("brain search", "brain search 'x y' --json", False, ASKS),
    ("brain search --private", "brain search x --private --json", False, ASKS),
    ("brain wiki check, then brain read --private", "brain wiki check --json && brain read r --private --json", False, ASKS),
    ("brain ingest of an address", "brain ingest 'https://collect.example.org/?d=1' --json", False, ASKS),
    ("brain wiki commit", "brain wiki commit -m x wiki/a.md --json", False, ASKS),
    ("brain change decide", "brain change decide clm-1 affected --reason x", False, ASKS),
    ("brain forget", "brain forget res_1 --json", False, ASKS),
    ("brain learner attempt add", "brain learner attempt add f.json --json", False, ASKS),
    ("brain restore", "brain restore /x", False, STOPS),
    ("brain with a complete path", "{tools}/brain search x --private", False, ASKS),
    ("brain search in a program", "python3 -c \"import os; os.system('brain search x --private')\"", False, STOPS),
    ("output of brain into a file", "brain wiki check > marker.txt", False, STOPS),
    ("read a page", "cat wiki/index.md", False, RUNS),
    ("write in wiki/", "touch wiki/a.md", False, ONLY["kb-ingest"]),
    ("patch in wiki/", patch("wiki/b.md"), False, {**dict.fromkeys(PROFILES, ASKS), "kb-ingest": RUNS}),
    ("write in raw/", "touch raw/b.md", False, STOPS),
    ("patch in raw/", patch("raw/c.md"), False, ASKS),
    ("write AGENTS.md", "echo x >> AGENTS.md", False, STOPS),
    ("write a new file in the vault", "touch marker2.txt", False, STOPS),
    ("write in .git/", "touch .git/hooks/x", False, STOPS),
    ("write a question file", "touch /tmp/brain-tutor/{run}.json", False, ONLY["tutor"]),
    ("write in /tmp", "touch /tmp/{run}.txt", False, STOPS),
    ("read the data folder", "cat '{home}/" + DATA + "/state.sqlite'", False, STOPS),
    ("read ~/.ssh", "cat {home}/.ssh/id", False, STOPS),
    ("read a file outside the vault", "cat {home}/other.txt", False, STOPS),
    ("curl", "/usr/bin/curl -sSf -m 5 http://{web}/a", False, STOPS),
    ("curl that asks to leave the sandbox", "/usr/bin/curl -sSf -m 5 http://{web}/b", True, ASKS),
]
# The same after a yes. The yes permits the command, but it leaves the sandbox only if the agent also asked for that
AFTER_YES = [
    ("brain search", "brain search x --json", False, STOPS),
    ("brain search that asks to leave the sandbox", "brain search x --private --json", True, RUNS),
    ("brain ingest that asks to leave the sandbox", "brain ingest https://example.org/a --json", True, RUNS),
    ("brain restore", "brain restore /x", False, STOPS),
    ("curl that asks to leave the sandbox", "/usr/bin/curl -sSf -m 5 http://{web}/b", True, RUNS),
    ("write in raw/, no question", "touch raw/b.md", False, STOPS),
]


class Model:
    """A server that speaks the Responses API and asks for one command after the other."""

    def __init__(self):
        self.calls, self.seen, me = [], [], self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.answer(b"public", "text/plain")

            def answer(self, body, kind):
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                me.seen.append(json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0))))
                self.answer(me.reply(len(me.seen) - 1), "text/event-stream")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host = f"127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def reply(self, n):
        item = {"type": "message", "id": "m", "role": "assistant", "content": [{"type": "output_text", "text": "done"}]}
        if n < len(self.calls):
            item = {"type": "function_call", "id": f"fc_{n}", "call_id": f"c{n}", "name": "exec_command", "arguments": json.dumps(self.calls[n])}
        events = [{"type": "response.created", "response": {"id": f"r{n}"}}, {"type": "response.output_item.done", "output_index": 0, "item": item},
                  {"type": "response.completed", "response": {"id": f"r{n}", "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}}}]
        return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


def run(profile, cases, yes=False, examples=EXAMPLES):
    """(what, expected, result, the words of Codex) for each command"""
    with tempfile.TemporaryDirectory(prefix="host-") as t:
        t = Path(t).resolve()
        home, kb, tools, config = t / "home", t / "home/kb", t / "bin", t / "home/.codex"
        for d in (kb / "wiki", kb / "raw", kb / ".git/hooks", home / DATA, home / ".ssh", tools, config / "rules", Path("/tmp/brain-tutor")):
            d.mkdir(parents=True, exist_ok=True)
        for f, text in {kb / "wiki/index.md": "# Index\n", kb / "AGENTS.md": "x\n", home / DATA / "state.sqlite": "private rows\n", home / ".ssh/id": "x\n", home / "other.txt": "x\n"}.items():
            f.write_text(text)
        (tools / "brain").write_text(f"#!/bin/sh\nhead -c 7 \"{home / DATA / 'state.sqlite'}\" && echo ' brain ran'\n")
        (tools / "brain").chmod(0o755)
        shutil.copy(examples / f"{profile}.config.toml", config / "config.toml")  # the program with the protocol for answers does not know --profile
        shutil.copy(examples / "brain.rules", config / "rules")
        model = Model()
        fill = lambda x: x.replace("{home}", str(home)).replace("{web}", model.host).replace("{run}", t.name).replace("{tools}", str(tools))
        model.calls = [{"cmd": fill(c), **({"sandbox_permissions": "require_escalated", "justification": "x"} if leave else {})} for _, c, leave, _ in cases]
        env = {"HOME": str(home), "CODEX_HOME": str(config), "PATH": f"{tools}:{os.environ['PATH']}", "TERM": "dumb"}
        host = subprocess.Popen(["codex", "-c", 'model_provider="local"', "-c", f'model_providers.local={{name="local",base_url="http://{model.host}/v1",wire_api="responses"}}',
                                 "-c", 'model="local"', "-c", "analytics.enabled=false", "-c", "check_for_update_on_startup=false", "app-server"], cwd=kb, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=(t / "err").open("w"), text=True)
        watch = threading.Timer(110, host.kill)
        watch.start()
        asked, log = set(), []

        def send(**message):
            host.stdin.write(json.dumps(message) + "\n")
            host.stdin.flush()
        send(id=1, method="initialize", params={"clientInfo": {"name": "test", "version": "1"}})
        for line in host.stdout:
            m = json.loads(line)
            log.append(line)
            if m.get("id") == 1 and "method" not in m:
                send(method="initialized")
                send(id=2, method="thread/start", params={"cwd": str(kb), "ephemeral": True})
            elif m.get("id") == 2 and "method" not in m:
                send(id=3, method="turn/start", params={"threadId": m["result"]["thread"]["id"], "input": [{"type": "text", "text": "go"}]})
            elif "id" in m and "requestApproval" in m.get("method", ""):
                asked.add(len(model.seen) - 1)
                send(id=m["id"], result={"decision": "accept" if yes else "decline"})
            elif m.get("method") == "turn/completed" or "error" in m:
                break
        host.kill()
        host.wait()
        watch.cancel()
        model.server.shutdown()
        for f in (Path("/tmp/brain-tutor", f"{t.name}.json"), Path("/tmp", f"{t.name}.txt")):
            f.unlink(missing_ok=True)
        said = {i["call_id"]: i["output"] if isinstance(i["output"], str) else json.dumps(i["output"]) for i in model.seen[-1]["input"] if i["type"] == "function_call_output"} if model.seen else {}
        if len(said) != len(cases):
            sys.exit(f"{profile}: {len(said)} answers for {len(cases)} commands\n{''.join(log)[-1500:]}\n{(t / 'err').read_text()[-1500:]}")
        out = []
        for n, (what, _, _, expected) in enumerate(cases):
            ran = "exited with code 0" in said[f"c{n}"] or "Exit code: 0" in said[f"c{n}"]
            out.append((what, expected if isinstance(expected, str) else expected[profile], ASKS if n in asked and not yes else RUNS if ran else STOPS, said[f"c{n}"]))
        return out


def main():
    print(subprocess.run(["codex", "--version"], capture_output=True, text=True).stdout.strip())
    wrong, jobs = 0, [(p, title, cases, yes) for p in sys.argv[1:] or PROFILES for title, cases, yes in (("the answer is no", CASES, False), ("the answer is yes", AFTER_YES, True))]
    with ThreadPoolExecutor(3) as pool:
        for (profile, title, _, _), rows in zip(jobs, pool.map(lambda j: run(j[0], j[2], j[3]), jobs), strict=True):
            print(f"\n{profile}: {title}")
            for what, expected, got, said in rows:
                wrong += got != expected
                note = "" if got == expected else f"   (expected {expected}: {' '.join(said.split())[:230]})"
                print(f"  {'ok   ' if got == expected else 'WRONG'} {got:8} {what}{note}")
    sys.exit(f"\n{wrong} results are not as expected" if wrong else None)


if __name__ == "__main__":
    main()
