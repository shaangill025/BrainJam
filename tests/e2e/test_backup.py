import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import time

import jsonschema
import pytest
from conftest import ROOT, codes

SCHEMA = json.loads((ROOT / "docs/schemas/contracts.schema.json").read_text())


def tree(root, *skip):
    """Path, content and mode of every file."""
    return {p.relative_to(root).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mode & 0o777)
            for p in root.rglob("*") if p.is_file() and p.relative_to(root).parts[0] not in skip}


def valid(result, name):
    jsonschema.validate(result, {"$ref": f"#/$defs/{name}", **SCHEMA})
    return result


@pytest.fixture
def full(ready):
    """A vault with a public and a private source, personal notes, and changes that are not committed."""
    ready.store = ready.tmp / "disk" / "copy"
    ready.store.parent.mkdir()
    ready.first = ready("ingest", ready.file("a.md", "# Alpha\n\nThe first text.\n"))
    ready.secret = ready("ingest", ready.file("s.md", "# Plan\n\nThe private text.\n"), "--sensitivity", "private")
    (ready.vault / "personal/sessions/day.md").write_text("private goals")
    (ready.vault / "notes/idée ünd 你好.md").write_text("draft, not committed")
    (ready.vault / "wiki/index.md").write_text("# Index\n\nchanged, not committed\n")
    settings = ready.data / "brain.toml"
    settings.write_text(settings.read_text() + "[fetch]\nmax_pdf_pages = 7\n")
    return ready


def move_away(brain):
    old = brain.tmp / "old"
    old.mkdir()
    brain.vault.rename(old / "vault")
    brain.data.rename(old / "data")
    return old


def test_e2e_21_lost_disk_everything_returns(full):
    r = valid(full("backup", full.store), "BackupResult")
    assert r["ok"] and codes(r) == {"BACKUP_SAME_DISK"}
    head, status, rows = full.git("rev-parse", "HEAD"), full.git("status", "--porcelain"), full.sql("SELECT * FROM revision ORDER BY rev_id")
    vault, blobs, private = tree(full.vault, ".git"), tree(full.data / "blobs"), tree(full.data / "restricted")
    move_away(full)
    assert full("backup", full.store, "--list")["snapshots"] == [r["snapshot"]]  # possible without a data folder
    start = time.time()
    done = valid(full("restore", full.store), "RestoreResult")
    assert done["ok"] and time.time() - start < 60 and done["vault"] == str(full.vault)
    assert (tree(full.vault, ".git"), tree(full.data / "blobs"), tree(full.data / "restricted")) == (vault, blobs, private)
    assert (full.git("rev-parse", "HEAD"), full.git("status", "--porcelain")) == (head, status) and "wiki/index.md" in status
    assert full.sql("SELECT * FROM revision ORDER BY rev_id") == rows and len(rows) == 2
    assert full.data.stat().st_mode & 0o777 == 0o700 and "max_pdf_pages = 7" in (full.data / "brain.toml").read_text()
    assert full("doctor")["findings"] == [] and full.git("fsck", "--no-dangling") == ""
    assert full("quote", full.secret["rev_id"], "The private text.")["found"]
    assert full("ingest", full.file("b.md", "# Beta\n\nMore.\n"))["status"] == "new_document"
    assert full.git("config", "core.hooksPath") == ".githooks" and full.git("config", "brain.data") == str(full.data)


def test_e2e_21_snapshot_older_than_the_last_source(full):
    full("backup", full.store)
    newer = full("ingest", full.file("n.md", "# Newer\n\nAfter the backup.\n"))
    full.git("add", "-A")
    full.git("commit", "-qm", "human: notes", "--no-verify")
    old = move_away(full)
    # the vault returns from a clone, which has no personal/ and no hook setting
    subprocess.run(["git", "clone", "-q", old / "vault", full.vault], check=True, env=full.env)
    (full.vault / "personal").mkdir()
    (full.vault / "personal/mine.md").write_text("new")
    done = full("restore", full.store, "--keep-vault")
    assert done["registered"] == 1 and done["restored_to"] in done["note"]
    assert codes(done) == {"BLOB_MISSING"}  # the original of the newer source was only in the lost folder
    assert {r[0] for r in full.sql("SELECT rev_id FROM revision")} == {full.first["rev_id"], full.secret["rev_id"], newer["rev_id"]}
    assert (full.vault / "personal/sessions/day.md").read_text() == "private goals" and (full.vault / "personal/mine.md").read_text() == "new"


