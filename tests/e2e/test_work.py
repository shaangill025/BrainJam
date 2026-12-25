import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import jsonschema
import pytest
from conftest import ROOT
from site_fixture import ARTICLE, Site

SCHEMA = json.loads((ROOT / "docs/schemas/contracts.schema.json").read_text())


def load(brain, urls, *options):
    lines = [{"contract": "SourceItem/1", "origin": "demo", "platform_id": f"p{i}", "captured_at": "2026-12-20T00:00:00Z", "text": f"Post {i}",
              "links": [{"url": u, "relation": "links_to"}]} for i, u in enumerate(urls)]
    return brain("import", brain.file("items.jsonl", "\n".join(map(json.dumps, lines))), *options)


def run(brain, *args):
    r = brain("work", *args)
    jsonschema.validate(r, {"$ref": "#/$defs/WorkResult", **SCHEMA})
    return r


def page(site, name):
    return site.add(name, ARTICLE.replace("five", name))


def test_links_are_downloaded_once(web, site):
    urls = [page(site, f"/p{i}") for i in range(5)]
    load(web, [*urls, site.redirect("/short", "/p0"), "https://x.com/a/status/12"])
    r = run(web)
    assert (r["stored"], r["already_stored"], r["failed"], r["waiting"], r["stopped_by"]) == (5, 1, 0, 0, "nothing is ready")
    assert site.paths().count("/robots.txt") == 1 and site.paths().count("/p1") == 1
    assert web.sql("SELECT DISTINCT triage FROM document") == [("indexed",)]
    assert web.sql("SELECT count(DISTINCT COALESCE(merged_into, doc_id)) FROM document_link JOIN document ON doc_id=to_doc WHERE canonical_url LIKE 'http:%'") == [(5,)]
    before = len(site.requests)
    assert run(web)["stored"] == 0 and len(site.requests) == before
    assert web("doctor")["findings"] == [] and web.git("status", "--porcelain") == ""


def test_failures_have_reasons_and_can_run_again(web, site):
    site.add("/robots.txt", "User-agent: *\nDisallow: /no", "text/plain")
    urls = [f"http://{site.host}/gone", site.add("/no", ARTICLE), site.add("/members", "x", status=403), site.add("/f.zip", b"PK", "application/zip"),
            site.add("/v.mp4", b"0" * 1000, "video/mp4"), page(site, "/good")]
    load(web, urls)
    r = run(web)
    assert (r["stored"], r["failed"], r["waiting"]) == (1, 5, 0)
    assert r["failed_by_reason"] == {"unsupported": 2, "HTTP 404": 1, "blocked_by_robots": 1, "auth_gated": 1}
    assert web.sql("SELECT count(*) FROM finding WHERE status='open'") == [(5,)] and "/no" not in site.paths()
    page(site, "/gone")
    assert run(web)["stored"] == 0  # a permanent failure is not tried again by itself
    assert (r := run(web, "--retry-failed"))["stored"] == 1 and r["failed"] == 4
    page(site, "/members")
    web("ingest", urls[2])
    assert web.sql("SELECT count(*) FROM job WHERE status='dead'") == [(3,)]


def test_links_cannot_reach_private_addresses(web, site):
    other = Site()
    try:
        load(web, [f"http://{other.host}/admin", site.redirect("/r", f"http://{other.host}/admin"), "http://169.254.169.254/latest"])
        r = run(web)
        assert (r["stored"], r["failed"], other.requests) == (0, 3, [])
        assert web.sql("SELECT count(*) FROM revision WHERE rev_id LIKE 'res%'") == [(0,)]
    finally:
        other.close()


def test_a_site_with_problems_is_left_alone(web, site):
    load(web, [site.add(f"/e{i}", "x", status=503) for i in range(10)])
    r = run(web)
    assert (r["retry_later"], r["waiting"], r["failed"], len(r["paused_sites"])) == (3, 10, 0, 1)
    assert len([p for p in site.paths() if p != "/robots.txt"]) == 3
    assert web.sql("SELECT count(*) FROM job WHERE not_before > strftime('%Y-%m-%dT%H:%M:%SZ','now','+50 seconds')") == [(3,)]
    for i in range(10):
        page(site, f"/e{i}")
    assert run(web)["stored"] == 7  # the other three wait for their time
    write(web, "UPDATE job SET not_before=NULL, attempts=3")
    site.add("/e0", "x", status=503)
    r = run(web)
    assert (r["stored"], r["failed"], r["waiting"]) == (2, 1, 0)  # the fourth attempt is the last
    site.add("/slow-down", "x", status=429)
    load(web, [f"http://{site.host}/slow-down", page(site, "/after")])
    assert (r := run(web))["retry_later"] == 1 and r["waiting"] == 2


def write(brain, query):
    import sqlite3
    c = sqlite3.connect(brain.data / "state.sqlite")
    with c:
        c.execute(query)
    c.close()


def test_one_site_gets_one_request_at_a_time(web, site):
    web.limits(interval_seconds=0.3)
    load(web, [page(site, f"/p{i}") for i in range(10)])
    assert run(web)["stored"] == 10
    times = [t for t, _, _ in site.requests]
    assert len(times) == 11 and min(b - a for a, b in zip(times, times[1:])) >= 0.25


