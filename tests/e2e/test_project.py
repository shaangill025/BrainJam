"""Which source changes matter for the projects of the user (E2E-20, and the scan of E2E-19). All projects here are invented."""
import json
import os
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from test_backup import move_away, tree
from test_candidates import C, GONE, LOG, NEW, PKG, compare, lib, propose  # noqa: F401
from test_learner import Learner
from test_recheck import climb, decide, rechecks, release
from test_refresh import changes, put, run
from test_run import SCHEMA

NOW, LATER, NO, UNKNOWN = "affects_now", "affects_upgrade", "not_relevant", "unknown"


def uv(packages, source='{ registry = "https://pypi.org/simple" }'):
    return "version = 1\nrequires-python = \">=3.12\"\n" + "".join(f'\n[[package]]\nname = "{n}"\nversion = "{v}"\nsource = {source}\n' for n, vs in packages.items() for v in ([vs] if isinstance(vs, str) else vs))


def npm(packages, version=3):
    return json.dumps({"name": "shop", "lockfileVersion": version, "packages": {"": {"name": "shop"}, **packages}})


def folder(brain, name, files):
    root = brain.tmp / "code" / name
    root.mkdir(parents=True)
    for file, text in files.items():
        (root / file).write_bytes(text if isinstance(text, bytes) else text.encode())
    return root


def cmd(brain, *args, code=0):
    r = brain("project", *args, code=code)
    if "error" in r:
        return r["error"]["code"].removeprefix("BRAIN_E_")
    jsonschema.validate(r, {"$ref": "#/$defs/ProjectList", **SCHEMA})
    return r


def project(brain, name, packages=None, **files):
    root = folder(brain, name, files or {"uv.lock": uv({"service": "1.0", **(packages or {})})})
    cmd(brain, "add", root)
    return root


def state(root):
    """Everything about a folder that a program could change: names, bytes, links, modes and times."""
    out = {}
    for p in [root, *root.rglob("*")]:
        s = p.lstat()
        out[p.relative_to(root).as_posix()] = (s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino, os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None)
    return out


def status(r, file="uv.lock", n=0):
    return {f["file"]: f["status"] for f in r["projects"][n]["files"]}[file]


def packages(brain, name):
    return {p["package"]: p["versions"] for p in cmd(brain, "list", name, "--packages")["projects"][0]["packages"]}


def answers(brain, rev, n=0):
    return {p["name"]: p["result"] for p in changes(brain, "show", rev)["applicability"][n]["projects"]}


def why(brain, rev, name):
    return next(p["why"] for p in changes(brain, "show", rev)["applicability"][0]["projects"] if p["name"] == name)


def text(brain, *args):
    r = subprocess.run([Path(sys.executable).parent / "brain", *map(str, args)], capture_output=True, text=True, env=brain.env)
    assert r.returncode == 0, r.stderr
    return r.stdout


def new_log(brain, site, heading="0.28.0", subject=PKG, old=LOG, path="/x/CHANGELOG.md", **more):
    """A changelog of one package that gets one new entry. Returns the new revision."""
    doc = brain("ingest", put(site, old, path), *(["--subject", subject] if subject else []))["doc_id"]
    put(site, old.replace("# Changelog\n", f"# Changelog\n\n## {heading}\n\n* The `proxies` argument was removed for ever.\n"), path)
    return run(brain, doc)["changed"][0]["to_rev"]


