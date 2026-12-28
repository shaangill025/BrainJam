import argparse
import json
import os
import sys
from pathlib import Path

from .core import db, doctor
from .core.config import Config, data_dir, load, resolve
from .core.errors import BrainError
from .core.untrusted import explain, label, lines, words


DASHBOARDS = ("knowledge", "competency", "projects", "coverage")  # each has a part in `_dashboards`


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise BrainError("USAGE", message, self.format_usage().strip())


def _parser() -> Parser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print one JSON object")
    p = Parser(prog="brain")
    sub = p.add_subparsers(dest="command", required=True, parser_class=Parser)
    s = sub.add_parser("init", parents=[common], help="create a vault, or connect an existing one")
    s.add_argument("--vault")
    s.add_argument("--data-dir")
    s.add_argument("--existing", action="store_true", help="use a vault that brain made earlier; its files do not change")
    s = sub.add_parser("doctor", parents=[common], help="check program, vault and database")
    s.add_argument("--repair", action="store_true", help="register raw files that the database does not know")
    sub.add_parser("migrate", parents=[common], help="update the database schema; makes a backup first")
    s = sub.add_parser("ingest", parents=[common], help="store one web page, PDF, HTML, Markdown or text file, or the captions of a video (.vtt, .srt), as evidence")
    s.add_argument("source", help="a web address or a local file")
    for name in ("url", "title", "author", "subject", "subject-version"):
        s.add_argument(f"--{name}")
    s.add_argument("--kind", choices=["web", "post", "book", "repo", "note", "changelog"])
    s.add_argument("--sensitivity", choices=["public", "licensed", "private"], default="public")
    s = sub.add_parser("import", parents=[common], help="store many items from the export of another tool, for example xarchive")
    s.add_argument("file", nargs="?", help="an xarchive export, a file with one SourceItem/1 object on each line, or a folder of the Obsidian Web Clipper")
    s.add_argument("--tool", help="run this tool from brain.toml and store its output")
    s.add_argument("--dry-run", action="store_true", help="show the counts and store nothing")
    s.add_argument("--sensitivity", choices=["public", "licensed", "private"], default="public")
    s = sub.add_parser("crawl", parents=[common], help="import one part of a site, or a course; without an address: list the crawls")
    s.add_argument("seed", nargs="?", help="the first page; only pages below its path are read. The same address again, or the ID of the crawl, shows how far it is")
    s.add_argument("--dry-run", action="store_true", help="read the pages for their links, show what would be downloaded and store nothing")
    s.add_argument("--course", action="store_true", help="keep the order and the sections of a course, and list its videos")
    s.add_argument("--prefix", help="another path than the one of the first page, for example /docs/")
    s.add_argument("--also", action="append", metavar="ADDRESS", help="also download linked files below this address, for example slides on another site; can be repeated")
    s.add_argument("--queries", action="store_true", help="also pages with a question mark in the address")
    s.add_argument("--depth", type=int, help="links from the first page to the last one (default 5)")
    s.add_argument("--max-pages", type=int, help="default 200")
    s.add_argument("--max-mb", type=int, help="stop after this size in total (default 500)")
    s.add_argument("--max-minutes", type=float, default=30, help="only for --dry-run")
    s.add_argument("--sensitivity", choices=["public", "licensed", "private"])
    s.add_argument("--private", action="store_true", help="also show the addresses of a crawl that is not public")
    s = sub.add_parser("work", parents=[common], help="download the linked pages that wait; stop with Ctrl-C and continue later")
    s.add_argument("--max-minutes", type=float, default=60)
    s.add_argument("--limit", type=int, help="start at most this many pages")
    s.add_argument("--retry-failed", action="store_true", help="also try the pages that failed before")
    s.add_argument("--recheck", action="store_true", help="download nothing; take stored pages without useful text out of the search")
    triage = sub.add_parser("triage", help="which stored sources wait for the wiki; brain never writes a page itself").add_subparsers(dest="action", required=True, parser_class=Parser)
    s = triage.add_parser("run", parents=[common], help="mark a small set with the rules in [triage] of brain.toml; never changes what you chose")
    s.add_argument("--dry-run", action="store_true", help="show the effect and change nothing")
    s.add_argument("--all", action="store_true", help="also each source that no rule selects, with the reason")
    s.add_argument("--private", action="store_true", help="also show titles and addresses of private sources")
    s = triage.add_parser("set", parents=[common], help="choose yourself; no rule changes it later")
    s.add_argument("state", choices=["queued", "indexed"], help="queued: waits for the wiki. indexed: only in the search")
    s.add_argument("source", nargs="+", help="document ID, revision ID or web address")
    s = sub.add_parser("refresh", parents=[common], help="fetch stored web pages again and show what changed; default: the pages that the wiki cites")
    s.add_argument("source", nargs="*", help="only these: document ID, revision ID or web address")
    s.add_argument("--all", action="store_true", help="every stored web page, also pages that the wiki does not cite")
    s.add_argument("--due", action="store_true", help="only the pages that are due by their schedule, the longest overdue first")
    s.add_argument("--max-minutes", type=float, default=30)
    s.add_argument("--private", action="store_true", help="also show section names of private texts")
    schedule = sub.add_parser("schedule", help="how often a stored web page is checked; brain never starts a check itself").add_subparsers(dest="action", required=True, parser_class=Parser)
    s = schedule.add_parser("list", parents=[common], help="show what is due or overdue, when the next check is due, and which claims are not monitored")
    s.add_argument("source", nargs="*", help="only these, also without a schedule: document ID, revision ID or web address")
    s.add_argument("--due", action="store_true", help="only what is due or overdue")
    s.add_argument("--private", action="store_true", help="also show titles and addresses of private sources")
    s = schedule.add_parser("coverage", parents=[common], help="packages of your projects, skills and claims that no scheduled check covers")
    s.add_argument("--private", action="store_true", help="also show titles and addresses of private sources")
    s = schedule.add_parser("set", parents=[common], help="choose how often these sources are checked")
    s.add_argument("policy", choices=["never", "on_demand", "weekly", "monthly"])
    s.add_argument("source", nargs="+", help="document ID, revision ID or web address")
    change = sub.add_parser("change", help="changes between the revisions of a source").add_subparsers(dest="action", required=True, parser_class=Parser)
    s = change.add_parser("list", parents=[common], help="list the changed sections, newest first")
    s.add_argument("--source", help="document ID, revision ID or web address")
    s.add_argument("--all", action="store_true", help="also changes of only spacing, case or marks")
    s.add_argument("--private", action="store_true", help="also show section names of private texts")
    s = change.add_parser("show", parents=[common], help="show the old and the new text of the changed sections")
    s.add_argument("revision", help="the new revision")
    s.add_argument("--private", action="store_true", help="permit a private text")
    s = change.add_parser("decide", parents=[common], help="say if the source changes that wait affect a claim")
    s.add_argument("claim")
    s.add_argument("verdict", choices=["unaffected", "affected", "uncertain"])
    s.add_argument("--reason", required=True)
    s.add_argument("--since", metavar="VERSION", help="with `affected`: the first version with the new rule, if brain does not find it")
    s = change.add_parser("effect", parents=[common], help="the pages, study files, questions and skills that use an affected claim")
    s.add_argument("claim", nargs="?", help="only this claim, also before a verdict; default: all that you called affected and that still leave work")
    s = change.add_parser("compare", parents=[common], help="give an agent the changed sections and the claims that they can affect; brain calls no model")
    s.add_argument("source", nargs="?", metavar="PACKAGE|SOURCE", help="for example pkg:pypi/httpx; default: the first that waits")
    s.add_argument("--private", action="store_true", help="also private texts; the agent sends them to its model provider")
    s = change.add_parser("propose", parents=[common], help="store the answers of a model as proposals; the user decides")
    s.add_argument("file", type=Path)
    s.add_argument("--model", metavar="NAME", required=True)
    review = sub.add_parser("review", help="what a check by meaning found in the wiki, and what waits for your decision").add_subparsers(dest="action", required=True, parser_class=Parser)
    s = review.add_parser("list", parents=[common], help="show the open findings; one whose text changed is closed")
    s.add_argument("--all", action="store_true", help="also closed and dismissed findings")
    s = review.add_parser("pages", parents=[common], help="the pages of one domain, or the study files, that changed since a model read them; brain calls no model")
    s.add_argument("domain", nargs="?", help="`learning` for the study files; default: the domain with the most changed pages")
    s.add_argument("--all", action="store_true", help="also pages that did not change")
    s = review.add_parser("add", parents=[common], help="store what a model found; the user decides")
    s.add_argument("file", type=Path)
    s.add_argument("--model", metavar="NAME", required=True)
    s = review.add_parser("decide", parents=[common], help="say if a finding is right")
    s.add_argument("finding")
    s.add_argument("verdict", choices=["accepted", "dismissed"], help="accepted: the pages must be corrected. dismissed: it is no problem, and it does not come back")
    s.add_argument("--reason", required=True)
    project = sub.add_parser("project", help="folders whose lock files say which versions you use; brain never changes them and runs nothing in them").add_subparsers(dest="action", required=True, parser_class=Parser)
    s = project.add_parser("add", parents=[common], help="register one folder and read its lock files: uv.lock, poetry.lock, pdm.lock, pylock.toml, requirements.txt, package-lock.json, yarn.lock, pnpm-lock.yaml")
    s.add_argument("folder", type=Path)
    s.add_argument("--name", help="default: the name of the folder")
    s = project.add_parser("scan", parents=[common], help="read the lock files again; brain never does this by itself")
    s.add_argument("project", nargs="*", help="name or ID; default: all")
    s = project.add_parser("list", parents=[common], help="show the registered folders, and what the last scan found")
    s.add_argument("project", nargs="*", help="name or ID; default: all")
    s.add_argument("--packages", action="store_true", help="also each package with its versions")
    s = project.add_parser("remove", parents=[common], help="delete what brain stored about a folder; the folder does not change")
    s.add_argument("project", help="name or ID")
    s = project.add_parser("map", parents=[common], help="say which package a source is about, if its subject is not the name of the package")
    s.add_argument("source", help="a subject exactly as it is stored, or a document ID, revision ID or web address")
    s.add_argument("package", nargs="?", help="for example pkg:pypi/httpx or pkg:npm/@scope/name")
    s.add_argument("--remove", action="store_true", help="forget what was said about this source")
    s = sub.add_parser("wiki", help="work with the pages in wiki/").add_subparsers(dest="action", required=True, parser_class=Parser)
    wiki = s
    s = wiki.add_parser("check", parents=[common], help="check quotes, links, IDs, index and claims; changes nothing")
    s.add_argument("--staged", action="store_true", help="check only what the next Git commit contains")
    s = wiki.add_parser("begin", parents=[common], help="save the user's edits and open a run; only one run can be open")
    s.add_argument("--op", required=True, choices=["ingest", "query", "lint", "learn", "relearn", "refresh", "promote", "change"])
    s.add_argument("--model", help="the name of the model that edits")
    wiki.add_parser("status", parents=[common], help="show the open run and the changed files")
    s = wiki.add_parser("commit", parents=[common], help="check the named files and save them as one commit")
    s.add_argument("files", nargs="*", help="each file that you changed, created or deleted")
    s.add_argument("-m", "--message", required=True)
    s.add_argument("--source", action="append", default=[], help="a revision that these pages now contain; can be repeated")
    s.add_argument("--leave-others", action="store_true", help="other changed files belong to the user; leave them")
    s.add_argument("--approve", metavar="CODE", help="only after the user agreed to the listed changes")
    s = wiki.add_parser("abort", parents=[common], help="put back the last commit; the changes are kept as a patch")
    s.add_argument("files", nargs="*")
    s.add_argument("--all", action="store_true", help="all changed files, also edits of the user")
    s = wiki.add_parser("revert", parents=[common], help="undo one run with a new commit")
    s.add_argument("run", help="run ID or commit")
    wiki.add_parser("split-index", parents=[common], help="divide wiki/index.md by domain when it passes 200 pages or 40 kB; revert undoes it")
    wiki.add_parser("proposals", parents=[common], help="list the unattended runs that work, wait for you or were abandoned")
    s = wiki.add_parser("merge", parents=[common], help="show a proposal of an unattended run; you can then merge it, only in a terminal")
    s.add_argument("run")
    s = wiki.add_parser("drop", parents=[common], help="remove a proposal; its changes are kept as a patch")
    s.add_argument("run")
    s = wiki.add_parser("mark-agent", parents=[common], help="an agent made this commit under the user's name; do not protect its lines")
    s.add_argument("commit")
    claim = sub.add_parser("claim", help="tracked claims: state, evidence and history").add_subparsers(dest="action", required=True, parser_class=Parser)
    s = claim.add_parser("list", parents=[common], help="list the claims, their page and their evidence")
    s.add_argument("--state", choices=["current", "under_review", "superseded", "retired"])
    s.add_argument("--source", help="only claims that rest on this document or revision")
    s.add_argument("--recheck", action="store_true", help="only claims under review, or that a source change can affect")
    s.add_argument("--private", action="store_true", help="also show reasons from private texts")
    s = claim.add_parser("show", parents=[common], help="show one claim with its history")
    s.add_argument("claim")
    s = claim.add_parser("set", parents=[common], help="put a claim under review, end the review, or confirm that it was removed")
    s.add_argument("claim")
    s.add_argument("state", choices=["under_review", "current", "retired"])
    learner = sub.add_parser("learner", help="skills, questions, answers and levels").add_subparsers(dest="action", required=True, parser_class=Parser)
    s = learner.add_parser("status", parents=[common], help="show each skill with its level, the reasons and what is missing")
    s.add_argument("competency", nargs="?")
    s = learner.add_parser("due", parents=[common], help="what to ask today: failed checks, source changes, skill checks and recall questions")
    s.add_argument("--days", type=int, default=0, help="also what is due in the next days")
    s = learner.add_parser("plan", parents=[common], help="choose what to do in the time that you have, with a reason for each choice")
    s.add_argument("--minutes", type=int, required=True)
    s = learner.add_parser("show", parents=[common], help="show one skill with its questions, answers and level history")
    s.add_argument("competency")
    s = learner.add_parser("grade", parents=[common], help="the user judges an answer, in a terminal")
    s.add_argument("attempt")
    s = learner.add_parser("ask", parents=[common], help="give out a question in an open session")
    s.add_argument("item", nargs="?")
    s.add_argument("--new", type=Path, metavar="FILE", help="add the question from this file with one Item/1 object, and give it out")
    s.add_argument("--session", required=True)
    s.add_argument("--no-lesson", action="store_true", help="give out the question although a lesson must come first, because the user wants to try again")
    s = learner.add_parser("code", parents=[common], help="read the code of the project of a session at its commit; brain runs nothing and reads no uncommitted text")
    s.add_argument("path", nargs="?", default="", help="a file or a folder of the project; default: its top folder")
    how = s.add_mutually_exclusive_group(required=True)
    how.add_argument("--session")
    how.add_argument("--item", help="show the places of this question, and if the newest commit still has them")
    s.add_argument("--lines", metavar="FIRST-LAST")
    s.add_argument("--find", metavar="TEXT", help="list the lines with this exact text")
    s = learner.add_parser("taught", parents=[common], help="record that a skill was explained or practised with help")
    s.add_argument("competency")
    s.add_argument("--session")
    s.add_argument("--method", required=True, help="for example: worked example, contrast, explanation")
    s.add_argument("--reason", required=True)
    s.add_argument("--minutes", type=int, help="how long the lesson was; a skill in a trial needs it")
    s.add_argument("--outside-trial", action="store_true", help="the user wants a lesson that does not fit the open trial; the pair of this skill then does not count")
    group = learner.add_parser("trial", help="compare two ways to learn with pairs of equal skills and a random method for each").add_subparsers(dest="verb", required=True, parser_class=Parser)
    s = group.add_parser("create", parents=[common], help="fix the question, the two methods, the number of pairs and the days until the test, from a file with one Trial/1 object")
    s.add_argument("file", type=Path)
    s = group.add_parser("pair", parents=[common], help="add two skills that are equally difficult; brain chooses the method of each at random")
    s.add_argument("first", metavar="COMPETENCY")
    s.add_argument("second", metavar="COMPETENCY")
    s.add_argument("--why", required=True, help="why they are equally difficult")
    s = group.add_parser("show", parents=[common], help="show the pairs, the method of each skill and its next step, without a score; default: the open trial")
    s.add_argument("trial", nargs="?")
    s = group.add_parser("grade", parents=[common], help="without a file: the answers that wait for a grade, without the method. With a file: store one BlindGrades/1 object")
    s.add_argument("file", type=Path, nargs="?")
    s = group.add_parser("close", parents=[common], help="end the open trial; before all pairs have their test, only the user can do this, in a terminal")
    s.add_argument("--reason")
    s = group.add_parser("result", parents=[common], help="show all scores, the differences and what chance alone would give; only after the end")
    s.add_argument("trial", nargs="?")
    group = learner.add_parser("competency", help="skills").add_subparsers(dest="verb", required=True, parser_class=Parser)
    s = group.add_parser("add", parents=[common], help="add something that a person can do")
    s.add_argument("statement")
    s.add_argument("--target", type=int, choices=range(1, 6), default=4, help="the level to reach")
    s.add_argument("--requires", action="append", default=[], metavar="CLAIM", help="a claim of the wiki that must stay true; can be repeated")
    s.add_argument("--supported-by", action="append", default=[], metavar="CLAIM")
    s.add_argument("--after", action="append", default=[], metavar="COMPETENCY", help="a skill to learn first")
    s.add_argument("--session", help="the open session that will ask about it")
    s = group.add_parser("retire", parents=[common], help="take a skill out of the lists; its records stay")
    s.add_argument("competency")
    group = learner.add_parser("material", help="study files in learning/").add_subparsers(dest="verb", required=True, parser_class=Parser)
    s = group.add_parser("check", parents=[common], help="check the form, links and quotes of curricula and study guides, and what has no skill or source; changes nothing")
    s.add_argument("files", nargs="*", metavar="FILE", help="default: each curriculum and guide in learning/")
    s = learner.add_parser("exercises", parents=[common], help="write a page with stored questions to work alone; it has no answers and records nothing")
    which = s.add_mutually_exclusive_group(required=True)
    which.add_argument("--skill", action="append", metavar="COMPETENCY", help="can be repeated")
    which.add_argument("--curriculum", metavar="FILE")
    which.add_argument("--due", action="store_true", help="the recall questions that are due, and unused questions for the skills that are due")
    s.add_argument("--topic", help="with --curriculum: only this topic")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--name", default="set", help="the page is dashboards/exercises-NAME.md")
    group = learner.add_parser("item", help="questions").add_subparsers(dest="verb", required=True, parser_class=Parser)
    s = group.add_parser("add", parents=[common], help="add a question from a file with one Item/1 object")
    s.add_argument("file", type=Path)
    s = group.add_parser("show", parents=[common], help="show a question with its criteria, to judge an answer from a page of exercises; it is not given out")
    s.add_argument("item")
    group = learner.add_parser("session", help="study sessions").add_subparsers(dest="verb", required=True, parser_class=Parser)
    s = group.add_parser("start", parents=[common])
    s.add_argument("--mode", required=True, choices=["study", "socratic", "drill", "practice", "exam", "onboard", "relearn"])
    s.add_argument("--goal")
    s.add_argument("--minutes", type=int)
    s.add_argument("--project", help="name or ID: questions can be about the code of this registered project; `onboard` needs it")
    s.add_argument("--commit", help="with --project: the commit that all questions are about; default: the newest")
    s = group.add_parser("resume", parents=[common], help="show the facts that are necessary to continue; default: the newest open session")
    s.add_argument("session", nargs="?")
    s = group.add_parser("end", parents=[common])
    s.add_argument("session")
    group = learner.add_parser("attempt", help="answers").add_subparsers(dest="verb", required=True, parser_class=Parser)
    s = group.add_parser("add", parents=[common], help="store an answer from a file with one Attempt/1 object")
    s.add_argument("file", type=Path)
    group = learner.add_parser("misconception", help="wrong ideas behind errors").add_subparsers(dest="verb", required=True, parser_class=Parser)
    s = group.add_parser("add", parents=[common], help="record a wrong idea that an answer shows, or a possible shared cause, from a file with one Misconception/1 object")
    s.add_argument("file", type=Path)
    s = group.add_parser("list", parents=[common], help="show each wrong idea with its status, its reason and the answers that show it")
    s.add_argument("competency", nargs="?")
    s.add_argument("--all", action="store_true", help="also the rejected ones")
    group = learner.add_parser("recheck", help="skills that a source change affects").add_subparsers(dest="verb", required=True, parser_class=Parser)
    s = group.add_parser("list", parents=[common], help="show the open checks: what changed, and which skill needs a new answer")
    s.add_argument("competency", nargs="?")
    s.add_argument("--private", action="store_true", help="also show reasons from private texts")
    s = group.add_parser("waive", parents=[common], help="the user ends a check without an answer, in a terminal")
    s.add_argument("recheck")
    s.add_argument("--reason", required=True)
    s = learner.add_parser("export", parents=[common], help="write all learning records as JSON Lines, with a summary to read, into a new folder; the folder is private")
    s.add_argument("folder", type=Path)
    s = learner.add_parser("import", parents=[common], help="read an export into a system that has no learning records")
    s.add_argument("folder", type=Path, help="the folder of the export")
    s.add_argument("--drop-missing", action="store_true", help="leave out links to claims and source changes that this system does not have")
    s = sub.add_parser("quote", parents=[common], help="find an exact quote in a stored source, and its page or section")
    s.add_argument("revision")
    s.add_argument("text")
    s.add_argument("--private", action="store_true", help="for a private source: also show the nearest words if the quote is wrong")
    s.set_defaults(closed=False)  # the MCP server sets it: no answer about a private source
    s = sub.add_parser("search", parents=[common], help="find passages in the wiki and in stored sources by their words")
    s.add_argument("query", nargs="+", help="""words; or, inside single quotes: '"an exact phrase" -excluded'""")
    s.add_argument("--layer", choices=["wiki", "evidence"], help="default: both, as two lists")
    s.add_argument("--kind", help="for example web, post, note, topic or concept")
    s.add_argument("--subject", help="for example pkg:pypi/httpx")
    s.add_argument("--rev", help="search only this source revision")
    s.add_argument("--all-revisions", action="store_true", help="also search older revisions")
    s.add_argument("--limit", type=int, default=5, help="results in each list, 1 to 20")
    s.add_argument("--private", action="store_true", help="also search private texts")
    s = sub.add_parser("read", parents=[common], help="show a wiki page or a stored source, or one section of it")
    s.add_argument("name", help="page name, or revision; add #Section or #page=5 for one part")
    s.add_argument("--from", dest="start", type=int, default=0, help="continue at this character")
    s.add_argument("--max-chars", type=int, default=20000)
    s.add_argument("--private", action="store_true", help="permit a private text")
    s = sub.add_parser("forget", parents=[common], help="remove a source for ever; without a confirmation in a terminal it only shows what it would do")
    s.add_argument("source", help="document ID, revision ID or web address")
    s.add_argument("--allow", action="store_true", help="only after the user decided it: a removed source may be stored again")
    s.add_argument("--private", action="store_true", help="also show the title, address and quotes of a private source")
    s = sub.add_parser("digest", parents=[common], help="a short summary of the week: what needs you now, what waits, what changed, and what nobody checked; fetches nothing")
    s.add_argument("--days", type=int, default=7, help="the period for the changed sources, 1 to 90 days; default: 7. Open work is always shown")
    s.add_argument("--private", action="store_true", help="also show the titles of private sources")
    s = sub.add_parser("dashboards", parents=[common], help="write the generated pages in dashboards/ again; changes nothing else")
    s.add_argument("name", nargs="?", choices=DASHBOARDS, help="only this page; default: all")
    sub.add_parser("rebuild", parents=[common], help="make the search index again; never necessary in normal use")
    s = sub.add_parser("backup", parents=[common], help="copy the vault and the data folder; each new copy adds only what changed")
    s.add_argument("folder", nargs="?", help="a folder on another disk; default: folder in [backup] of brain.toml, or the data folder")
    how = s.add_mutually_exclusive_group()
    how.add_argument("--verify", action="store_true", help="read a snapshot completely and check it; changes nothing")
    how.add_argument("--list", action="store_true", help="list the snapshots")
    s.add_argument("--snapshot", help="with --verify: this snapshot, not the newest")
    s = sub.add_parser("restore", parents=[common], help="restore a snapshot into new or empty folders")
    s.add_argument("folder", help="the backup folder")
    s.add_argument("--snapshot", help="default: the newest")
    s.add_argument("--vault", help="default: the original place")
    s.add_argument("--data-dir")
    s.add_argument("--keep-vault", action="store_true", help="restore only the data folder and connect it to the vault that is there")
    s = sub.add_parser("mcp", help="tools for an agent over standard input and output; the agent program starts it")
    s.add_argument("--profile", required=True, choices=["read", "learn", "author"], help="read: search and read. learn: also the learning records. author: read, and write one proposal for the wiki within the limits of brain.toml")
    s.add_argument("--provider", metavar="NAME", help="who receives the answers. Private texts need this name in [mcp] of brain.toml")
    return p