@pytest.mark.parametrize("how", [signal.SIGINT, signal.SIGKILL])
def test_a_stopped_run_continues(web, site, how):
    web.limits(interval_seconds=0.2)
    load(web, [page(site, f"/p{i}") for i in range(12)])
    p = subprocess.Popen([Path(sys.executable).parent / "brain", "work", "--json"], env=web.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    while web.sql("SELECT count(*) FROM job WHERE status='done'")[0][0] < 3:
        time.sleep(0.05)
    os.killpg(p.pid, how)  # as a terminal does: the helpers get the signal too
    out, err = p.communicate(timeout=20)
    if how == signal.SIGINT:
        assert json.loads(out)["stopped_by"] == "interrupted" and p.returncode == 0 and not err
        assert web.sql("SELECT count(*) FROM job WHERE status='running'") == [(0,)]
    write(web, "UPDATE job SET lease_until='2020-01-01T00:00:00Z' WHERE status='running'")  # the lease ends
    web.limits()
    assert run(web)["waiting"] == 0
    assert web.sql("SELECT count(*), count(DISTINCT doc_id) FROM revision WHERE rev_id LIKE 'res%'") == [(12, 12)]
    assert web("doctor")["findings"] == [] and web.git("status", "--porcelain") == ""


def test_a_signal_to_the_converter_does_not_lose_the_page(web, site):
    # Ctrl-C can reach the converter in the moment when it starts. The page is good, so it must not count as failed.
    load(web, [page(site, "/p0")])
    p = subprocess.Popen([Path(sys.executable).parent / "brain", "work", "--json"], env=web.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    while not (found := subprocess.run(["pgrep", "-P", str(p.pid), "-f", "brain.acquire.convert"], capture_output=True, text=True).stdout.split()):
        assert p.poll() is None
    os.kill(int(found[0]), signal.SIGTERM)
    assert json.loads(p.communicate(timeout=20)[0])["stored"] == 1 and web.sql("SELECT status FROM job") == [("done",)]


def test_two_runs_do_not_share_a_job(web, site):
    web.limits(interval_seconds=0.05)
    load(web, [page(site, f"/p{i}") for i in range(12)])
    args = [Path(sys.executable).parent / "brain", "work", "--json"]
    both = [subprocess.Popen(args, env=web.env, stdout=subprocess.PIPE) for _ in range(2)]
    results = [json.loads(p.communicate(timeout=60)[0]) for p in both]
    assert sum(r["stored"] for r in results) == 12 and all(site.paths().count(f"/p{i}") == 1 for i in range(12))


def test_limits_and_private_links(web, site):
    load(web, [page(site, f"/p{i}") for i in range(3)], "--sensitivity", "private")
    assert (r := run(web, "--limit", "2"))["stored"] == 2 and (r["stopped_by"], r["waiting"]) == ("limit", 1)
    assert run(web, "--max-minutes", "0")["stopped_by"] == "time"
    assert "Timeouts" not in web.git("log", "-p") and len(list((web.data / "restricted").glob("res_*"))) == 2


def test_a_problem_of_this_computer_does_not_use_up_the_links(web, site):
    load(web, [page(site, f"/p{i}") for i in range(4)])
    lock = web.vault / ".git/index.lock"
    lock.touch()
    assert web("work", code=3)["error"]["code"] == "BRAIN_E_GIT_FAILED"
    assert web.sql("SELECT DISTINCT status, attempts FROM job") == [("pending", 0)]
    lock.unlink()
    r = run(web)
    assert (r["stored"] + r["already_stored"], r["waiting"]) == (4, 0) and web("doctor")["findings"] == [] and web.git("status", "--porcelain") == ""


def test_no_network_stops_the_run(web):
    load(web, [f"http://site{i}.invalid/a" for i in range(40)])
    r = run(web)
    assert r["stopped_by"] == "network problem" and r["waiting"] == 40 and r["retry_later"] < 15
    assert web.sql("SELECT count(*) FROM job WHERE attempts=0")[0][0] > 25


def test_bad_links_do_not_look_like_a_network_problem(web, site):
    load(web, [page(site, "/first")])
    assert run(web)["stored"] == 1
    before = len(site.requests)
    load(web, [*(f"http://LogParser{i}.invalid/" for i in range(30)), page(site, "/last")])
    r = run(web)
    assert (r["stored"], r["retry_later"], r["waiting"], r["stopped_by"]) == (1, 30, 30, "nothing is ready")
    assert web.sql("SELECT count(*) FROM job WHERE attempts=0") == [(0,)]
    asked = site.paths()[before:]
    assert set(asked) == {"/robots.txt", "/last"} and 2 <= asked.count("/robots.txt") <= 5  # one for the page, and one for each group of eight


def test_a_lost_network_is_found_after_good_pages(web, site):
    load(web, [page(site, "/first")])
    assert run(web)["stored"] == 1
    site.close()
    load(web, [f"http://site{i}.invalid/a" for i in range(40)])
    r = run(web)
    assert r["stopped_by"] == "network problem" and r["waiting"] == 40 and r["retry_later"] < 15


def test_sites_that_answer_with_errors_are_not_a_network_problem(web, site):
    port = site.host.split(":")[1]
    hosts = [f"{name}:{port}" for name in ("127.0.0.1", "localhost", "127.1", "127.0.1")]  # four names of one computer
    settings = web.data / "brain.toml"
    settings.write_text(settings.read_text().replace(f'["{site.host}"]', json.dumps(hosts)))
    for i in range(3):
        site.add(f"/e{i}", "x", status=503)
    load(web, [f"http://{h}/e{i}" for h in hosts for i in range(3)])
    r = run(web)  # no site gave a page before, so only the answers show that the network works
    assert (r["retry_later"], r["waiting"], r["stopped_by"], len(r["paused_sites"])) == (12, 12, "nothing is ready", 4)
    site.add("/robots.txt", "x", status=503)
    load(web, [f"http://{h}/n{i}" for h in hosts for i in range(3)])
    r = run(web)
    assert (r["retry_later"], r["waiting"], r["stopped_by"]) == (12, 24, "nothing is ready")


def html(title, body):
    return f"<html><head><title>{title}</title></head><body><main>{body}</main></body></html>"


SHORT = "<p>" + "This lesson explains how a small service keeps its data safe when the network fails and why each request needs a time limit that fits the work.</p>"


def test_pages_without_useful_text_are_not_stored(web, site):
    bad = {"/404": html("404 Page Not Found", "<h1>404</h1>" + SHORT), "/old": html("Page Archived | Shop", SHORT), "/nf": html("Not Found : School", SHORT * 3),
           "/frame": html("Kubernetes explained", "<a href='/terms'>Terms</a> <a href='/privacy'>Privacy</a> <img src='/a.png' alt='" + "many words " * 30 + "'>")}
    good = {"/short": html("A lesson", SHORT), "/list": html("Tutorials", "".join(f"<li><a href='/t{i}'>Learn part {i}</a></li>" for i in range(12))),
            "/about404": html("404 not found: what the error means", SHORT * 9), "/media": html("404 Media", SHORT), "/zh": html("服务", "<p>每个请求都需要一个时间限制，这样网络出现故障时，服务仍然可以保护自己的数据，并且继续工作。</p>")}
    urls = [site.add(k, v) for k, v in {**bad, **good}.items()]
    load(web, [*urls, "https://www.youtube.com:1/watch?v=abc", "https://youtu.be:1/abc"])  # a request to this port would fail with another reason
    r = run(web)
    assert (r["stored"], r["failed"], r["waiting"]) == (len(good), len(bad) + 2, 0), r
    assert sorted(r["failed_by_reason"].values()) == [1, 2, 3] and any("YouTube" in k for k in r["failed_by_reason"])
    assert {u.split("/")[-1] for u, in web.sql("SELECT canonical_url FROM document WHERE kind='web'")} == {k[1:] for k in good}
    assert "youtube" not in json.dumps(web("doctor")["findings"])  # a known limit is not a fault


def test_recheck_takes_old_pages_out_of_the_search(web, site):
    """These pages were stored before the rule existed. A saved file has no such rule, so it makes the same state."""
    body = html("Page Archived | Shop", "<p>The zebra course is closed.</p>")
    urls = [site.add(f"/{i}", body.replace("zebra", f"zebra{i}")) for i in range(3)]
    good = page(site, "/good")
    load(web, [*urls, good])
    ids = [web("ingest", web.file(f"{i}.html", body.replace("zebra", f"zebra{i}")), "--url", u)["rev_id"] for i, u in enumerate(urls)]
    assert run(web)["stored"] == 1
    write(web, "UPDATE document SET triage='indexed' WHERE doc_id IN ('%s','%s')" % (ids[0][:-3], ids[1][:-3]))
    before, asked = web.git("rev-parse", "HEAD"), len(site.requests)
    find = lambda word: [x["owner_id"] for x in web("search", word)["evidence"]]
    assert find("zebra0") == [ids[0]]
    r = web("work", "--recheck")
    jsonschema.validate(r, {"$ref": "#/$defs/RecheckResult", **SCHEMA})
    assert r["checked"] == 3 and [x["doc_id"] for x in r["set_aside"]] == [ids[0][:-3], ids[1][:-3]]  # the third is one that the user asked for
    assert (find("zebra0"), find("zebra1"), find("zebra2")) == ([], [], [ids[2]])
    assert len(site.requests) == asked and web.git("rev-parse", "HEAD") == before and web.git("status", "--porcelain") == ""  # nothing is requested or deleted
    assert "zebra0" in web("read", ids[0])["untrusted_text"] and web("doctor")["ok"]
    assert web("work", "--recheck")["set_aside"] == []
    # the page has text again, or the user wants it as it is
    site.add("/0", ARTICLE.replace("five", "zebra0"))
    assert run(web, "--retry-failed")["stored"] == 1 and find("zebra0") == [ids[0][:-1] + "2"]
    web("ingest", web.file("1.html", body.replace("zebra", "zebra1")), "--url", urls[1])
    assert find("zebra1") == [ids[1]]