def test_e2e_20_affected_now_later_or_not(lib, site):  # noqa: F811
    x = Learner(lib)
    x.k = x("competency", "add", "Send requests through another server", "--requires", C)["competency_id"]
    x.old = climb(x, x.k, [C])
    roots = [project(lib, "service", {"httpx": "0.28.1"}), project(lib, "legacy", {"httpx": "0.27.2"}), project(lib, "tools", {"httpx2": "0.28.1"}), project(lib, "web", **{"package-lock.json": npm({})})]
    before = [state(r) for r in roots]
    release(x, site, C)
    show = changes(lib, "show", x.log)
    a, = show["applicability"]
    assert (a["package"], a["version"], a["sections"]) == (PKG, "0.28.0", ["0.28.0"])
    assert {p["name"]: (p["result"], p["versions"], p["why"]) for p in a["projects"]} == {
        "service": (NOW, ["0.28.1"], "uses 0.28.1, and the change is in 0.28.0"), "legacy": (LATER, ["0.27.2"], "uses 0.27.2, and the change comes with 0.28.0"),
        "tools": (NO, [], f"{PKG} is not in uv.lock"), "web": (UNKNOWN, [], "no lock file for Python at the top of the folder")}
    out = text(lib, "change", "show", x.log)
    assert "AFFECTED NOW: service (read " in out and "with a later upgrade: legacy" in out and "UNKNOWN: web" in out and "not relevant: tools" in out
    # the user decides, and the most urgent project sets the urgency of the check
    decide(x, C)
    assert {i["applies"] for i in x("show", x.k)["items"]} == {"<0.28.0"} and x("ask", x.old[0], "--session", x.session())["item_id"]  # still usable for `legacy`
    r, = rechecks(x)
    assert r["urgency"] == "now" and {p["name"]: p["result"] for p in r["projects"]} == {"service": NOW, "legacy": LATER, "tools": NO, "web": UNKNOWN}
    for command in (("plan", "--minutes", "30"), ("due",)):
        r = x(*command, at=101)
        assert "affects now service (0.28.1); affects a later upgrade legacy (0.27.2); not clear for web" in (r.get("choices") or r["due"])[0]["why"]
    cmd(lib, "remove", "service")
    assert rechecks(x)[0]["urgency"] == "before_migration" and "before you upgrade" in x.person("recheck", "list", at=101)[1]
    # `legacy` upgrades; nothing changes before the user asks for a scan
    (roots[1] / "uv.lock").write_text(uv({"httpx": "0.28.0"}))
    assert rechecks(x)[0]["urgency"] == "before_migration"
    cmd(lib, "scan", "legacy")
    assert rechecks(x)[0]["urgency"] == "now"
    cmd(lib, "remove", "legacy")
    assert rechecks(x)[0]["urgency"] == "when_relevant" and x("status", x.k, at=101)["competencies"][0]["demonstrated_level"] == 4
    assert [state(r) for i, r in enumerate(roots) if i != 1] == [b for i, b in enumerate(before) if i != 1]


def test_a_later_upgrade_comes_before_checks_that_no_project_needs(lib, site):  # noqa: F811
    """Two checks for one minute budget: the late skill check waits for the one that a migration needs."""
    x = Learner(lib)
    x.k = x("competency", "add", "Send requests through another server", "--requires", C)["competency_id"]
    x.old = climb(x, x.k, [C])
    other = x("competency", "add", "Read a trace")["competency_id"]
    x.answer(x.item(competency_id=other, at=-100), x.session(at=-100), at=-100)  # its check is due before the source changed
    release(x, site, C)
    decide(x, C)
    at = 60 * 24
    kinds = lambda: [k["kind"] for k in x("plan", "--minutes", "7", at=at)["choices"]]
    first = kinds()
    root = project(lib, "legacy", {"httpx": "0.27.2"})
    assert first[0] == "skill_check" and kinds()[0] == "source_changed"
    cmd(lib, "remove", root.name)
    assert kinds() == first