def _call(*command: str, **values) -> dict:
    """For the MCP server: the function behind a command. The values do not go through the parser, so none of them can become an option."""
    a = _parser().parse_args([*command, "--json"])
    vars(a).update(values)
    return label(_run(a)[0])


def _run(a) -> tuple[dict, int]:
    if a.command == "mcp":
        from .mcp.server import serve
        if a.profile == "author":
            from .wiki.proposal import Work
            raise SystemExit(serve(a.profile, a.provider, _call, Work(load())))
        raise SystemExit(serve(a.profile, a.provider, _call))
    if a.command in ("doctor", "restore"):
        from .currency import forget
        from .learner import report
        from .wiki import claims, proposal, run
        doctor.CHECKS[:] = [run.diagnose, proposal.diagnose, forget.diagnose, claims.diagnose, report.diagnose]
    if a.command == "init":
        from .wiki.setup import init
        return init(resolve(a.vault, a.data_dir), a.existing), 0
    if a.command == "doctor":
        report = doctor.diagnose(a.repair)
        return report, 0 if report["ok"] else 2
    if a.command == "migrate":
        return db.migrate(load().state), 0
    if a.command == "import":
        from .acquire.batch import import_items
        return import_items(load(), Path(a.file) if a.file else None, tool=a.tool, sensitivity=a.sensitivity, dry_run=a.dry_run)
    if a.command == "crawl":
        from .acquire.crawl import crawl, crawls
        given = {k: v for k, v in vars(a).items() if k not in ("command", "json", "seed")}
        if not a.seed:
            if any(v not in (None, False) for k, v in given.items() if k != "max_minutes"):
                raise BrainError("USAGE", "Give the address of the first page")
            return crawls(load())
        return crawl(load(), a.seed, **given, progress=(lambda text: None) if a.json else (lambda text: print(text, file=sys.stderr, flush=True)))
    if a.command == "work":
        from .acquire.work import recheck, work
        if a.recheck:
            if a.retry_failed or a.limit is not None:
                raise BrainError("USAGE", "Use --recheck alone")
            return recheck(load())
        show = (lambda text: None) if a.json else (lambda text: print(text, file=sys.stderr, flush=True))
        return work(load(), max_minutes=a.max_minutes, limit=a.limit, retry_failed=a.retry_failed, progress=show)
    if a.command == "triage":
        from .acquire import triage
        return triage.choose(load(), a.state, a.source) if a.action == "set" else triage.run(load(), dry_run=a.dry_run, everything=a.all, private=a.private), 0
    if a.command == "refresh":
        from .acquire.refresh import refresh
        if bool(a.source) + a.all + a.due > 1:
            raise BrainError("USAGE", "Use only one: --all, --due, or the names of sources")
        show = (lambda text: None) if a.json else (lambda text: print(text, file=sys.stderr, flush=True))
        return refresh(load(), a.source, everything=a.all, due=a.due, max_minutes=a.max_minutes, private=a.private, progress=show)
    if a.command == "schedule":
        from .currency import coverage
        if a.action == "coverage":
            return coverage.gaps(load(), a.private), 0
        return coverage.set_policy(load(), a.policy, a.source) if a.action == "set" else coverage.report(load(), a.source, due=a.due, private=a.private), 0
    if a.command == "change":
        from .currency import candidates, changes, comparison
        if a.action == "decide":
            return candidates.decide(load(), a.claim, a.verdict, a.reason, a.since), 0
        if a.action == "effect":
            from .currency import effect
            return effect.report(load(), a.claim), 0
        if a.action == "compare":
            return comparison.task(load(), a.source, a.private), 0
        if a.action == "propose":
            return comparison.propose(load(), a.file, a.model), 0
        return changes.list_changes(load(), a.source, a.all, a.private) if a.action == "list" else changes.show(load(), a.revision, a.private), 0
    if a.command == "review":
        from .currency import review
        if a.action == "pages":
            return review.pages(load(), a.domain, a.all), 0
        if a.action == "add":
            return review.add(load(), a.file, a.model), 0
        return review.decide(load(), a.finding, a.verdict, a.reason) if a.action == "decide" else review.report(load(), a.all), 0
    if a.command == "project":
        from .project import registry
        if a.action == "add":
            return registry.add(load(), a.folder, a.name), 0
        if a.action == "scan":
            return registry.scan(load(), a.project), 0
        if a.action == "list":
            return registry.report(load(), a.project, a.packages), 0
        if a.action == "remove":
            return registry.remove(load(), a.project), 0
        from .currency import applicability
        if bool(a.package) == a.remove:
            raise BrainError("USAGE", "Name a package, or use --remove")
        applicability.map_source(load(), a.source, a.package)
        return registry.report(load()), 0
    if a.command in ("search", "rebuild"):
        from .retrieve import index, search
        show = (lambda text: None) if a.json else (lambda text: print(text, file=sys.stderr, flush=True))
        if a.command == "rebuild":
            return index.rebuild(load(), show), 0
        return search.search(load(), " ".join(a.query), layer=a.layer, kind=a.kind, subject=a.subject, rev=a.rev, all_revisions=a.all_revisions, limit=a.limit, private=a.private, progress=show), 0
    if a.command == "digest":
        from .currency import digest
        if not 1 <= a.days <= 90:
            raise BrainError("USAGE", "--days is 1 to 90")
        return digest.report(load(), a.days, a.private), 0
    if a.command == "dashboards":
        return _dashboards(load(), [a.name] if a.name else DASHBOARDS), 0
    if a.command == "read":
        from .retrieve.search import read
        return read(load(), a.name, start=a.start, limit=a.max_chars, private=a.private), 0
    if a.command == "forget":
        from .currency import forget
        return forget.allow(load(), a.source) if a.allow else forget.forget(load(), a.source, private=a.private, ask=not a.json), 0
    if a.command == "backup":
        from .core import backup
        folder = Path(a.folder) if a.folder else None
        if a.snapshot and not a.verify:
            raise BrainError("USAGE", "--snapshot needs --verify")
        if not (a.list or a.verify):
            return backup.backup(load(), folder)
        cfg = resolve() if folder else load()  # the data folder can be lost at this moment
        return (backup.list_snapshots(cfg, folder), 0) if a.list else backup.verify(cfg, folder, a.snapshot)
    if a.command == "restore":
        from .core.backup import restore
        given = bool(a.vault or os.environ.get("BRAIN_VAULT_PATH"))
        return restore(Path(a.folder), Config(resolve(a.vault, a.data_dir).vault, data_dir(a.data_dir)), vault_given=given, snapshot=a.snapshot, keep_vault=a.keep_vault)
    if a.command == "wiki":
        if a.action == "check":
            from .wiki.check import check
            return check(load(), a.staged)
        from .wiki import run
        if a.action == "begin":
            return run.begin(load(), a.op, a.model), 0
        if a.action == "status":
            return run.status(load()), 0
        if a.action == "commit":
            return run.commit(load(), a.message, a.files, leave_others=a.leave_others, approve=a.approve, sources=a.source)
        if a.action == "abort":
            return run.abort(load(), a.files, a.all), 0
        if a.action == "revert":
            return run.revert(load(), a.run)
        if a.action == "split-index":
            return run.split_index(load())
        if a.action in ("proposals", "merge", "drop"):
            from .wiki import proposal
            return proposal.merge(load(), a.run, ask=not a.json) if a.action == "merge" else (proposal.report(load()) if a.action == "proposals" else proposal.drop(load(), a.run), 0)
        return run.mark_agent(load(), a.commit), 0
    if a.command == "claim":
        from .wiki import claims
        if a.action == "list":
            return claims.report(load(), state=a.state, source=a.source, recheck=a.recheck, private=a.private), 0
        return claims.report(load(), only=a.claim) if a.action == "show" else claims.set_state(load(), a.claim, a.state), 0
    if a.command == "learner":
        return _learner(load(), a), 0
    if a.command == "quote":
        from .core.quotes import verify
        found = verify(load(), a.revision, a.text, a.private, a.closed)
        return found, 0 if found["found"] else 2
    options = dict(title=a.title, author=a.author, kind=a.kind, subject=a.subject, subject_version=a.subject_version, sensitivity=a.sensitivity)
    if a.source.lower().startswith(("http://", "https://")):
        if a.url:
            raise BrainError("USAGE", "--url is only for local files")
        from .acquire.web import ingest_url
        return ingest_url(load(), a.source, **options)
    from .acquire.local import ingest_file
    return ingest_file(load(), Path(a.source), url=a.url, **options), 0


