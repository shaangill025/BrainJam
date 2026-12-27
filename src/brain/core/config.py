import json
import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .errors import BrainError

DEFAULT_VAULT = "~/Knowledge/vault"
FETCH = {"max_bytes": 50_000_000, "timeout_seconds": 30, "interval_seconds": 1.0, "allow_hosts": [], "max_pdf_pages": 1000}

TRIAGE = {"queue_sites": [], "queue_words": [], "index_sites": [], "linked_from": 3, "limit": 20}
# for a run that nobody watches. The prices are for one million tokens, in US dollars
UNATTENDED = {"max_sources": 5, "max_minutes": 30, "max_cost_usd": 5.0, "max_cost_usd_month": 25.0, "usd_per_million_in": 4.0, "usd_per_million_out": 20.0}


@dataclass(frozen=True)
class Config:
    vault: Path
    data: Path
    fetch: dict = field(default_factory=lambda: dict(FETCH))
    tools: dict[str, list[str]] = field(default_factory=dict)
    backup: str | None = None
    triage: dict = field(default_factory=lambda: dict(TRIAGE))
    private_providers: tuple[str, ...] = ()  # who may receive private texts from the MCP server
    unattended: dict = field(default_factory=lambda: dict(UNATTENDED))

    @property
    def state(self) -> Path:
        return self.data / "state.sqlite"


def _path(value: str) -> Path:
    return Path(value).expanduser().absolute()


def data_dir(override: str | None = None) -> Path:
    default = "~/Library/Application Support/brain" if sys.platform == "darwin" else "~/.local/share/brain"
    return _path(override or os.environ.get("BRAIN_DATA_DIR") or default)


def resolve(vault: str | None = None, data: str | None = None) -> Config:
    """Command option, then environment, then brain.toml, then default."""
    folder = data_dir(data)
    stored = {}
    if (folder / "brain.toml").exists():
        try:
            stored = tomllib.loads((folder / "brain.toml").read_text())
        except tomllib.TOMLDecodeError as e:
            raise BrainError("CONFIG_INVALID", f"brain.toml cannot be read: {e}", str(folder / "brain.toml"))
    return Config(_path(vault or os.environ.get("BRAIN_VAULT_PATH") or stored.get("vault_path") or DEFAULT_VAULT), folder, _fetch(stored.get("fetch", {})), _tools(stored.get("tools", {})), _backup(stored.get("backup", {})), _triage(stored.get("triage", {})), _mcp(stored.get("mcp", {})), _unattended(stored.get("unattended", {})))


def _fetch(stored: dict) -> dict:
    for key, value in stored.items():
        right = isinstance(value, list) and all(isinstance(v, str) for v in value) if key == "allow_hosts" else type(value) in (int, float) and value >= 0
        if key not in FETCH or not right:
            raise BrainError("CONFIG_INVALID", f"[fetch] {key} in brain.toml is unknown or has a wrong value", f"Known: {', '.join(FETCH)}")
    return {**FETCH, **stored}


def _backup(stored) -> str | None:
    if not isinstance(stored, dict) or set(stored) - {"folder"} or not isinstance(stored.get("folder", ""), str):
        raise BrainError("CONFIG_INVALID", "[backup] in brain.toml needs only: folder = \"/path/on/another/disk\"")
    return stored.get("folder") or None


def _triage(stored) -> dict:
    for key, value in stored.items() if isinstance(stored, dict) else [("", None)]:
        right = isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value) if isinstance(TRIAGE.get(key), list) else type(value) is int and value >= 0
        if key not in TRIAGE or not right:
            raise BrainError("CONFIG_INVALID", f"[triage] {key} in brain.toml is unknown or has a wrong value", "Lists of texts: queue_sites, queue_words, index_sites. Numbers: linked_from, limit")
    return {**TRIAGE, **stored}


def _mcp(stored) -> tuple[str, ...]:
    names = stored.get("private_providers", []) if isinstance(stored, dict) and not set(stored) - {"private_providers"} else None
    if not isinstance(names, list) or not all(isinstance(x, str) and x for x in names):
        raise BrainError("CONFIG_INVALID", "[mcp] in brain.toml needs only: private_providers = [\"name\"]")
    return tuple(names)


def _unattended(stored) -> dict:
    for key, value in stored.items() if isinstance(stored, dict) else [("(table)", None)]:
        if key not in UNATTENDED or type(value) not in (int, float) or not 0 <= value < 1e9 or key.startswith("usd_") and not value:  # a price of 0 would switch the limit off
            raise BrainError("CONFIG_INVALID", f"[unattended] {key} in brain.toml is unknown or has a wrong value", f"Known: {', '.join(UNATTENDED)}")
    return {**UNATTENDED, **stored}


def _tools(stored) -> dict[str, list[str]]:
    """Importers from other projects: [tools.NAME] command = ["program", "argument", "{file}"]. There is no shell."""
    tools = {}
    for name, value in stored.items() if isinstance(stored, dict) else [("tools", None)]:
        command = value.get("command") if isinstance(value, dict) and set(value) == {"command"} else None
        if not isinstance(command, list) or not command or not all(isinstance(p, str) and p for p in command):
            raise BrainError("CONFIG_INVALID", f"[tools.{name}] in brain.toml needs only: command = [\"program\", \"argument\"]")
        tools[name] = command
    return tools


def load() -> Config:
    cfg = resolve()
    if not (cfg.data / "brain.toml").exists():
        raise BrainError("NOT_INITIALIZED", f"No brain.toml in {cfg.data}", "Run: brain init --vault <folder>")
    return cfg


def render(cfg: Config) -> bytes:
    return f"# Settings for brain. No secrets here.\nvault_path = {json.dumps(str(cfg.vault))}\npersonal_in_git = false\n".encode()