def test_the_folder_is_read_only_at_the_names_of_lock_files(ready):
    root = folder(ready, "service", {"uv.lock": uv({"httpx": "0.28.1", "Zope.Interface": "6.0"}), "package-lock.json": npm({"node_modules/vite": {"version": "5.0.1"}}), "secret.env": "TOKEN=abc-secret-value", "setup.py": "open('ran', 'w')", "Cargo.lock": "x"})
    (root / "sub").mkdir()
    (root / "sub/uv.lock").write_text(uv({"django": "5.0"}))
    before = state(root)
    r = cmd(ready, "add", root, "--name", "My service")["projects"][0]
    assert (r["name"], r["folder"], r["folder_status"], [(f["file"], f["status"], f["packages"]) for f in r["files"] if f["status"] != "missing"]) == ("My service", os.path.realpath(root), "found", [("uv.lock", "read", 2), ("package-lock.json", "read", 1)])
    assert packages(ready, r["project_id"]) == {"pkg:pypi/httpx": ["0.28.1"], "pkg:pypi/zope-interface": ["6.0"], "pkg:npm/vite": ["5.0.1"]}
    cmd(ready, "scan")
    assert "2 packages" in text(ready, "project", "list")
    assert cmd(ready, "add", root, code=4) == cmd(ready, "add", root / "sub/..", "--name", "again", code=4) == cmd(ready, "add", root / "sub", "--name", "My service", code=4) == "PROJECT_EXISTS"
    assert cmd(ready, "remove", "My service")["projects"] == [] and state(root) == before
    assert ready.sql("SELECT * FROM project") == ready.sql("SELECT * FROM project_dependency") == ready.sql("SELECT * FROM meta WHERE key LIKE 'project:%'") == []
    assert cmd(ready, "scan", "My service", code=1) == cmd(ready, "remove", "x", code=1) == "PROJECT_UNKNOWN"
    assert cmd(ready, "add", root / "none", code=1) == cmd(ready, "add", root / "uv.lock", code=1) == "FOLDER_MISSING"
    assert cmd(ready, "add", root, "--name", "a\nb", code=1) == cmd(ready, "add", root, "--name", "prj-aaaaaaaa", code=1) == cmd(ready, "add", root, "--name", "", code=1) == "USAGE"
    assert "No project is registered" in text(ready, "project", "list")


BAD = {
    "damaged": [uv({"httpx": "0.28.1"})[:-20], uv({"httpx": "0.28.1"}).encode() + b"\xff\xfe", "<<<<<<< HEAD\n" + uv({"httpx": "0.28.1"}), "x = " + "[" * 50000, f"version = {'9' * 5000}"],
    "unknown_format": ["", "version = 2\n" + uv({"httpx": "0.28.1"})[12:], "version = 1\n", uv({"httpx": "0.28.1", "../../etc": "1"}), 'version = 1\npackage = ["httpx"]', 'version = 1\n[[package]]\nversion = "1"\nsource = {}'],
}


BAD_NPM = {
    "damaged": ['{"lockfileVersion": 3, "packages": {"": {}', "[" * 100000],
    "unknown_format": ["[]", '{"lockfileVersion": 9, "packages": {}}', '{"lockfileVersion": 3}', npm({"node_modules/a b": {"version": "1.0.0"}}), npm({"node_modules/vite": "1.0.0"})],
}


def test_a_lock_file_that_cannot_be_understood(web, site):
    good = {"uv.lock": uv({"httpx": "0.28.1"}), "package-lock.json": npm({"node_modules/vite": {"version": "5.0.0"}})}
    root = project(web, "service", **good)
    rev = new_log(web, site)
    for file, bad in {"uv.lock": BAD, "package-lock.json": BAD_NPM}.items():
        for expected, content in [(k, v) for k, vs in bad.items() for v in vs]:
            (root / file).write_bytes(content if isinstance(content, bytes) else content.encode())
            before = state(root)
            assert status(cmd(web, "scan"), file) == expected, content[:80]
            assert len(packages(web, "service")) == 1 and state(root) == before  # only the other file has versions
        assert answers(web, rev) == {"service": UNKNOWN}  # never "not relevant", and not the old version
        (root / file).write_text(good[file])
        cmd(web, "scan")
        assert answers(web, rev) == {"service": NOW}
        if file == "uv.lock":
            rev = new_log(web, site, "5.0.0", "pkg:npm/vite", path="/y/CHANGELOG.md")