def _dashboards(cfg: Config, names) -> dict:
    from .core import dashboards
    pages, findings = [], []
    for name in names:
        if name == "knowledge":  # one module for each page: collect, render, attention, details
            from .currency import knowledge as page
        elif name == "projects":  # one file for each registered project
            from .currency import projects as page
        elif name == "coverage":
            from .currency import sites as page
        else:
            from .learner import dashboard as page
        data = page.collect(cfg)
        files, more = data if name == "projects" else ({name: data}, [])
        findings += more
        for file, data in files.items():
            path, copy = dashboards.write(cfg, file, lambda: page.render(data, dashboards.kept(cfg, file)))
            pages.append({"name": name, "path": path, "copy": copy, "attention": page.attention(data), "details": page.details(data)})
            if copy:
                findings.append({"severity": "warn", "code": "DASHBOARD_EDITED", "target": path, "detail": f"The page was changed by hand. That version is now {copy}. Move your text to notes/: dashboards/ is not in Git or in the backup."})
            if dashboards.in_git(cfg, path):
                findings.append({"severity": "warn", "code": "DASHBOARD_IN_GIT", "target": path, "detail": "Git does not ignore this page. Add dashboards/ to .gitignore, and remove the page from Git."})
    return {"contract": "DashboardResult/1", "ok": True, "pages": pages, "findings": findings}


