"""End-to-end tests only (ADR-0019). Each test runs the installed `brain` command against a temporary vault with real Git and SQLite."""
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


def pytest_addoption(parser):
    parser.addoption("--part", metavar="N/M", help="run only every M-th test, from the N-th one. The parts 1 to M together are all tests. It needs the =, for example --part=1/3")


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    if part := config.getoption("--part"):
        if not (m := re.fullmatch(r"([1-9])/([1-9])", part)) or m[1] > m[2]:
            raise pytest.UsageError(f"--part=N/M, for example --part=1/3, and not {part}")
        n, of = int(m[1]), int(m[2])
        config.hook.pytest_deselected(items=[x for i, x in enumerate(items) if i % of != n - 1])
        items[:] = items[n - 1::of]


class Brain:
    def __init__(self, tmp: Path):
        self.tmp, self.vault, self.data = tmp, tmp / "vault", tmp / "data"
        home = tmp / "home"
        home.mkdir()
        keep = {k: v for k, v in os.environ.items() if not k.startswith(("BRAIN_", "GIT_"))}
        # HOME and the Git settings are replaced, so a test can never reach the user's own vault or data
        self.env = {**keep, "HOME": str(home), "BRAIN_DATA_DIR": str(self.data), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}

    def __call__(self, *args, code=0, env=None):
        r = subprocess.run([Path(sys.executable).parent / "brain", *map(str, args), "--json"], capture_output=True, text=True, env={**self.env, **(env or {})})
        assert r.returncode == code, (r.returncode, r.stdout, r.stderr)
        assert not r.stderr, r.stderr
        return json.loads(r.stdout)

    def init(self):
        return self("init", "--vault", self.vault)

    def git(self, *args):
        return subprocess.run(["git", "-C", self.vault, "-c", "user.name=user", "-c", "user.email=u@localhost", *args],
                              capture_output=True, text=True, check=True, env=self.env).stdout.strip()

    def sql(self, query, *args):
        c = sqlite3.connect(self.data / "state.sqlite")
        try:
            return c.execute(query, args).fetchall()
        finally:
            c.close()

    def file(self, name, text):
        p = self.tmp / name
        p.write_bytes(text if isinstance(text, bytes) else text.encode())
        return p


@pytest.fixture
def brain(tmp_path):
    return Brain(tmp_path)


@pytest.fixture
def ready(brain):
    brain.init()
    return brain


def codes(report):
    return {f["code"] for f in report["findings"]}


@pytest.fixture
def site():
    from site_fixture import Site
    s = Site()
    yield s
    s.close()


@pytest.fixture
def web(ready, site):
    """A vault that may read the local test site, and no other local address."""
    settings = ready.data / "brain.toml"
    base = settings.read_text()

    def limits(**values):
        lines = {"interval_seconds": 0, **values}
        settings.write_text(base + f'[fetch]\nallow_hosts = ["{site.host}"]\n' + "".join(f"{k} = {v}\n" for k, v in lines.items()))
    limits()
    ready.limits = limits
    return ready


def table_rows(text):
    """The rows of all tables, split as Markdown does it: at each `|` without a backslash. Each row must have as many cells as the head of its table."""
    out, width = [], 0
    for line in text.split("\n"):
        if not line.startswith("|"):
            width = 0
            continue
        cells = [x.strip() for x in re.split(r"(?<!\\)\|", line)]
        assert cells[0] == cells[-1] == "" and len(cells) == (width or len(cells)), line
        width = len(cells)
        out += [cells[1:-1]] if line.startswith("| ") else []
    return out