def test_a_very_large_file_is_not_read(web, site):
    root = project(web, "service", {"httpx": "0.28.1"})
    rev = new_log(web, site)
    with open(root / "uv.lock", "a") as f:  # still correct TOML, so only the size can stop it
        f.write("#" * 20_000_000)
    assert status(cmd(web, "scan")) == "too_large" and answers(web, rev) == {"service": UNKNOWN} and "too large" in why(web, rev, "service")
    many = {f"package-{i}": f"1.{i}.0" for i in range(5000)}
    (root / "uv.lock").write_text(uv({**many, "httpx": "0.27.0"}))
    assert cmd(web, "scan")["projects"][0]["files"][0]["packages"] == 5001 and answers(web, rev) == {"service": LATER}


def test_links_are_not_followed(web, site):
    outside = web.file("outside.lock", uv({"httpx": "0.28.1"}))
    root = folder(web, "service", {"real.lock": uv({"httpx": "0.28.1"})})
    (root / "uv.lock").symlink_to(outside)
    (root / "package-lock.json").symlink_to(root / "none")
    before = state(root)
    r = cmd(web, "add", root)
    rev = new_log(web, site)
    assert (status(r), status(r, "package-lock.json")) == ("link", "link") and answers(web, rev) == {"service": UNKNOWN} and "does not follow links" in why(web, rev, "service")
    assert packages(web, "service") == {} and state(root) == before
    (root / "uv.lock").unlink()
    (root / "uv.lock").symlink_to("real.lock")  # also not inside the folder
    os.unlink(root / "package-lock.json")
    os.mkfifo(root / "package-lock.json")  # reading it would wait for ever
    r = cmd(web, "scan")
    assert (status(r), status(r, "package-lock.json")) == ("link", "unreadable")
    # the folder itself becomes a link to another one
    other = folder(web, "other", {"uv.lock": uv({"httpx": "0.28.1"})})
    root.rename(web.tmp / "code/old")
    root.symlink_to(other)
    assert cmd(web, "scan")["projects"][0]["folder_status"] == "link" and packages(web, "service") == {} and "a link now" in why(web, rev, "service")


def test_a_removed_folder(web, site):
    root = project(web, "service", {"httpx": "0.28.1"})
    rev = new_log(web, site)
    away = root.rename(web.tmp / "away")
    assert answers(web, rev) == {"service": NOW}  # from the last scan, whose date is in the answer
    r = cmd(web, "scan")["projects"][0]
    assert (r["folder_status"], status({"projects": [r]})) == ("missing", "missing") and answers(web, rev) == {"service": UNKNOWN} and why(web, rev, "service") == "the folder is missing"
    assert packages(web, "service") == {}  # no old versions stay
    away.rename(root)
    cmd(web, "scan")
    assert answers(web, rev) == {"service": NOW}
    root.rename(away)
    assert cmd(web, "remove", "service")["projects"] == []


PYTHON = [
    ("0.28.0", ["0.27.2", "0.28.1"], NOW), ("0.28.0", ["0.26.0", "0.27.2"], LATER),  # two versions of one package
    ("0.28.0", "0.28.0rc1", UNKNOWN), ("0.28.0", "0.28.0.dev3", UNKNOWN), ("0.28.0", ["0.27.0", "0.28.0rc1"], UNKNOWN), ("0.28.0", "0.29.0rc1", NOW), ("0.28.0", "0.27.0rc1", LATER),
    ("0.28.0rc2", "0.28.0rc1", LATER), ("0.28.0rc2", "0.28.0", NOW), ("0.28.0rc2", "0.28.0rc2", NOW),
    ("0.28", "0.28.0", NOW), ("v0.28.0", "0.28.0", NOW), ("[0.28.0] - 2026-01-02", "0.28.0", NOW), ("0.28.0 (6th December, 2026)", "0.27.9", LATER),
    ("0.9.0", "0.10.0", NOW), ("0.10.0", "0.9.0", LATER), ("1.0", "1!0.5", NOW), ("0.28.0", "0.28.0+local.1", NOW), ("0.28.0", "0.28.0.post1", NOW),
    ("0.28.x", "0.28.1", UNKNOWN), ("0.28.0 beta 1", "0.28.1", UNKNOWN), ("2026-01-02", "0.28.1", UNKNOWN), ("Unreleased", "0.28.1", UNKNOWN)]