def _learner(cfg: Config, a) -> dict:
    from .learner import records, report
    done = lambda **ids: {"contract": "LearnerRecord/1", **ids}
    what = (a.action, getattr(a, "verb", None))
    if what == ("competency", "add"):
        if a.requires or a.supported_by:
            from .wiki import claims
            claims.ensure(cfg)
        return done(competency_id=records.add_competency(cfg, a.statement, target=a.target, required=a.requires, supporting=a.supported_by, prerequisites=a.after, session=a.session))
    if what == ("competency", "retire"):
        return done(competency_id=records.retire(cfg, a.competency))
    if what == ("item", "add"):
        return done(item_id=records.add_item(cfg, a.file))
    if what == ("item", "show"):
        return records.show_item(cfg, a.item)
    if what == ("session", "start"):
        if a.commit and not a.project:
            raise BrainError("USAGE", "--commit needs --project")
        if not a.project:
            return done(session_id=records.start(cfg, a.mode, a.goal, a.minutes))
        from .project import code
        where = code.fix(cfg, a.project, a.commit or "HEAD")
        return done(session_id=records.start(cfg, a.mode, a.goal, a.minutes, where), **where)
    if what == ("session", "end"):
        return done(session_id=records.end(cfg, a.session))
    if what == ("session", "resume"):
        return report.resume(cfg, a.session)
    if what == ("material", "check"):
        from .learner import material
        from .wiki import check, claims
        claims.ensure(cfg)
        names = material.find(cfg, a.files)
        return material.check(cfg, names, check.study_files(cfg, names, material.guides(cfg, names)))
    if a.action == "exercises":
        from .learner import material
        if not 1 <= a.limit <= material.MOST or a.topic is not None and not a.curriculum:
            raise BrainError("USAGE", f"--limit is 1 to {material.MOST}, and --topic needs --curriculum")
        return material.exercises(cfg, None if a.due else a.skill or material.topic_skills(cfg, *material.find(cfg, [a.curriculum]), a.topic), a.limit, a.name)
    if a.action == "trial":
        from .learner import trial
        if a.verb == "grade":
            return trial.grade(cfg, a.file) if a.file else trial.task(cfg)
        return {"create": lambda: trial.create(cfg, a.file), "pair": lambda: trial.pair(cfg, a.first, a.second, a.why), "show": lambda: trial.show(cfg, a.trial), "close": lambda: trial.close(cfg, a.reason),
                "result": lambda: trial.result(cfg, a.trial)}[a.verb]()
    if a.action == "misconception":
        from .learner import misconceptions
        if a.verb == "list":
            return misconceptions.listing(cfg, a.competency, a.all)
        return done(misconception_id=records.add_misconception(cfg, a.file))
    if a.action == "recheck":
        from .currency import recheck
        return recheck.waiting(cfg, a.competency, a.private) if a.verb == "list" else recheck.waive(cfg, a.recheck, a.reason)
    if a.action == "export":
        from .currency import recheck
        from .learner import exchange
        recheck.settle(cfg)
        return exchange.export(cfg, a.folder)
    if a.action == "import":
        from .learner import exchange
        file = exchange.read(a.folder)
        if file.claims:
            from .wiki import claims
            claims.ensure(cfg)
        return exchange.load(cfg, file, a.drop_missing)
    if what == ("attempt", "add"):
        from .currency import recheck
        attempt, competency = records.answer(cfg, a.file)
        recheck.settle(cfg)
        return report.status(cfg, competency, attempt=attempt)
    if a.action == "ask":
        if bool(a.item) == bool(a.new):
            raise BrainError("USAGE", "Name a question, or use --new with a file")
        from .project import code
        return records.add_item(cfg, a.new, a.session, a.no_lesson, lambda *place: code.place(cfg, *place)) if a.new else records.ask(cfg, a.item, a.session, a.no_lesson)
    if a.action == "code":
        from .project import code
        if a.lines and a.find or a.item and (a.path or a.lines or a.find):
            raise BrainError("USAGE", "Use --lines or --find with a session, and --item alone")
        where = records.code_of(cfg, a.session, a.item)
        return code.places(cfg, a.item, where) if a.item else code.view(cfg, where, a.path, a.lines, a.find)
    if a.action == "due":
        from .currency import applicability, recheck
        from .learner import schedule
        if not 0 <= a.days <= 365:
            raise BrainError("USAGE", "--days is 0 to 365")
        recheck.settle(cfg)
        return schedule.due(cfg, a.days, applicability.notes(cfg))
    if a.action == "plan":
        from .currency import applicability, recheck
        from .learner import planner
        if not 5 <= a.minutes <= 480:
            raise BrainError("USAGE", "--minutes is 5 to 480")
        recheck.settle(cfg)
        return planner.plan(cfg, a.minutes, applicability.notes(cfg))
    if a.action == "taught":
        return done(intervention_id=records.teach(cfg, a.competency, a.session, a.method, a.reason, a.minutes, a.outside_trial))
    if a.action == "grade":
        from .currency import recheck
        competency = records.grade(cfg, a.attempt)
        recheck.settle(cfg)
        return report.status(cfg, competency, attempt=a.attempt)
    from .currency import states
    return states.add(cfg, report.show(cfg, a.competency) if a.action == "show" else report.status(cfg, a.competency))


STATES = {"never_assessed": "NOT ASKED YET", "forgotten": "FORGOTTEN", "misunderstood": "WRONG IDEA", "claim_changed": "THE RULE CHANGED, not you", "claim_not_applicable": "NOT FOR YOUR PROJECTS", "item_obsolete": "OLD QUESTION"}