def test_keep_vault_never_replaces_a_note(full):
    full("backup", full.store)
    day = full.vault / "personal/sessions/day.md"
    day.write_text("a later version")
    before = tree(full.vault, ".git")
    full.data.rename(full.tmp / "olddata")
    assert full("restore", full.store, "--keep-vault")["kept"] == ["personal/sessions/day.md"]
    assert tree(full.vault, ".git") == before


def test_restore_never_overwrites(full):
    full("backup", full.store)
    before = tree(full.tmp)
    assert full("restore", full.store, code=4)["error"]["code"] == "BRAIN_E_RESTORE_NOT_EMPTY"
    assert full("restore", full.store, "--vault", full.tmp / "v2", code=4)["error"]["code"] == "BRAIN_E_RESTORE_NOT_EMPTY"
    assert full("restore", full.store, "--data-dir", full.tmp / "d2", code=4)["error"]["code"] == "BRAIN_E_RESTORE_NOT_EMPTY"
    assert full("restore", full.store, "--keep-vault", code=4)["error"]["code"] == "BRAIN_E_RESTORE_NOT_EMPTY"
    assert full("restore", full.tmp / "nothing", code=1)["error"]["code"] == "BRAIN_E_BACKUP_NOT_FOUND"
    assert tree(full.tmp) == before


def test_restore_drill_beside_the_real_data(full):
    full("backup", full.store)
    before = tree(full.vault), tree(full.data / "blobs"), full.sql("SELECT * FROM document")
    v, d = full.tmp / "drill/vault", full.tmp / "drill/data"
    assert full("restore", full.store, "--vault", v, "--data-dir", d)["ok"]
    drill = {"BRAIN_DATA_DIR": str(d)}
    assert full("doctor", env=drill)["vault"] == str(v)
    full("ingest", full.file("d.md", "# Drill\n\nOnly in the drill.\n"), env=drill)
    assert (tree(full.vault), tree(full.data / "blobs"), full.sql("SELECT * FROM document")) == before


def test_second_backup_adds_only_changes_and_keeps_the_old(full):
    one = full("backup", full.store)
    two = full("backup", full.store)
    assert two["files_added"] == 0 and two["snapshot"] != one["snapshot"]
    (full.vault / "personal/sessions/day.md").write_text("changed")
    (full.vault / "notes/idée ünd 你好.md").unlink()
    three = full("backup", full.store)
    assert three["files_added"] == 1 and three["files"] == one["files"] - 1
    assert full("backup", full.store, "--list")["snapshots"] == [one["snapshot"], two["snapshot"], three["snapshot"]]
    move_away(full)
    full("restore", full.store, "--snapshot", one["snapshot"])
    assert (full.vault / "personal/sessions/day.md").read_text() == "private goals"


def test_damage_in_the_backup_is_found(full):
    r = full("backup", full.store)
    assert valid(full("backup", full.store, "--verify"), "BackupResult")["ok"]
    old = move_away(full)
    snap = full.store / "snapshots" / r["snapshot"]
    shared = max((full.store / "files").rglob("*"), key=lambda p: p.is_file() and p.stat().st_size)
    for path in [shared, *(snap / n for n in ("state.sqlite", "vault.bundle", "manifest.json", "brain.toml", "SHA256SUMS"))]:
        good = path.read_bytes()
        path.write_bytes(good[:10] + bytes([good[10] ^ 1]) + good[11:])
        assert codes(full("backup", full.store, "--verify", code=2)) == {"BACKUP_DAMAGED"}, path
        assert full("restore", full.store, code=2)["error"]["code"] == "BRAIN_E_BACKUP_DAMAGED"
        path.unlink()
        assert not full("backup", full.store, "--verify", code=2)["ok"], path
        path.write_bytes(good)
    assert sorted(p.name for p in full.tmp.iterdir() if p.name.startswith((".brain", "vault", "data"))) == []
    shared.unlink()
    (old / "vault").rename(full.vault)
    (old / "data").rename(full.data)
    assert full("backup", full.store)["files_added"] == 1 and full("backup", full.store, "--verify", "--snapshot", r["snapshot"])["ok"]