NPM = [
    ("3.0.0", "3.0.0-beta.2", UNKNOWN), ("3.0.0-beta.10", "3.0.0-beta.2", LATER), ("3.0.0-beta.2", "3.0.0-beta.10", NOW), ("3.0.0-beta", "3.0.0-beta.1", NOW), ("3.0.0-beta.1", "3.0.0-beta.x", NOW),
    ("3.0.0-beta.1", "3.0.0", NOW), ("3.0", "3.0.0", NOW), ("3.10.0", "3.9.0", LATER), ("3.0.0", "3.0.0+build.5", NOW), ("3.0.0", "2.9.9", LATER), ("3.0.0.1", "3.0.1", UNKNOWN)]


def order(web, site, subject, cases, files):
    """One changelog with an entry for each version, and one project for each set of locked versions."""
    names = {}
    for _, versions, _ in cases:
        if str(versions) not in names:
            names[str(versions)] = f"p{len(names)}"
            project(web, names[str(versions)], **files(versions))
    heads = list(dict.fromkeys(since for since, _, _ in cases))
    doc = web("ingest", put(site, LOG, "/CHANGELOG.md"), "--subject", subject)["doc_id"]
    put(site, LOG + "".join(f"\n## {h}\n\n* The argument number {i} was removed for ever.\n" for i, h in enumerate(heads)), "/CHANGELOG.md")
    found = {section: {p["name"]: p for p in a["projects"]} for a in changes(web, "show", run(web, doc)["changed"][0]["to_rev"])["applicability"] for section in a["sections"]}
    assert set(found) == set(heads)
    for since, versions, expected in cases:
        p = found[since][names[str(versions)]]
        assert p["result"] == expected, (since, versions, p["why"])
        assert all(v in p["why"] for v in ([versions] if isinstance(versions, str) else versions))


def test_the_order_of_python_versions(web, site):
    order(web, site, PKG, PYTHON, lambda v: {"uv.lock": uv({"httpx": v})})


def test_the_order_of_npm_versions(web, site):
    order(web, site, "pkg:npm/%40acme/kit", NPM, lambda v: {"package-lock.json": npm({"node_modules/@acme/kit": {"version": v}})})


def test_kinds_of_npm_entries(ready):
    project(ready, "shop", **{"package-lock.json": npm({
        "node_modules/a": {"version": "1.0.0"}, "node_modules/b/node_modules/a": {"version": "2.0.0", "resolved": "https://registry.npmjs.org/a.tgz"}, "node_modules/other-name": {"name": "real", "version": "3.0.0"},
        "node_modules/git": {"version": "1.0.0", "resolved": "git+ssh://git@example.com/x.git#abc"}, "node_modules/part": {"resolved": "packages/part", "link": True}, "packages/part": {"version": "9.0.0"}})})
    assert packages(ready, "shop") == {"pkg:npm/a": ["1.0.0", "2.0.0"], "pkg:npm/real": ["3.0.0"], "pkg:npm/git": ["?"], "pkg:npm/part": ["?"]}
    old = {"lockfileVersion": 1, "dependencies": {"a": {"version": "1.0.0", "dependencies": {"b": {"version": "2.0.0"}}}, "b": {"version": "1.0.0"}, "c": {"version": "npm:@x/real@4.0.0"}, "d": {"version": "git+https://user:secret-pass@example.com/x.git"}}}
    project(ready, "old", **{"package-lock.json": json.dumps(old)})
    assert packages(ready, "old") == {"pkg:npm/a": ["1.0.0"], "pkg:npm/b": ["1.0.0", "2.0.0"], "pkg:npm/@x/real": ["4.0.0"], "pkg:npm/d": ["?"]}
    assert b"secret-pass" not in b"".join(p.read_bytes() for p in ready.data.rglob("*") if p.is_file())