def _level_text(x: dict) -> list[str]:
    level = "not assessed" if x["demonstrated_level"] is None else f"level {x['demonstrated_level']} of 5"
    earlier = f" (was {x['highest_level']})" if (x["highest_level"] or 0) > (x["demonstrated_level"] or 0) else ""
    out = [f"{x['competency_id']} {x['statement']}", f"   {level}{earlier}, goal {x['target_level']}: {'; '.join(x['because'])}"]
    if x["missing"] and (x["demonstrated_level"] or 0) < x["target_level"]:
        out.append(f"   next level needs: {'; '.join(x['missing'])}")
    if t := x["trial"]:
        out.append("   IN A TRIAL: " + {"lesson": f"the next lesson uses `{t['method']}`: {t['how']}", "wait": f"the test is from {(t['test_from'] or '')[:10]}, and no lesson before it", "test": f"the test is now, {t['questions'] - t['asked']} new questions in an exam, and no lesson before it"}[t["step"]])
    names = {"needs_recheck": "a source changed: recheck this", "no_known_change": "no known change in its sources", "not_monitored": "no source is checked for changes"}
    last = x["last_recheck"]
    if last and last["status"] == "satisfied":
        out.append(f"   rechecked{' for ' + last['target_version'] if last['target_version'] else ''} on {last['at'][:10]}" + (", a check on a later day is still open" if x["delayed_check_pending"] else ""))
    if x["review_due_at"]:
        out.append(f"   next question due on {x['review_due_at'][:10]}")
    out += [f"   {'' if s['certain'] else 'POSSIBLE '}{STATES[s['state']]}: {s['text']}" for s in x.get("states", [])]
    return out + ([f"   {names[x['currency']]}"] if x["currency"] in names and not any(s["state"] == "claim_changed" for s in x.get("states", [])) else [])


WORK_NAMES = {"trial_test": "TEST OF THE TRIAL", "source_changed": "CHANGED", "forgotten": "FAILED CHECK", "skill_check": "skill check", "recall": "recall question", "misconception": "WRONG IDEA", "practice": "practical task", "learn": "topic"}


def _plan_text(r: dict) -> str:
    out = [f"{x['minutes']:3} min  {WORK_NAMES[x['kind']]}: {x['statement']} ({x['why']}) {x['item_id'] or x['competency_id']}" for x in r["choices"]]
    out += [f"Not in this plan: {x['count']} x {WORK_NAMES[x['kind']]}, {x['why']}" for x in r["left_out"]]
    return "\n".join([f"Plan: {r['planned_minutes']} of {r['minutes']} minutes", *out, *([r["ask"]] if r["ask"] else []), r["note"]])


def _due_text(r: dict) -> str:
    out = [f"{WORK_NAMES[x['kind']]}: {x['statement']} ({x['why']}{', ' + str(x['days_late']) + (' day late' if x['days_late'] == 1 else ' days late') if x['days_late'] else ''}) {x['item_id'] or x['competency_id']}" for x in r["due"]]
    return "\n".join((out or ["Nothing is due"]) + ([f"After that: {r['next_due_at'][:10]}"] if r["next_due_at"] else []))


def _trial_text(r: dict) -> str:
    """The view, the task or the result of a trial."""
    kind = r["contract"].split("/")[0]
    if kind == "BlindTask":
        out = [line for x in r["answers"] for line in ("", f"{x['code']}: {x['prompt']}", *(f"   {k['id']}: {k['text']}{'' if k['required'] else ' (not required)'}" for k in x["criteria"]), f"   ANSWER: {x['response']}")]
        return "\n".join([f"{len(r['answers'])} answers to grade now, {r['later']} later when their pair is complete", *out])
    if kind == "BlindResult":
        return f"{r['stored']} grades stored"
    out = [f"{r['trial_id']}: {r['question']}", *(f"   {m['id']}: {m['how']}" for m in r["methods"])]
    if kind == "TrialResult":
        for p in r["pairs"]:
            out.append(f"pair {p['pair']}: difference {p['difference']:+.2f}")
            out += [f"   {s['method']}: {s['score']:.2f} ({', '.join(format(a['score'], '.2f') for a in s['answers'])}), {s['lessons']} lessons, {s['minutes']} minutes, test after {s['days_until_test']} days: {s['statement']}" for s in p["skills"]]
        out += [f"pair {x['pair']} does not count: {x['why']}" for x in r["left_out"]]
        return "\n".join([*out, *([f"mean difference {r['mean_difference']:+.2f}"] if r["pairs"] else []), r["reading"]])
    steps = {"lesson": "needs a lesson with this method", "wait": "waits for the test", "test": "TEST NOW", "done": "test complete", "broken": "does not count"}
    out.append(f"{r['tested_pairs']} of {r['planned_pairs']} pairs are tested, {r['questions']} questions for each skill, {r['days']} days after the lesson{'' if not r['closed_at'] else '. Closed: ' + r['close_reason']}")
    for p in r["pairs"]:
        out.append(f"pair {p['pair']}, {p['state']}: {p['why']}")
        out += [f"   {s['competency_id']} {s['method']}: {steps[s['step']]}{', from ' + s['test_from'][:10] if s['step'] == 'wait' else ''}{', ' + str(s['asked']) + ' of ' + str(s['questions']) + ' answers' if s['step'] == 'test' else ''}{': ' + s['broken'] if s['broken'] else ''}: {s['statement']}" for s in p["skills"]]
    return "\n".join(out + ([f"{r['to_grade']} answers wait for a grade. See: brain learner trial grade"] if r["to_grade"] else []))


def _ideas_text(r: dict) -> str:
    needs = {"test": "a question that it would get wrong", "correction": "an explanation, and then a question that it would get wrong", "check": "a correct answer on another day to a question that it would get wrong"}
    out = []
    for x in r["misconceptions"]:
        out += [f"{x['misconception_id']} {x['statement']}", f"   {x['status']}: {x['because']}", f"   wrong because: {x['why_wrong']}", f"   correct: {x['correction']}"]
        out += [f"   {len(x['members'])} ideas can have this cause: {', '.join(x['members'])}"] if x["members"] else []
        out += [f"   {o['at'][:10]} {o['skill']}: \"{' '.join(o['response'].split())[:200]}\"" for o in x["seen"]]
        out += [f"   needs {needs[x['needs']]}"] if x["needs"] else []
    return "\n".join(out) or "No wrong idea is recorded"


URGENCY = {"now": ", now", "before_migration": ", before you upgrade", "when_relevant": ", when you use this version"}
RESULTS = {"affects_now": "AFFECTED NOW", "affects_upgrade": "with a later upgrade", "unknown": "UNKNOWN", "not_relevant": "not relevant"}


def _projects_text(projects: list[dict]) -> list[str]:
    """One line for each answer, or one for all projects with the same answer."""
    groups = {}
    for x in sorted(projects, key=lambda x: list(RESULTS).index(x["result"])):
        groups.setdefault((x["result"], x["why"]), []).append(f"{x['name']} (read {x['scanned_at'][:10]})")
    return [f"   {RESULTS[result]}: {', '.join(names)}: {why}" for (result, why), names in groups.items()]


def _lock_text(f: dict) -> str:
    if f["status"] not in ("read", "partial"):
        return f["status"].replace("_", " ")
    lines = (f.get("not_read") or {}).get("first", [])
    return f"{f['packages']} packages" + (", but the list can be incomplete" if f["status"] == "partial" else "") + "".join(f"\n      line {x['line']} NOT READ: {x['why'].replace('_', ' ')}" for x in lines) + (f"\n      and {f['not_read']['count'] - len(lines)} more lines" if lines and f["not_read"]["count"] > len(lines) else "")


def _project_text(r: dict) -> str:
    out = []
    for x in r["projects"]:
        out.append(f"{x['name']} {x['project_id']}: {x['folder']}, read {x['scanned_at'][:10]}" + ("" if x["folder_status"] == "found" else f", FOLDER {x['folder_status'].upper()}"))
        out += [f"   {f['file']}: {_lock_text(f)}" for f in x["files"] if f["status"] != "missing"] or ["   no lock file that brain can read"] * (x["folder_status"] == "found")
        out += [f"      {p['package']} {' '.join(p['versions'])}" for p in x.get("packages", [])]
    out += [f"{m['source']} is about {m['package']}" for m in r["mappings"]]
    out += [f"Its page was changed by hand, so it stays: {x}" for x in r.get("pages_left", [])]
    return "\n".join(out + ([f"Removed: {r['removed']}. The folder did not change."] if "removed" in r else [])) or "No project is registered"


NEXT = {None: "", "probe": " (nobody asked you about it yet)", "teach": " (next: a short lesson)", "check": " (next: one new question)"}


def _recheck_text(r: dict) -> str:
    out = []
    for x in r["rechecks"]:
        out += [f"{x['reassessment_id']} {x['release']}{URGENCY[x['urgency']]}", *(f"   {line}" for line in _level_text(x["competency"])[:2])]
        for k in x["claims"]:
            out.append(f"   {'answered' if k['answered'] else 'CHANGED'}: {k['text'] or k['claim_id']}" + (f" NOW: {k['now']['text']}" if k["now"] else "") + NEXT[k["next"]])
            out.append(f"      {k['to_rev']}: {words(k['reason'] + (' (' + k['section'] + ')' if k['section'] else ''))}")
        out += _projects_text(x["projects"])
        out += [f"   may be affected too: {k['statement']}" for k in x["may_be_affected"]]
    return "\n".join(out) or "No skill needs a new check"


def _exchange_text(r: dict) -> str:
    n = r["counts"]
    out = [f"{n['competency']} skills, {n['item']} questions, {n['attempt']} answers, {n['misconception']} wrong ideas" + (f" -> {r['folder']}" if "folder" in r else " imported")]
    if "folder" in r:
        out += ["The folder has your answers and errors as plain text. Keep it private.", *(f"{f['severity']}: {f['code']} {f['target']} — {f['detail']}" for f in r["findings"])]
    else:
        out += [f"Left out, because they are not in this system: {title}: {', '.join(r[k])}" for k, title in (("dropped_claims", "links to claims"), ("dropped_changes", "links to source changes")) if r[k]]
        out += [f"Not asked again, because the wiki had replaced their claims: {', '.join(r['ended_questions'])}"] if r["ended_questions"] else []
        out += [f"{r['schedules_changed']} dates for the next question are new"] if r["schedules_changed"] else []
    return "\n".join(out)


def _places_text(code: dict | None) -> list[str]:
    return [f"   {words(p['path'])}, lines {p['lines'][0]} to {p['lines'][1]}, commit {code['commit'][:12]}" for p in code["places"]] if code else []