def test_problems_in_the_source(full):
    r = full("backup", full.store)
    blob = next(p for p in (full.data / "blobs").rglob("*") if p.is_file())
    good = blob.read_bytes()
    blob.write_bytes(good + b"x")
    bad = full("backup", full.store, code=2)
    assert codes(bad) == {"FILE_NOT_COPIED", "BACKUP_SAME_DISK"}
    assert (full.store / "files" / blob.name[:2] / blob.name).read_bytes() == good  # the good copy stays
    blob.write_bytes(good)
    locked = full.vault / "notes/locked"
    locked.mkdir()
    locked.chmod(0)
    (full.vault / "notes/link.md").symlink_to(blob)
    assert codes(full("backup", full.store, code=2)) == {"FILE_NOT_COPIED", "LINK_NOT_COPIED", "BACKUP_SAME_DISK"}
    locked.chmod(0o755)
    count = len(full("backup", full.store, "--list")["snapshots"])
    state = full.data / "state.sqlite"
    for p in full.data.glob("state.sqlite-*"):
        p.unlink()
    raw = bytearray(state.read_bytes())
    raw[4096 * 3:4096 * 12] = b"\x55" * 4096 * 9
    state.write_bytes(raw)
    assert full("backup", full.store, code=2)["error"]["code"] == "BRAIN_E_STATE_DAMAGED"
    assert len(full("backup", full.store, "--list")["snapshots"]) == count and not list((full.store / "snapshots").glob(".partial*"))
    assert full("backup", full.store, "--verify", "--snapshot", r["snapshot"])["ok"]


def test_folder_rules(full):
    mine = full.tmp / "mine"
    mine.mkdir()
    (mine / "photo.jpg").write_text("x")
    for folder, code in ((full.vault / "b", 1), (full.data / "b", 1), (full.tmp / "no/disk", 1), (mine, 4)):
        assert full("backup", folder, code=code)["error"]["code"] == "BRAIN_E_BACKUP_FOLDER"
    assert [p.name for p in mine.iterdir()] == ["photo.jpg"] and not (full.tmp / "no").exists()
    assert full("backup")["folder"] == str(full.data / "backups/full")
    settings = full.data / "brain.toml"
    settings.write_text(settings.read_text() + f'[backup]\nfolder = "{full.store}"\n')
    assert full("backup")["folder"] == str(full.store) and full("backup", "--verify")["ok"]
    settings.write_text(settings.read_text() + "days = 1\n")
    assert full("backup", code=1)["error"]["code"] == "BRAIN_E_CONFIG_INVALID"


def test_doctor_reports_an_old_backup(full):
    def age(days):
        c = sqlite3.connect(full.data / "state.sqlite")
        last = json.loads(c.execute("SELECT value FROM meta WHERE key='last_backup'").fetchone()[0])
        last["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
        c.execute("UPDATE meta SET value=? WHERE key='last_backup'", (json.dumps(last),))
        c.commit()
        c.close()
    assert codes(full("doctor")) == set()
    full("backup", full.store)
    age(6)
    assert codes(full("doctor")) == {"BACKUP_SAME_DISK"}
    age(8)
    assert codes(full("doctor")) == {"BACKUP_SAME_DISK", "BACKUP_OLD"}
    shutil.rmtree(full.data / "restricted")
    assert "TEXT_NOT_HERE" in codes(full("doctor"))


def test_backup_during_ingest(full):
    """Each snapshot must agree with itself: every revision has its file, its original and its commit."""
    program = [shutil.which("brain") or str(ROOT / ".venv/bin/brain")]
    files = [str(full.file(f"p{i}.md", f"# P{i}\n\nText {i}.\n")) for i in range(12)]
    loop = subprocess.Popen(["/bin/sh", "-c", 'p=$1; shift; for f; do "$p" ingest "$f" >/dev/null || exit 1; done', "x", *program, *files], env=full.env)
    names = []
    while loop.poll() is None:
        names.append(full("backup", full.store)["snapshot"])
    assert loop.returncode == 0 and len(names) > 1
    counts = set()
    for i, name in enumerate(names):
        v, d = full.tmp / f"r{i}/v", full.tmp / f"r{i}/d"
        done = full("restore", full.store, "--snapshot", name, "--vault", v, "--data-dir", d)
        assert codes(done) <= {"BACKUP_SAME_DISK"} and done["registered"] == 0
        c = sqlite3.connect(d / "state.sqlite")
        counts.add(c.execute("SELECT count(*) FROM revision").fetchone()[0])
        last = c.execute("SELECT result_commit FROM run WHERE result_commit IS NOT NULL ORDER BY run_id DESC LIMIT 1").fetchone()[0]
        c.close()
        assert subprocess.run(["git", "-C", v, "rev-parse", "HEAD"], capture_output=True, text=True, env=full.env).stdout.strip() == last
    assert len(counts) > 1  # the snapshots were really made between the writes


def test_git_states(full):
    full.git("branch", "other")
    full.git("checkout", "-q", "--detach")
    head = full.git("rev-parse", "HEAD")
    full("backup", full.store)
    move_away(full)
    assert full("restore", full.store)["ok"]
    assert full.git("rev-parse", "HEAD") == head == full.git("rev-parse", "other") and full.git("branch", "--show-current") == ""
    assert os.access(full.vault / ".githooks/pre-commit", os.X_OK)