def test_a_version_from_git_is_not_a_release(web, site):
    project(web, "service", **{"uv.lock": uv({"httpx": "0.28.1"}, '{ git = "https://example.com/httpx?rev=abc" }')})
    rev = new_log(web, site)
    assert answers(web, rev) == {"service": UNKNOWN} and "does not name a released version" in why(web, rev, "service")


def test_the_user_says_which_package_a_source_is_about(web, site):
    project(web, "service", {"httpx": "0.28.1"})
    named, none = new_log(web, site, subject="HTTPX"), new_log(web, site, subject=None, path="/y/CHANGELOG.md")
    near = new_log(web, site, subject="pkg:pypi/httpx2", path="/z/CHANGELOG.md")
    assert (answers(web, named), answers(web, none), answers(web, near)) == ({"service": UNKNOWN}, {"service": UNKNOWN}, {"service": NO})  # no guess from a similar name
    assert "no reader for the subject HTTPX" in why(web, named, "service") and "does not name a package" in why(web, none, "service")
    assert cmd(web, "map", "HTTPX", "pkg:pypi/HTTPX")["mappings"] == [{"source": "HTTPX", "package": PKG}] and answers(web, named) == {"service": NOW} and answers(web, none) == {"service": UNKNOWN}
    doc = none.rpartition(".")[0]
    cmd(web, "map", none, PKG)
    assert answers(web, none) == {"service": NOW} and f"{doc} is about {PKG}" in text(web, "project", "list")
    cmd(web, "map", doc, "--remove")
    assert answers(web, none) == {"service": UNKNOWN} and cmd(web, "map", doc, "--remove", code=1) == "MAPPING_UNKNOWN"
    assert cmd(web, "map", "HTTPX", "httpx", code=1) == cmd(web, "map", "HTTPX", "pkg:cargo/x", code=1) == "PACKAGE_UNKNOWN"
    assert cmd(web, "map", "httpx", PKG, code=1) == "SOURCE_UNKNOWN" and cmd(web, "map", "HTTPX", code=1) == "USAGE"


def test_two_snapshots_do_not_say_where_between_them_the_change_is(ready):
    for name, v in {"old": "0.27.0", "between": "0.27.5", "new": "0.28.1"}.items():
        project(ready, name, {"httpx": v})
    one = lambda body, v: ready("ingest", ready.file("guide.md", f"# Guide\n\n## Proxies\n\n{body}\n"), "--url", "https://example.com/guide", "--subject", PKG, *(["--subject-version", v] if v else []))["rev_id"]
    one("Use the `proxies` argument for this.", "0.27.0")
    rev = one("Use the `proxy` argument for this.", "0.28.0")
    assert answers(ready, rev) == {"old": LATER, "between": UNKNOWN, "new": NOW} and "after 0.27.0 and at the latest in 0.28.0" in why(ready, rev, "between")
    back = one("Use the `proxies` argument for all.", "0.26.0")  # an older text was stored later
    assert set(answers(ready, back).values()) == {UNKNOWN}


def test_a_source_without_a_version_and_each_version_of_a_changelog(web, site):
    project(web, "service", {"httpx": "0.28.0"})
    page = web("ingest", put(site, {"Proxies": "Use the `proxies` argument."}), "--subject", PKG)["doc_id"]
    put(site, {"Proxies": "Use the `proxy` argument."})
    rev = run(web, page)["changed"][0]["to_rev"]
    assert answers(web, rev) == {"service": UNKNOWN} and why(web, rev, "service") == "uses 0.28.0; the source does not say in which version this changed"
    doc = web("ingest", put(site, LOG, "/CHANGELOG.md"), "--subject", PKG)["doc_id"]
    put(site, NEW.replace("## 0.28.0", "## 0.28.1\n\n* One more correction was made.\n\n## 0.28.0").split("\n## 0.27.0")[0] + "\n", "/CHANGELOG.md")
    rev = run(web, doc)["changed"][0]["to_rev"]
    assert {(a["version"], a["projects"][0]["result"]) for a in changes(web, "show", rev)["applicability"]} == {("0.28.1", LATER), ("0.28.0", NOW), (None, UNKNOWN)}  # the entry that is gone is no change in 0.27.0