def _code_text(r: dict) -> str:
    out = [f"{r['project']}, commit {r['commit'][:12]}{'' if r['newest'] else ' (NOT THE NEWEST)'}"]
    if "places" in r:
        now = {"same": "the newest commit has the same lines", "changed": "CHANGED in the newest commit", "gone": "NOT IN THE NEWEST COMMIT"}
        for p in r["places"]:
            out += [f"{words(p['path'])}: {now[p['now']]}", *lines(p["untrusted_text"])]
    elif "entries" in r:
        out += [words(x["path"] + ("/" if x["kind"] == "folder" else "")) + ("" if x["kind"] in ("file", "folder") else f" ({x['kind']}, not followed)") for x in r["entries"]]
    elif "found" in r:
        out += [f"{words(x['path'])}:{x['line']} {words(x['untrusted_text'])}" for x in r["found"]] + ([f"{r['count'] - len(r['found'])} more"] if r["count"] > len(r["found"]) else [] if r["found"] else ["Not found"])
    else:
        out += [words(r["path"]), *lines(r["untrusted_text"])] + ([f"[Continue with --lines {r['next']}-{r['total_lines']}]"] if r["next"] else [])
    return "\n".join(out)


def _learner_text(r: dict) -> str:
    if r["contract"] == "Question/1":
        return "\n".join([r["prompt"], *_places_text(r.get("code"))])
    if r["contract"] == "SessionState/1":
        return "\n".join([f"{r['session_id']}: {r['mode']}, {r['goal'] or 'no goal'}, started {r['started_at'][:10]}, {len(r['asked_item_ids'])} questions", *(line for x in r["competencies"] for line in _level_text(x)), f"Next: {r['next_focus']}"])
    if r["contract"] == "LearnerStatus/1":
        a = r.get("attempt")
        out = [f"{a['attempt_id']}: {a['outcome']}, {a['assistance'].replace('_', ' ')}{'' if a['assistance_basis'] == 'observed' else ' (not observed by brain)'}"] if a else []
        out += [f"   LESSON FIRST: {a['lesson_first']}"] if a and a["lesson_first"] else []
        out += [f"   CHANGE THE SKILL: {a['change_skill']}"] if a and a["change_skill"] else []
        return "\n".join(out + [line for x in r["competencies"] for line in _level_text(x)]) or "No skills yet"
    out = _level_text(r["status"]) if r["status"] else [f"{r['competency_id']} {r['statement']}", "   retired"]
    questions = {x["item_id"]: x for x in r["items"]}
    for x in r["items"]:
        out += [f"   question {x['item_id']} ({x['form']}{'' if x['validity'] == 'usable' else ', ' + x['validity']}): {x['prompt']}", *(f"   {line}" for line in _places_text(x.get("code")))]
    out += [f"   {x['at'][:10]} {x['attempt_id']} {x['final_outcome']}{', ' + x['error_kind'] if x['error_kind'] else ''}, {questions[x['item_id']]['form']}, {x['assistance'].replace('_', ' ')}: {' '.join(x['response'].split())[:200]}" for x in r["attempts"]]
    out += [f"   {x['at'][:10]} taught: {x['method']} ({x['reason']})" for x in r["taught"]]
    return "\n".join(out + [f"   {x['at'][:10]} level {x['level']}: {'; '.join(x['because'])}" for x in r["levels"]])


def _material_text(r: dict) -> str:
    out = []
    for x in r["files"]:
        out += [f"{x['path']}: {x['type'] or 'unknown type'}" + (f", {len(x['topics'])} topics" if x["topics"] else "") + (f", {x['planned_hours']:g} of {x['hours']:g} hours" if x["hours"] and x["planned_hours"] else "")
                + (f", {x['objectives']['in_topics']} of {x['objectives']['points']} official points" if x["objectives"] else "")]
        for t in x["topics"]:
            out += [f"   {words(t['title'])}", *(f"      {s['competency_id']} {s['statement'] or '(private)'}: {'not assessed' if s['level'] is None else 'level ' + str(s['level'])}, goal {s['goal']}, {s['questions']} questions" for s in t["skills"])]
            out += [f"      NO SOURCE: {words(g)}" for g in t["no_source"]]
    return "\n".join((out or ["No curriculum and no guide in learning/"]) + [f"{f['severity']}: {f['code']} {f['target']} {words(f['detail'])}" for f in r["findings"]])


def _exercises_text(r: dict) -> str:
    out = [f"{r['path']}: {len(r['questions'])} questions" if r["path"] else "No question fits. Nothing was written"] + ([f"{r['more']} more fit: use --limit"] if r["more"] else [])
    return "\n".join(out + [f"Kept back: {x['count']}, {x['text']}" for x in r["held_back"]] + [f"{f['severity']}: {f['code']} {f['detail']}" for f in r["findings"]] + ([r["note"]] if r["path"] else []))


def _search_text(r: dict) -> str:
    out = []
    for layer, title in (("wiki", "WIKI PAGES"), ("evidence", "SOURCES")):
        if layer in r:
            out.append(title if r[layer] else f"{title}: nothing found")
            for h in r[layer]:
                text = " ".join(h["untrusted_text"].split())
                out += [f"{h['rank']}. {'' if h['is_latest'] else '(older revision) '}{words(h['title'] + ' — ' + h['owner_id'] + '#' + h['locator'])}", f"   {words(text[:300] + ('…' if len(text) > 300 else ''))}"]
    if r["words_not_found"]:
        out.append(f"Not found anywhere: {', '.join(r['words_not_found'])}")
    if r["private_hidden"]:
        out.append(f"{r['private_hidden']} private sources also match. Add --private to see them.")
    return "\n".join(out + [f"{f['severity']}: {f['code']} {f['target']} — {f['detail']}" for f in r["findings"]])


def _claims_text(r: dict) -> str:
    out, later = [], sum(x["read"] == "later" for x in r["claims"]) if all(x["read"] and "history" not in x for x in r["claims"]) else 0  # only in the sorted list
    for x in r["claims"]:
        if x["read"] == "later" and later:
            out.append(f"READ LATER, {later}: only the words of the quote are gone, and a model says that the claim is still correct. In two tests, 2 of 29 such claims were affected.")
            later = 0
        out.append(f"{x['claim_id']} {x['state']}, {x['class']}{', RECHECK' if x['read'] == 'first' else ', RECHECK LATER' if x['read'] else ''}{', REMOVED BY HAND' if x['missing'] else ''}: {x['text'] or '(text unknown)'}")
        out.append(f"   {x['page']}:{x['line']}" if x["page"] else "   not in the wiki")
        if x["subject"]:
            out.append(f"   applies to {x['subject']} {x['applies'] or ''}".rstrip())
        if x["successor_id"]:
            out.append(f"   replaced by {x['successor_id']}")
        for e in x["evidence"]:
            now = {True: "the same words are in", False: "THESE WORDS ARE NOT IN", None: "cannot be compared with"}
            out.append(f"   {e['rev_id']}" + (f"; {now[e['in_newest']]} {e['newest_rev']}" if "newest_rev" in e else "") + ": " + words(f"\"{e['quote']}\""))
        for w in x["candidates"]:
            out += [f"   MAY BE AFFECTED by {w['to_rev']}: {words(reason)}" for reason in w["reasons"]]
            if "opinion" in w:
                out.append(f"   {w['opinion']['by']} says {w['opinion']['verdict']}: {words(w['opinion']['rationale'])}")
        out += [f"   {h['at'][:19]}Z {h['old_state'] or 'new'} -> {h['new_state']} ({h['run_id'] or h['by']})" for h in x.get("history", [])]
    if i := r.get("impact"):
        out += [f"   {len(i['opened'])} skills need a new check. See: brain learner recheck list" if i["opened"] else "   no skill needs a new check"] + ([f"   {len(i['questions'])} old questions are not used for the new rule"] if i["questions"] else [])
        out.append(f"   Pages and study files that use it: brain change effect {r['claims'][0]['claim_id']}")
    if r["to_compare"]:
        out.append(f"{r['to_compare']} claims were not compared with the newest sources yet. Ask your agent to compare them.")
    return "\n".join(out) or "No claims"


REVIEW = {"contradiction": "These statements contradict each other", "unsupported": "The source may not support this", "outdated_material": "This study text may be out of date", "duplicate": "The same idea in two places",
          "terminology": "Different words for one thing", "missing_link": "A link or an idea that is needed first is missing", "possible_duplicate": "Two sources have the same text. Both are kept", "fetch": "A page could not be read"}


def _review_pages_text(r: dict) -> str:
    out = [f"Not checked by meaning since their last change, domain {r['domain']}:"] if r["pages"] else ["No page changed since it was checked by meaning"]
    out += [f"   {p['path']} {words(p['title'])}{'' if p['read_before'] else ' (never checked)'}" for p in r["pages"]]
    out += [f"   and {r['left']} more"] if r["left"] else []
    out += [f"Other domains: {', '.join(f'{k} {n}' for k, n in r['other_domains'].items())}"] if r["other_domains"] else []
    return "\n".join(out + (["Ask your agent to check the wiki. brain calls no model."] if r["pages"] else []))


def _review_text(r: dict) -> str:
    out, state = [], {"open": "", "accepted": "TO CORRECT. ", "dismissed": "dismissed. ", "fixed": "closed, because its text changed. "}
    for x in r["findings"]:
        out.append(f"{x['finding_id']} {state[x['status']]}{REVIEW[x['rule']]}")
        out += [f"   {p['path']}" + (f":{p['line']} {words(p['quote'])}" if p["quote"] else "") for p in x["places"]]
        out += [f"   {s['doc_id']} {words(s['title'])}" if s["doc_id"] else "   (a private or unknown source)" for s in x["sources"]]
        out += [f"   {x['found_by']}: {words(x['explanation'])}"] if x["explanation"] else []
        out += [f"   What would settle it: {words(x['settle'])}"] if x["settle"] else []
        out += [f"   you said: {x['decision']['reason']}"] if x["decision"] and x["decision"]["reason"] else []
    k = r["claims"]
    if k["decide"] or k["later"]:
        out.append(f"{k['decide']} claims wait because a source changed, and {k['later']} more for a short look. See: brain claim list --recheck")
    if not_read := r["not_read"]:
        out = (out or ["No finding waits for you. This does not say that the pages are correct."]) + [f"{not_read} {'page' if not_read == 1 else 'pages'} could not be read. This needs no decision. See: brain review list --all"]
    return "\n".join(out or ["No finding waits for you. This does not say that the pages are correct."])


