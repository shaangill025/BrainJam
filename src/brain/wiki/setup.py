from importlib import resources

from ..core import db
from ..core.config import Config, data_dir, render
from ..core.errors import BrainError
from ..core.git import activate, commit_as_brain, git
from ..core.ids import new_id
from ..core.paths import write_atomic
from ..core.revisions import finish_run, start_run

KEEP = ["raw", *(f"wiki/{d}" for d in ("topics", "concepts", "entities", "comparisons", "projects", "questions")), "notes", "learning"]
FILES = {"SCHEMA.md": "SCHEMA.md", "AGENTS.md": "AGENTS.md", "CLAUDE.md": "CLAUDE.md", ".gitignore": "gitignore",
         ".githooks/pre-commit": "pre-commit", "wiki/index.md": "index.md", "wiki/log.md": "log.md"}


def init(cfg: Config, existing: bool) -> dict:
    v = cfg.vault
    if cfg.data.resolve().is_relative_to(v.resolve()) or v.resolve().is_relative_to(cfg.data.resolve()):
        raise BrainError("DATA_IN_VAULT", "The data folder and the vault must be separate folders")
    ours = (v / "SCHEMA.md").exists() and (v / ".git").exists()
    if existing and not ours:
        raise BrainError("VAULT_MISSING", f"{v} has no SCHEMA.md and Git repository", "Clone the vault first")
    if not existing and v.exists() and any(v.iterdir()):
        raise BrainError("VAULT_NOT_EMPTY", f"{v} is not empty. Nothing was changed.", "Choose a new folder, or use --existing for a vault made by brain", 4)
    if not existing:
        v.mkdir(parents=True, exist_ok=True)
        git(v, "init", "--quiet", "-b", "main")
    cfg.data.mkdir(parents=True, exist_ok=True)
    cfg.data.chmod(0o700)  # learner records and private text
    schema = db.migrate(cfg.state)
    commit = None
    if not existing:
        commit = _create(cfg)
    for private in ("personal/sessions", "dashboards"):
        (v / private).mkdir(parents=True, exist_ok=True)
    activate(v, cfg.data)
    if not (cfg.data / "brain.toml").exists():
        write_atomic(cfg.data, "brain.toml", render(cfg))
    hint = None if cfg.data == data_dir() else f"Set BRAIN_DATA_DIR={cfg.data} for later commands"
    return {"vault": str(v), "data": str(cfg.data), "created": not existing, "commit": commit, "schema": schema["to"], "hint": hint}


def _create(cfg: Config) -> str | None:
    templates = resources.files("brain.wiki.templates")
    for target, source in FILES.items():
        write_atomic(cfg.vault, target, templates.joinpath(source).read_bytes())
    (cfg.vault / ".githooks/pre-commit").chmod(0o755)
    keep = [f"{d}/.gitkeep" for d in KEEP]
    for path in keep:
        write_atomic(cfg.vault, path, b"")
    c, run = db.open_state(cfg.state), new_id("run")
    try:
        start_run(c, run, "change")
        commit = commit_as_brain(cfg.vault, [*FILES, *keep], "change: create vault", run, "change")
        finish_run(c, run, commit)
    finally:
        c.close()
    return commit