def parts(*releases):
    """A changelog as pytest writes it: the name before each version, and the same parts in each release."""
    return "# Changelog\n" + "".join(f"\n## {head}\n" + "".join(f"\n### {name}\n\n* {text}\n" for name, text in body.items()) for head, body in releases)


def versions(brain, rev):
    return {(a["version"], s) for a in changes(brain, "show", rev)["applicability"] for s in a["sections"]}


def test_a_changelog_with_names_and_parts(web, site):
    for name, v in {"old": "0.27.0", "new": "0.28.1"}.items():
        project(web, name, {"httpx": v})
    first = ("httpx 0.27.0 (2026-01-05)", {"New features": "The `retries` argument works again.", "Bug fixes": "A closed pool is not used any more."})
    second = ("HTTPX 0.28.0 (2026-02-05)", {"Removals": "The `proxies` argument was removed for ever.", "Bug fixes": "The `trust_env` value is read only one time.", "Python 3.14": "It works with this Python."})
    doc = web("ingest", put(site, parts(first), "/CHANGELOG.md"), "--subject", PKG)["doc_id"]
    put(site, parts(second, first), "/CHANGELOG.md")
    rev = run(web, doc)["changed"][0]["to_rev"]
    assert versions(web, rev) == {("0.28.0", s) for s in ("HTTPX 0.28.0 (2026-02-05)", "Removals", "Bug fixes", "Python 3.14")} and answers(web, rev) == {"old": LATER, "new": NOW}
    # a new release with the same words in one part, and a correction in an old release: each change keeps its own version
    third = ("httpx 0.28.1", {"Bug fixes": "A closed pool is not used any more."})
    put(site, parts(third, second, (first[0], {**first[1], "Bug fixes": "A closed pool is never used for a second request."})), "/CHANGELOG.md")
    rev = run(web, doc)["changed"][0]["to_rev"]
    assert versions(web, rev) == {("0.28.1", "httpx 0.28.1"), ("0.28.1", "Bug fixes"), ("0.27.0", "Bug fixes")}
    # no guess: a pre-release, and the version of something else
    put(site, parts(("httpx 0.29.0rc1", {"Changes": "The pool has a new limit."}), ("Python 3.15", {"Notes": "It is not tested."}), ("Version 0.29.0 beta 2", {"More": "The timeout has a new default."}), third, second, first) + "\n## 0.30.0\n\n### 0.30.0 beta 1\n\n#### Deep\n\n* The cookies have a new name.\n", "/CHANGELOG.md")
    rev = run(web, doc)["changed"][0]["to_rev"]
    assert {(v, s) for v, s in versions(web, rev) if s != "Bug fixes"} == {("0.29.0rc1", "httpx 0.29.0rc1"), ("0.30.0", "0.30.0"), *((None, s) for s in ("Changes", "Python 3.15", "Notes", "Version 0.29.0 beta 2", "More", "0.30.0 beta 1", "Deep"))}