def _digest_text(r: dict) -> str:
    out = [f"{r['from'][:10]} to {r['until'][:10]}", ""]
    for name, title in (("now", "NOW"), ("before_upgrade", "BEFORE YOU UPGRADE"), ("when_relevant", "WHEN YOU HAVE TIME")):
        if name == "now" or r[name]:
            out.append(f"{title}: {len(r[name]) or 'nothing'}")
        for x in r[name]:
            out.append(f"   {'LEARN THE NEW RULE' if x['kind'] == 'recheck' else 'DECIDE'}: {x['text']}{' [' + ', '.join(x['projects']) + ']' if x['projects'] else ''}")
            out.append(f"      {x['why']}{'. Skills that need it: ' + ', '.join(x['skills']) if x['skills'] else ''}. See: {x['command']}")
    many = lambda n, one, more="": f"{n} {one if n == 1 else more or one + 's'}"
    names = {"refresh": ("source to check, so this digest can miss changes", "sources to check, so this digest can miss changes"), "compare": ("claim to compare with a new text: ask your agent", "claims to compare with a new text: ask your agent"), "review": ("finding for your decision", "findings for your decision"),
             "short_look": ("claim for a short look: only the words of a quote are gone", "claims for a short look: only the words of a quote are gone"), "learn": ("question or check is due", "questions or checks are due")}
    out += [""] * bool(r["work"]) + [f"{many(x['count'], *names[x['what']])}. See: {x['command']}" for x in r["work"]]
    out += ["", f"CHANGED: {len(r['changed']) or 'no source'}"]
    for x in r["changed"]:
        effect = f"{many(len(x['claims']), 'claim waits', 'claims wait')} for you" if x["claims"] else f"{many(x['to_compare'], 'claim')} not compared yet" if x["to_compare"] else "no open effect on your claims"
        out.append(f"   {x['doc_id']} {'(private)' if x['private'] else words(x['title'])}: {many(x['sections'], 'section')}, {effect}{'. MOST OF THE OLD TEXT IS GONE' if x['review_page'] else ''}")
    k, d = r["checked"], r["decided"]
    out += [f"You decided: {d['affected']} affected, {d['unaffected']} not affected, {d['uncertain']} uncertain"] if any(d.values()) else []
    out += ["", f"CHECKED: {k['in_period']} of {k['scheduled']} sources with a schedule{', ' + str(k['late']) + ' late' if k['late'] else ''}. {k['no_schedule']} web pages have no schedule. {k['claims_monitored']} of {k['claims']} claims are monitored."]
    return "\n".join(out + (["\"Nothing\" means that no checked source shows a change. It does not mean that nothing changed. See: brain schedule coverage"] if k["claims_monitored"] < k["claims"] or not k["scheduled"] else []))


def _effect_text(r: dict) -> str:
    out, how = [], {"claim": "CORRECT the claim", "link": "CHECK this line, it names the claim", "page": "maybe: this study file links the page"}
    states = {"in_use": "IN USE, check it", "old_versions": "only for old versions", "obsolete": "not used any more"}
    for x in r["claims"]:
        out.append(f"{x['claim_id']} {x['state']}: {x['text'] or '(its text is gone)'}" + (f" -> {x['successor_id']}" if x["successor_id"] else ""))
        out += [f"   {p['path']}:{p['line']} {how[p['how']]}" for p in x["places"]]
        out += [f"   question {q['item_id']}: {states[q['state']]}{'' if q['names_the_claim'] else '. It names no claim, but its skill needs this one'}" for q in x["questions"]]
        out += [f"   skill {s['competency_id']} {s['statement']}: {'needs a new check' if s['currency'] == 'needs_recheck' else 'no open check'}" for s in x["skills"]]
        if not (x["places"] or x["questions"] or x["skills"]):
            out.append("   nothing else uses it")
    return "\n".join(out) or "No affected claim leaves work"


def _changes_text(changes: list[dict]) -> list[str]:
    out = []
    for x in changes:
        out.append(f"{x['from_rev']} -> {x['to_rev']} {'(private)' if x['private'] else words(x['title'])}")
        if x.get("now_at"):
            out.append(f"   the page is now at {words(x['now_at'])}")
        if x["review_page"]:
            out.append("   MOST OF THE OLD TEXT IS GONE. Look at the page first: it can be a rewrite, or an error page.")
        out += [f"   {s['tier']}: {words(s['section']) if s['section'] else 'the order of the sections'}" for s in x["sections"]]
        if x["recheck"]:
            out.append(f"   RECHECK CLAIMS: {', '.join(x['recheck'])}")
        if x["to_compare"]:
            out.append(f"   {x['to_compare']} claims were not compared with this yet. Ask your agent to compare them.")
    return out


def _same_text(r: dict) -> list[str]:
    """brain never merges sources because of their text. The user decides what equal text means."""
    out = [f"SAME TEXT: {x['doc_id']} has the same text. Both are kept, because equal text does not prove one source.{' ' + words(x['url']) if x['url'] else ''}" for x in r.get("same_text_as", [])]
    pairs = r.get("same_text", [])
    out += [f"SAME TEXT: {x['doc_id']} and {x['same_as']}. Both are kept." for x in pairs[:10]]
    return out + ([f"SAME TEXT: {len(pairs) - 10} more. See them with --json."] if len(pairs) > 10 else [])


LIMIT_NAMES = {"depth": "--depth", "max_pages": "--max-pages", "max_mb": "--max-mb", "addresses": "more than 10,000 addresses"}
LEFT_OUT = {"depth": "too many links from the first page", "max_pages": "over the limit of pages", "max_mb": "over the limit of size", "robots": "robots.txt does not permit it", "removed": "you removed it with brain forget",
            "nofollow": "the site asks programs not to follow the link", "query": "a question mark in the address (add --queries)", "file_type": "a file type that brain cannot read", "outside": "outside the site and path"}


def _crawl_text(r: dict) -> str:
    s, n, out, section = r["scope"], r["counts"], [], None
    for x in r["pages"]:
        if x["section"] != section:
            section = x["section"]
            out.append(f"## {words(section)}")
        out.append(f"{x['position']}. {x['status'].replace('_', ' ')}: {words(' — '.join(v for v in (x['label'] or x['title'], x['url']) if v)) if x['url'] else '(private)'}")
        out += [f"   {words(x['reason'])}"] if "reason" in x else []
        out += [f"   the address leads to {words(x['leads_to'])}"] if "leads_to" in x else []
    out += [f"LEFT OUT, {LEFT_OUT[why]}: {count}" for why, count in r["excluded_by_reason"].items()]
    near = [x for x in r["excluded"] if x["reason"] != "outside" and x["url"]]
    out += [f"   {x['reason']} {words(x['url'])}" for x in near[:20]] + (["   See all with --json"] if len(near) > 20 or "outside" in r["excluded_by_reason"] else [])
    out.append(f"Limits: depth {s['depth']}, {s['max_pages']} pages, {s['max_mb']} MB. " + ("REACHED: " + ", ".join(LIMIT_NAMES[k] for k in r["reached"]) if r["reached"] else "None was reached."))
    out.append(", ".join(f"{v} {k.replace('_', ' ')}" for k, v in n.items()))
    if r["dry_run"]:
        out.append("Nothing was stored." + ("" if r["stopped_by"] == "done" else f" THE LIST IS NOT COMPLETE (stopped: {r['stopped_by']})."))
    elif n["waiting"]:
        out.append("Download with: brain work. Each page can add more pages.")
    return "\n".join(out)


def _refresh_text(r: dict) -> str:
    out = _changes_text(r["changed"]) + [f"NOT CHECKED, {x['status']}: {x['reason']} {words(x['url'])}" for x in r["not_checked"]]
    out.append(f"{r['checked']} checked: {len(r['changed'])} changed, {r['cosmetic']} with only spacing or marks changed, {r['unchanged']} unchanged. {len(r['not_checked'])} not checked." + (f" {r['left']} left (stopped: {r['stopped_by']})." if r["left"] else ""))
    names = {"checked_recently": "checked in the last hours", "not_from_the_web": "not fetched from the web", "not_cited": "not cited in the wiki (add --all)",
             "not_due": "not due yet", "no_schedule": "without a schedule"}
    if any(r["skipped"].values()):
        out.append("Skipped: " + ", ".join(f"{n} {names[k]}" for k, n in r["skipped"].items() if n))
    out += _same_text(r)
    if r["changed"]:
        out.append("See the text with: brain change show <new revision>")
    return "\n".join(out)


def _schedule_text(r: dict) -> str:
    names, out = {"overdue": "OVERDUE", "due": "due", "waiting": "next check", "no_schedule": "no schedule"}, []
    for x in r["sources"]:
        when = f" since {x['due_at'][:10]}" if x["status"] in ("due", "overdue") and x["due_at"] else f" {x['due_at'][:10]}" if x["due_at"] else ""
        out.append(f"{names[x['status']]}{when}: {x['policy']}, last checked {(x['last_checked_at'] or 'never')[:10]}, {len(x['claims'])} claims, {x['doc_id']} {words(x['title']) if x['title'] else '(private)'}")
    waiting = sum(x["status"] in ("due", "overdue") for x in r["sources"])
    out = out or ["No such source. Choose one with: brain schedule set weekly <source>"]
    if waiting:
        out.append(f"{waiting} to check now. Start it with: brain refresh --due")
    if r["next_due_at"]:
        out.append(f"After that: {r['next_due_at'][:10]}")
    k, why = r["claims"], {"no_schedule": "no source has a schedule", "overdue": "the check of its source is too old", "no_web_source": "no source that brain can fetch"}
    out.append(f"{k['monitored']} of {k['tracked']} tracked claims are monitored")
    return "\n".join(out + [f"   NOT MONITORED {x['claim_id']}: {why[x['why']]}{' (' + ', '.join(x['sources']) + ')' if x['sources'] else ''}" for x in k["not_monitored"]])


