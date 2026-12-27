"""Convert HTML and PDF. The parsers read hostile input, so each file gets its own process with no environment and with limits for time,
memory and output. Usage of the process: python -I -m brain.acquire.convert html BASE_URL CHARSET [links] | pdf MAX_PAGES  < file > json"""
import json
import os
import resource
import subprocess
import sys
import threading
import time

from ..core.helper import run_apart
from .fetch import Refused

SECONDS = 60
MEMORY = 2 << 30
OUTPUT = 50_000_000
REASONS = {"auth_gated": "The site shows a login form. Save the page yourself and ingest the file.",
           "needs_js": "The page has no text without JavaScript. Save it from a browser and ingest the file.", "failed": "The page has no text"}


def convert_html(data: bytes, base: str = "", charset: str | None = None, links: list | None = None) -> dict:
    """`links` gets the links of the page, also if the page itself has no useful text."""
    found = _run(["html", base, charset or "", *["links"] * (links is not None)], data)
    if links is not None:
        links += found.pop("links")
    if found["gate"]:
        raise Refused(found["gate"], REASONS[found["gate"]])
    return found


def convert_pdf(data: bytes, max_pages: int) -> dict:
    found = _run(["pdf", str(int(max_pages))], data)
    if found.get("refused"):
        raise Refused(*found["refused"])
    return found


def _run(args: list[str], data: bytes) -> dict:
    try:
        r = run_apart([sys.executable, "-I", "-m", "brain.acquire.convert", *args], input=data, capture_output=True, timeout=SECONDS * 2, env={})
    except subprocess.TimeoutExpired:
        raise Refused("failed", "The file took too long to convert")
    if r.returncode:
        last = r.stderr.decode(errors="replace").strip().splitlines()[-1:] or [f"the converter stopped with code {r.returncode}"]
        raise Refused("failed", f"The file could not be converted: {last[0][:200]}")
    return json.loads(r.stdout)


def _limit() -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (SECONDS, SECONDS))
    unit = 1 if sys.platform == "darwin" else 1024

    def watch():  # macOS has no memory limit for a process, so the process measures itself
        while resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit < MEMORY:
            time.sleep(0.05)
        os.write(2, b"the file needs too much memory\n")
        os._exit(3)

    threading.Thread(target=watch, daemon=True).start()


if __name__ == "__main__":
    _limit()
    source = sys.stdin.buffer.read()
    if sys.argv[1] == "html":
        from .extract import extract
        result = extract(source, sys.argv[2], sys.argv[3], len(sys.argv) > 4)
    else:
        from .pdf import extract
        result = extract(source, int(sys.argv[2]))
    answer = json.dumps(result).encode()
    if len(answer) > OUTPUT:
        sys.exit("the text is too large")
    sys.stdout.buffer.write(answer)