def test_a_version_in_a_heading_with_html(web, site):
    """Vite writes its small releases as `<small>[8.4.6](address) (date)</small>`, and other changelogs have an anchor before the number."""
    for name, v in {"old": "0.27.0", "new": "0.28.2"}.items():
        project(web, name, {"httpx": v})
    first = ("0.27.0 (2026-01-05)", {"Bug fixes": "A closed pool is not used any more."})
    small = ("<small>[0.28.1](https://example.org/compare/v0.28.0...v0.28.1) (2026-02-09)</small>", {"Features": "The `trust_env` value is read only one time."})
    anchor = ('<a name="0.28.2"></a>0.28.2', {"Removals": "The `proxies` argument was removed for ever."})
    later = ("<small>httpx 0.28.3</small>", {"Notes": "The pool has a new limit."})
    doc = web("ingest", put(site, parts(first), "/CHANGELOG.md"), "--subject", PKG)["doc_id"]
    put(site, parts(later, anchor, small, first), "/CHANGELOG.md")
    rev = run(web, doc)["changed"][0]["to_rev"]
    got = {a["version"]: {p["name"]: p["result"] for p in a["projects"]} for a in changes(web, "show", rev)["applicability"]}
    assert got == {"0.28.1": {"old": LATER, "new": NOW}, "0.28.2": {"old": LATER, "new": NOW}, "0.28.3": {"old": LATER, "new": LATER}}
    assert {s for v, s in versions(web, rev)} >= {"Features", "Removals", "Notes"}
    # no guess: a component of the package, and a pre-release
    put(site, parts(("<Client> 0.29.0", {"More": "The timeout has a new default."}), ("<small>0.29.0-beta.1</small>", {"Changes": "It works with this Python."}), later, anchor, small, first), "/CHANGELOG.md")
    rev = run(web, doc)["changed"][0]["to_rev"]
    assert {v for v, _ in versions(web, rev)} == {None, "0.29.0-beta.1"} and (None, "Changes") in versions(web, rev)


@pytest.mark.parametrize("head", ["httpx 0.28.0 (2026-02-05)", "<small>0.28.0 (2026-02-05)</small>"])
def test_a_check_gets_its_version_from_the_heading_above(lib, site, head):  # noqa: F811
    x = Learner(lib)
    x.k = x("competency", "add", "Send requests through another server", "--requires", C)["competency_id"]
    x.old = climb(x, x.k, [C])
    project(lib, "legacy", {"httpx": "0.27.2"})
    put(site, LOG.replace("## 0.27.0", f"## {head}\n\n### Removals\n\n* {GONE}\n\n## 0.27.0"), "/CHANGELOG.md")
    rev = run(lib, lib.logdoc)["changed"][0]["to_rev"]
    propose(lib, compare(lib), **{C[4:]: {"verdict": "affected", "rev": rev, "quote": GONE}})
    decide(x, C)
    r, = rechecks(x)
    assert (r["release"], r["target_version"], r["urgency"], r["claims"][0]["section"]) == (f"{PKG}@0.28.0", "0.28.0", "before_migration", "Removals")
    assert {i["applies"] for i in x("show", x.k)["items"]} == {"<0.28.0"}  # the old questions are still correct for `legacy`


def test_backup_restore_and_export(lib, site):  # noqa: F811
    x = Learner(lib)
    x.k = x("competency", "add", "Send requests through another server", "--requires", C)["competency_id"]
    x.old = climb(x, x.k, [C])
    root = project(lib, "hidden-name", {"httpx": "0.28.1"})
    release(x, site, C)
    decide(x, C)
    cmd(lib, "map", lib.doc, PKG)
    before, listed = state(root), cmd(lib, "list", "--packages")
    assert rechecks(x)[0]["urgency"] == "now"
    x("export", lib.tmp / "out")
    assert not any(b"hidden-name" in p.read_bytes() for p in (lib.tmp / "out").iterdir())  # learning records only
    lib("backup", lib.tmp / "copy")
    move_away(lib)
    assert lib("restore", lib.tmp / "copy")["ok"] and cmd(lib, "list", "--packages") == listed and answers(lib, x.log) == {"hidden-name": NOW}
    assert rechecks(x)[0]["urgency"] == "now" and state(root) == before and tree(root)
    assert not [f for f in lib("doctor")["findings"] if f["severity"] == "error"]


def test_forget_removes_what_was_said_about_a_document(web, site):
    from test_forget import person
    rev = new_log(web, site, subject=None)
    cmd(web, "map", rev, PKG)
    person(web, "forget", rev)
    assert cmd(web, "list")["mappings"] == []