def _coverage_text(r: dict) -> str:
    out, k = [], r["claims"]
    why = {"no_source": "no stored source is about it", "no_schedule": "its sources have no schedule", "overdue": "the check of its source is too old", "no_web_source": "no source that brain can fetch"}
    if r["packages"] or r["scan_again"] or r["not_clear"]:
        out.append(f"{sum(x['watched'] for x in r['packages'])} of {len(r['packages'])} packages that your projects name are watched")
        for x in r["packages"]:
            text = f"last checked {x['last_checked_at'][:10]}" + ("" if x["changelog"] else ", NO CHANGELOG: a removal can be missing") if x["watched"] else why[x["why"]]
            out.append(f"   {'watched' if x['watched'] else 'NOT WATCHED'} {x['package']} ({', '.join(x['projects'])}): {text}")
        out += [f"   {r['other_packages']} more packages come with these. They are not in this list."] if r["other_packages"] else []
        out += [f"   {name} is not in these numbers. Read it again with: brain project scan" for name in r["scan_again"]]
        out += [f"   {name} is not in these numbers: its lock file does not say which packages it names itself" for name in r["not_clear"]]
    if r["skills"]:
        out.append(f"{sum(x['watched'] for x in r['skills'])} of {len(r['skills'])} skills are watched")
        out += [f"   NOT WATCHED {x['competency_id']} {x['statement']}: {'it names no claim that it requires' if x['why'] == 'no_claims' else str(len(x['claims'])) + ' of its claims are not monitored'}" for x in r["skills"] if not x["watched"]]
    out.append(f"{k['monitored']} of {k['tracked']} tracked claims are monitored" + (". See: brain schedule list" if k["not_monitored"] else ""))
    for x in r["suggest"]:
        parts = [f"{len(x['claims'])} claims"] * bool(x["claims"]) + x["packages"]
        out.append(f"A SCHEDULE WOULD HELP {', '.join(parts)}: brain schedule set weekly {x['doc_id']} {words(x['title']) if x['title'] else '(private)'}")
    return "\n".join(out)


def _change_text(r: dict) -> str:
    out = _changes_text(r["changes"]) or ["No changes"]
    for x in r.get("applicability", []):
        if x["projects"]:
            out += [f"YOUR PROJECTS, {x['package'] or 'package not known'} {x['version'] or 'version not known'}: {words(', '.join(x['sections']))}", *_projects_text(x["projects"])]
    for t in r.get("texts", []):
        out += ["", f"## {t['tier']}: {words(t['section'])}"]
        for sign, side in (("- ", "untrusted_old"), ("+ ", "untrusted_new")):
            out += lines("\n".join(x for x in t[side].splitlines() if x.strip()), sign)
        out += ["[cut]"] if t["cut"] else []
    return "\n".join(out)


TRIAGE = {"site": "below an address in queue_sites", "words": "its title has a word in queue_words", "wiki": "a wiki page names its address", "links": "other sources link to it", "limit": "over the limit",
          "index_site": "below an address in index_sites", "short_post": "a short post without a link", "no_rule": "no rule selects it"}


def _triage_text(r: dict) -> str:
    line = lambda x: f"   {x['doc_id'] or '(private)'} {'(private)' if x['title'] is None else words(x['title'])}: {str(x['links']) + ' ' if x['why'] == 'links' else ''}{TRIAGE[x['why']]}"
    out = [f"SELECTED FOR THE WIKI by the rules: {len(r['selected'])}, at most {r['rules']['limit']}", *(line(x) + (" (NEW)" if x["changed"] else "") for x in r["selected"])]
    out += [f"NOT SELECTED ANY MORE: {len(r['taken_out'])}", *map(line, r["taken_out"])] if r["taken_out"] else []
    out += [f"Only in the search: {n}, {TRIAGE[why]}" for why, n in r["indexed_by_reason"].items()] + [line(x) for x in r.get("others", [])]
    k = r["not_touched"]
    out.append(f"Not touched: {k['asked']} that you asked for or that changed, {k['chosen']} that you chose with `brain triage set`, {k['synthesized']} in the wiki already")
    return "\n".join(out + ["Nothing was changed." if r["dry_run"] else "Nothing goes into the wiki by itself: ask your agent for the sources that you want."])


def _dashboards_text(r: dict) -> str:
    out = []
    for x in r["pages"]:
        out += [x["path"], *(f"   {i['text']} See: {i['command']}" for i in x["attention"])]
    return "\n".join(out + [f"{f['severity']}: {f['code']} {f['target']} — {f['detail']}" for f in r["findings"]])


def _task_text(r: dict) -> str:
    if not r["task"]:
        return "Nothing to compare" + (f". Hidden, because private or not on this computer: {', '.join(r['hidden'])}" if r["hidden"] else "")
    sections = sum(len(x["sections"]) for x in r["changes"])
    return f"{r['about']}: {len(r['claims'])} claims, {sections} changed sections in {len(r['changes'])} sources. An agent reads the task with --json." + (f"\nAlso waiting: {', '.join(r['other'])}" if r["other"] else "")


def _text(result: dict) -> str:
    if result.get("contract") == "ComparisonTask/1":
        return _task_text(result)
    if result.get("contract") in ("LearnerStatus/1", "CompetencyHistory/1", "Question/1", "SessionState/1"):
        return _learner_text(result)
    if result.get("contract") == "ItemView/1":
        return "\n".join([result["prompt"], *(f"   {x['id']}: {x['text']}" for x in result["criteria"]), *(["   brain compares the answer with a key"] if result["graded_by"] == "key" else [])])
    if result.get("contract") == "MaterialCheck/1":
        return _material_text(result)
    if result.get("contract") == "ExerciseSet/1":
        return _exercises_text(result)
    if result.get("contract") == "CodeView/1":
        return _code_text(result)
    if result.get("contract") == "DueList/1":
        return _due_text(result)
    if result.get("contract") == "SessionPlan/1":
        return _plan_text(result)
    if result.get("contract") == "MisconceptionList/1":
        return _ideas_text(result)
    if result.get("contract") in ("LearnerExportResult/1", "LearnerImportResult/1"):
        return _exchange_text(result)
    if result.get("contract") == "RecheckList/1":
        return _recheck_text(result)
    if result.get("contract") == "RefreshResult/1":
        return _refresh_text(result)
    if result.get("contract") == "CrawlResult/1":
        return _crawl_text(result)
    if result.get("contract") == "CrawlList/1":
        return "\n".join(f"{x['crawl_id']} {x['connector']} {x['seed'] or '(first page not shown)'}: " + ", ".join(f"{v} {k}" for k, v in x["counts"].items()) for x in result["crawls"]) or "No crawls. Start with: brain crawl <address> --dry-run"
    if result.get("contract") == "ReviewPages/1":
        return _review_pages_text(result)
    if result.get("contract") == "ReviewStored/1":
        again = f"\n{len(result['read_again'])} pages changed while they were read: {', '.join(result['read_again'])}" if result["read_again"] else ""
        return f"{len(result['added'])} new findings, {len(result['known'])} known, {result['read']} pages read{again}\nSee: brain review list"
    if result.get("contract") == "Digest/1":
        return _digest_text(result)
    if result.get("contract") == "ReviewList/1":
        return _review_text(result)
    if result.get("contract") in ("TrialView/1", "TrialResult/1", "BlindTask/1", "BlindResult/1"):
        return _trial_text(result)
    if result.get("contract") == "EffectReport/1":
        return _effect_text(result)
    if result.get("contract") == "CoverageReport/1":
        return _coverage_text(result)
    if result.get("contract") == "ScheduleList/1":
        return _schedule_text(result)
    if result.get("contract") == "ChangeList/1":
        return _change_text(result)
    if result.get("contract") == "ClaimList/1":
        return _claims_text(result)
    if result.get("contract") == "SearchResult/1":
        return _search_text(result)
    if result.get("contract") == "ForgetResult/1":
        from .currency.forget import text
        return text(result)
    if result.get("contract") == "MergeResult/1":
        from .wiki.proposal import text
        return text(result)
    if result.get("contract") == "ProposalList/1":
        return "\n".join(f"{x['run_id']} {x['state'].upper()} since {x['started_at'][:16]}, about {x['cost_usd']:.2f} US dollars: {words(x['title']) if x['title'] else x['op']}" for x in result["proposals"]) or "No proposals"
    if result.get("contract") == "ProjectList/1":
        return _project_text(result)
    if result.get("contract") == "TriageResult/1":
        return _triage_text(result)
    if result.get("contract") == "DashboardResult/1":
        return _dashboards_text(result)
    if result.get("contract") == "ReadResult/1":
        more = ["", f"[Continue with --from {result['next']}; {result['chars']} characters in total]"] if result["next"] else []
        return "\n".join([f"{result['id']} {words(result['title'])}", "", *lines(result["untrusted_text"]), *more])
    if result.get("contract") == "RecheckResult/1":
        return "\n".join([f"{result['checked']} pages checked, {len(result['set_aside'])} taken out of the search", *(f"   {x['doc_id']}: {x['reason']} {words(x['url'])}" for x in result["set_aside"])])
    marked = result.get("untrusted_fields", [])
    show = lambda k, v: (words if k in marked else str)(", ".join(v) if isinstance(v, list) else v)
    out = [f"{k}: {show(k, v)}" for k, v in result.items() if k not in ("findings", "questions", "claims", "same_text_as", "same_text", "untrusted_fields") and v not in (None, []) and not (k == "newest_rev" and v == result["rev_id"])]
    out += _same_text(result)
    out += [f"claims {k}: {', '.join(v)}" for k, v in result.get("claims", {}).items()]
    out += [f"ASK THE USER: {q['detail']}" if q["about"] == "limit" else f"ASK THE USER: {q['file']} has new words of a private source: {words(q['text'])}" if q["about"] == "private_text" else f"ASK THE USER: {q['file']}:{q['line']} loses this line: {q['text']}" for q in result.get("questions", [])]
    return "\n".join(out + [f"{f['severity']}: {f['code']} {f['target']} — {show('detail', f['detail'])}" for f in result.get("findings", [])])


def main() -> None:
    argv = sys.argv[1:]
    as_json = "--json" in argv
    try:
        result, code = _run(_parser().parse_args(argv))
        result = label(result)
        print(json.dumps(result, ensure_ascii=False) if as_json else explain(_text(result)))
    except BrainError as e:
        code = e.exit_code
        if as_json:
            print(json.dumps(e.as_dict(), ensure_ascii=False))
        else:
            print(explain(f"{e.code}: {e.message}" + (f"\n{words(e.hint) if e.untrusted_hint else e.hint}" if e.hint else "")), file=sys.stderr)
    except OSError as e:
        code = 3
        err = BrainError("FILE_SYSTEM", str(e), exit_code=3)
        print(json.dumps(err.as_dict()) if as_json else f"{err.code}: {err.message}", file=sys.stdout if as_json else sys.stderr)
    sys.exit(code)
