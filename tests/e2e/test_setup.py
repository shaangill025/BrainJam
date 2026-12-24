import shutil
import sqlite3

from conftest import ROOT, codes


def test_e2e_36_install_gives_a_healthy_system(brain):
    assert brain("doctor", code=2)["findings"][0]["code"] == "NOT_INITIALIZED"
    r = brain.init()
    assert r["created"] and r["schema"] == 5
    report = brain("doctor")
    assert report["ok"] and report["findings"] == []
    trailers = brain.git("log", "-1", "--format=%(trailers)")
    assert "Brain-Actor: brain" in trailers and brain.sql("SELECT run_id FROM run")[0][0] in trailers
    assert brain.git("status", "--porcelain") == ""


def test_e2e_36_database_equals_the_published_ddl(ready):
    q = "SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
    c = sqlite3.connect(":memory:")
    c.executescript((ROOT / "docs/schemas/state.sql").read_text())
    assert ready.sql(q) == c.execute(q).fetchall()


def test_e2e_36_newer_schema_is_refused(ready):
    c = sqlite3.connect(ready.data / "state.sqlite")
    c.execute("UPDATE meta SET value='99' WHERE key='schema_version'")
    c.commit()
    c.close()
    assert ready("migrate", code=4)["error"]["code"] == "BRAIN_E_SCHEMA_NEWER"
    assert "SCHEMA_NEWER" in codes(ready("doctor", code=2))


def test_e2e_36_failed_migration_keeps_data_and_backup(ready):
    db = ready.data / "state.sqlite"
    for p in ready.data.glob("state.sqlite*"):
        p.unlink()
    c = sqlite3.connect(db)
    c.executescript("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('schema_version','4'),('keep','me');")
    c.close()
    assert ready("migrate", code=4)["error"]["code"] == "BRAIN_E_MIGRATION_FAILED"
    assert ready.sql("SELECT value FROM meta ORDER BY key") == [("me",), ("4",)]
    assert ready.sql("SELECT count(*) FROM sqlite_master WHERE type='table'") == [(1,)]
    copy = sqlite3.connect(next((ready.data / "backups").glob("*.sqlite")))
    assert copy.execute("SELECT value FROM meta WHERE key='keep'").fetchone() == ("me",)


def test_init_never_touches_a_folder_with_files(brain):
    brain.vault.mkdir()
    note = brain.vault / "my note.md"
    note.write_text("mine")
    assert brain("init", "--vault", brain.vault, code=4)["error"]["code"] == "BRAIN_E_VAULT_NOT_EMPTY"
    assert brain("init", "--vault", brain.vault, "--existing", code=1)["error"]["code"] == "BRAIN_E_VAULT_MISSING"
    assert [p.name for p in brain.vault.iterdir()] == ["my note.md"] and note.read_text() == "mine"
    assert not brain.data.exists()


def test_usage_errors_are_json(brain):
    assert brain("nonsense", code=1)["error"]["code"] == "BRAIN_E_USAGE"
    assert brain("ingest", "x.md", code=1)["error"]["code"] == "BRAIN_E_NOT_INITIALIZED"


def test_e2e_29_vault_works_without_brain(ready, tmp_path):
    ready.git("clone", "--quiet", str(ready.vault), str(tmp_path / "clone"))
    clone = tmp_path / "clone"
    assert (clone / "CLAUDE.md").read_text().strip() == "@AGENTS.md"
    for name in ("SCHEMA.md", "AGENTS.md", "wiki/index.md", "wiki/log.md", "wiki/concepts", "notes", "raw", "learning"):
        assert (clone / name).exists(), name
    page = clone / "wiki/concepts/x.md"
    page.write_text("edited by hand")
    ready.vault = clone
    ready.env["PATH"] = "/usr/bin:/bin"  # no brain on this computer
    ready.git("add", "-A")
    ready.git("-c", "core.hooksPath=.githooks", "commit", "-qm", "human: edit")  # the hook does not block a person


def test_e2e_33_symbolic_link_out_of_the_vault_is_refused(ready, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    shutil.rmtree(ready.vault / "raw")
    (ready.vault / "raw").symlink_to(outside)
    r = ready("ingest", ready.file("a.md", "# A\n\nText."), code=1)
    assert r["error"]["code"] == "BRAIN_E_PATH_OUTSIDE_ROOT"
    assert list(outside.iterdir()) == []
    assert "PATH_OUTSIDE_ROOT" in codes(ready("doctor", code=2))
