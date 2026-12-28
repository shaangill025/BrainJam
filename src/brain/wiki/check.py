"""`brain wiki check`: the rules of SCHEMA.md that code can test. It reads and never changes a file. A clean result means that no rule is
broken and that each quote is in its source. It does not mean that a statement is correct."""
import re
import subprocess
from collections import defaultdict
from pathlib import Path

from ..core import forgotten
from ..core.config import Config
from ..core.errors import BrainError
from ..core.git import git, git_bytes
from ..core.markdown import CODE_SPAN, fences
from ..core.quotes import Source, check_length
from ..core.revisions import parse_text, sha
from .index import ENTRIES, MAIN, is_index, large

FOLDERS = {"topic": "topics", "concept": "concepts", "entity": "entities", "comparison": "comparisons", "project": "projects", "question": "questions"}
REQUIRED = ("id", "type", "title", "summary", "domain", "status", "updated")
STATUS = {"draft", "active", "disputed", "archived"}
LEARNER_KEYS = {"mastery", "mastery_level", "level", "next_review", "due", "stability", "difficulty", "retention", "triage", "processing_status"}
CLASSES = {"sourced", "synthesis", "derivation", "judgment", "hypothesis", "observation", "experiment"}
WIKILINK = re.compile(r"\[\[([^\]\|#\n]*)(#[^\]\|\n]*)?(?:\|[^\]\n]*)?\]\]")
FOOTNOTE = re.compile(r"\[\^([^\]\s]+)\](?!:)")
NOTE = re.compile(r"^\[\^([^\]\s]+)\]:\s*(.*)$")
CITATION = re.compile(r"\[\[([^\]\|#]+)(?:#[^\]\|]*)?(?:\|[^\]]*)?\]\]\s*[—–-]+\s*[\"“](.+)[\"”]\.?", re.S)
ITEM = re.compile(r"(\s*)(?:[-*+]|\d+[.)])\s")
SECRET = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{36}|\bgithub_pat_\w{50}|\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{32}|\bxox[abprs]-[A-Za-z0-9-]{20}|\bAIza[\w-]{35}")


class Disk:
    """The files as they are now."""

    def __init__(self, vault: Path):
        self.vault = vault
        self.names = [p.relative_to(vault).as_posix() for d in ("raw", "wiki", "notes", "learning", "personal") for p in sorted((vault / d).rglob("*")) if p.is_file()]
        self.names += [p.name for p in vault.glob("*.md")]

    def read(self, name: str) -> bytes:
        return (self.vault / name).read_bytes()


class Staged:
    """The files as the next commit will have them. This can differ from the files on disk."""

    def __init__(self, vault: Path, before: str | None = None):
        self.vault, self.links, self.names = vault, [], []
        for line in git(vault, "ls-files", "-s", "-z", index=True).split("\0"):
            if line:
                mode, name = line.split(" ", 1)[0], line.split("\t", 1)[1]
                (self.links if mode == "120000" else self.names).append(name)
        self.before = before or git(vault, "rev-parse", "--verify", "--quiet", "HEAD", check=False)
        rows = git(vault, "diff", "--cached", "--name-status", "--no-renames", "-z", self.before or "4b825dc642cb6eb9a060e54bf8d69288fbee4904", index=True).split("\0")
        self.changes = dict(zip(rows[1::2], rows[0::2]))
        self.cache = {}
        wanted = [n for n in self.names if n.startswith("wiki/") and n.endswith(".md")]
        if wanted:  # one Git process for all pages
            out, at = git_bytes(vault, "cat-file", "--batch", data="".join(f":{n}\n" for n in wanted).encode()), 0
            for n in wanted:
                end = out.index(b"\n", at)
                size = int(out[at:end].split()[-1])
                self.cache[n] = out[end + 1:end + 1 + size]
                at = end + size + 2

    def read(self, name: str) -> bytes:
        if name not in self.cache:
            self.cache[name] = git_bytes(self.vault, "cat-file", "blob", f":{name}")
        return self.cache[name]


def check(cfg: Config, staged: bool = False, vault: Path | None = None, claims: list | None = None, pages: dict | None = None, quoted: set | None = None, before: str | None = None) -> tuple[dict, int]:
    """A list in `claims` receives the tracked claims of the pages, a dictionary in `pages` their properties, and a set in `quoted` the revisions with a proved quote.
    `before` is the commit to compare the staged files with; default: the last one."""
    known, vault = vault, vault or cfg.vault
    if staged and not known:  # the hook can run in a clone or another worktree
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
        vault = Path(top) if top and (Path(top) / "SCHEMA.md").exists() else vault
    if not (vault / "SCHEMA.md").exists():
        raise BrainError("VAULT_MISSING", f"No SCHEMA.md in {vault}", exit_code=2)
    files = Staged(vault, before) if staged else Disk(vault)
    c = _Check(cfg, files)
    c.run()
    if claims is not None:
        claims += c.claims
    if pages is not None:
        pages |= {name: c.properties.get(name, {}) for name in c.pages}
    if quoted is not None:
        quoted |= c.quoted
    findings = c.findings
    if staged:
        c.changes(files)
        gone = {Path(n).stem.lower() for n, how in files.changes.items() if how == "D"}
        findings = [f for f in c.findings if f["target"].split(":")[0] in files.changes or f.get("link", "") in gone and gone]
    findings = [{k: v for k, v in f.items() if k != "link"} for f in sorted(findings, key=lambda f: ("error warn info".split().index(f["severity"]), f["target"]))]
    bad = any(f["severity"] == "error" for f in findings)
    return {"contract": "CheckResult/1", "ok": not bad, "pages": len(c.pages), "quotes_verified": c.verified, "findings": findings}, 2 if bad else 0


def read_claims(cfg: Config, quotes: bool) -> list[dict]:
    """The tracked claims of the pages in the current Git index. Without `quotes`, no source is read and no quote counts as proved."""
    c = _Check(cfg, Staged(cfg.vault), quotes)
    for name in c.pages:
        if (text := c.text(name)) is not None:
            c._page(name, text, [])
    return c.claims


def study_files(cfg: Config, names: list[str], guides: set[str]) -> tuple[list[dict], dict[str, str]]:
    """For `brain learner material check`: secrets and links of files in learning/, and for each guide also its quotes and the statements that have neither a source nor
    the mark `(no source)`. Returns the findings, and the file behind each link name."""
    c = _Check(cfg, Disk(cfg.vault))
    for name in names:
        if (text := c.text(name)) is None:
            continue
        if m := SECRET.search(text):
            c.add("error", "SECRET", name, "This looks like a key or token. Remove it and replace the key.", text[:m.start()].count("\n") + 1)
        lines = [(i, "" if code else CODE_SPAN.sub("", line)) for i, (line, code) in enumerate(fences(text), 1)]
        notes = c._notes([(i, "" if code else line) for i, (line, code) in enumerate(fences(text), 1)]) if name in guides else {}
        for line, note in notes.values():
            c._citation(name, line, note)
        inside, used = {i for line, note in notes.values() for i in range(line, line + note.count("\n") + 1)}, set()
        for i, line in lines:
            if i not in inside:
                c._links(name, i, line)
                used |= {(i, k) for k in FOOTNOTE.findall(line)} if name in guides else set()
        for i, key in sorted(used):
            if key not in notes:
                c.add("error", "FOOTNOTE_MISSING", name, f"[^{key[:40]}] has no text", i)
        for i, statement in without_source(text) if name in guides else []:
            if "(no source)" not in statement:
                c.add("error", "NO_SOURCE", name, "Give this statement a footnote with a quote, or write (no source) in it", i)
    return [{k: v for k, v in f.items() if k != "link"} | ({"detail": "learning/ must not refer to personal/"} if f["code"] == "LINK_PERSONAL" else {}) for f in c.findings], c.names


def claim_text(line: str) -> str:
    """The statement alone: no list mark, footnotes, properties or block ID."""
    return " ".join(re.sub(r"\[\^[^\]\s]+\]|\[\w+::[^\]]*\]|\^clm-\S*\s*$|^\s*(?:[-*+]|\d+\.)\s+", " ", line).split())


def without_source(page: str) -> list[tuple[int, str]]:
    """The paragraphs, list items and tables of a page that have no footnote, no class and no decision: (first line number, the text).

    Not reported: headings, questions, a sentence that only introduces a list, text shorter than a quote must be, and a list or table whose
    introduction or parent item has a source. This looks at the form only. It cannot know if a sentence needs a source."""
    head = re.match(r"---\n.*?\n---\n", page, re.S)
    lines = [(i, "" if code else line) for i, (line, code) in enumerate(fences(page[head.end():] if head else page), head.group(0).count("\n") + 1 if head else 1)]
    notes = {i for line, note in _Check._notes(lines).values() for i in range(line, line + note.count("\n") + 1)}
    blocks, kind = [], None
    for i, line in lines:
        if i in notes:
            continue
        text, item = line.strip(), ITEM.match(line)
        if not text or re.match(r"#{1,6}\s|<!--|([-*_])(\s*\1){2,}$", text):
            kind = None if not text else "end"
            if kind:
                blocks.append((i, "end", 0, []))
            continue
        if not item and kind is None and line[:1].isspace() and blocks and blocks[-1][1] == "item":  # one more paragraph of the same item
            item = re.match(r"(\s*)", line)
        now = "item" if item else "table" if text.startswith("|") else kind if kind == "item" else "text"
        if item or now != kind:
            blocks.append((i, now, len(item[1].expandtabs(4)) if item else 0, []))
        blocks[-1][3].append(text)
        kind = now
    out, led, parents = [], False, []
    for i, kind, indent, texts in blocks:
        whole = CODE_SPAN.sub("`x`", " ".join(texts))
        proved = bool(FOOTNOTE.search(whole) or "[class::" in whole or "[decision::" in whole)  # a decision is not a statement about the world
        plain = FOOTNOTE.sub("", whole).rstrip("*_ ")
        if kind == "item":
            parents = [(n, ok) for n, ok in parents if n < indent]
            proved = proved or led or any(ok for _, ok in parents)
            parents.append((indent, proved))
        else:
            proved, parents = proved or kind == "table" and led, []
            led = kind == "text" and proved and plain.endswith(":")
        size = len(re.sub(r"[\s|:-]+", " ", WIKILINK.sub("", FOOTNOTE.sub("", " ".join(texts)))).strip())
        if not proved and size >= 25 and not plain.endswith((":", "?")):
            out.append((i, " ".join(" ".join(texts).split())))
    return out


class _Check:
    def __init__(self, cfg: Config, files, quotes: bool = True):
        self.cfg, self.files, self.findings, self.verified, self.quotes, self.claims = cfg, files, [], 0, quotes, []
        self.quoted = set()
        self.names = {}
        for n in sorted(files.names, key=is_index):  # a page wins over the index file of a domain with the same name
            p = Path(n)
            for key in (p.stem if p.suffix == ".md" else p.name, n.removesuffix(".md")):
                self.names.setdefault(key.lower(), n)
        self.pages = [n for n in files.names if re.fullmatch(r"wiki/(?!index/|log/)[^/]+/.+\.md", n)]
        self.raw = {Path(n).stem: n for n in files.names if re.fullmatch(r"raw/[a-z]+/.+\.md", n)}
        self.removed = forgotten.from_file(cfg.state)
        self.newest = {}
        for rev in self.raw:
            doc, _, seq = rev.rpartition(".r")
            if seq.isdigit():
                self.newest[doc] = max(self.newest.get(doc, 0), int(seq))
        self.sources, self.ids, self.linked, self.properties, self.open = {}, {}, defaultdict(set), {}, {}

    def add(self, severity: str, code: str, target: str, detail: str, line: int | None = None, link: str = ""):
        self.findings.append({"severity": severity, "code": code, "target": f"{target}:{line}" if line else target, "detail": detail, "link": link})

    def text(self, name: str) -> str | None:
        try:
            return self.files.read(name).decode().replace("\r\n", "\n")
        except UnicodeDecodeError:
            self.add("error", "NOT_TEXT", name, "The file is not UTF-8 text")

    def run(self) -> None:
        texts = {n: t for n in self.pages if (t := self.text(n)) is not None}
        superseded = []
        for name, text in texts.items():
            self._page(name, text, superseded)
        newer = {old: new for _, _, old, new in superseded}
        for name, line, claim, by in superseded:
            if claim not in self.ids:
                self.add("error", "CLAIM_UNKNOWN", name, f"{claim} does not exist", line)
            seen = {claim}
            while by in newer and by not in seen:
                seen.add(by)
                by = newer[by]
            if by == claim:
                self.add("error", "CLAIM_LOOP", name, f"{claim} replaces itself, directly or through other claims", line)
        self._index(texts)
        if not isinstance(self.files, Staged):
            for rev in self.raw:
                self._source(rev)
            rows = git_bytes(self.files.vault, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames", "--", "wiki", check=False).decode(errors="surrogateescape").split("\0")
            self._statements([r[3:] for r in rows if r], "HEAD")
            for name in texts:
                if not self.linked[name]:
                    self.add("warn", "PAGE_ORPHAN", name, "No other page links here")

    # ---- one page

    def _page(self, name: str, text: str, superseded: list) -> None:
        head = re.match(r"---\n(.*?)\n---\n", text, re.S)
        self._frontmatter(name, head.group(1) if head else None)
        page_id = next(iter(re.findall(r"(?m)^id:[ \t]*[\"']?(pg-[a-z2-7]{8})\b", head.group(1) if head else "")), name)
        first = head.group(0).count("\n") + 1 if head else 1
        lines = [(i, "" if code else line) for i, (line, code) in enumerate(fences(text[head.end():] if head else text), first)]
        if len(lines) > 300:
            self.add("warn", "PAGE_LONG", name, f"{len(lines)} lines. Split it if it covers more than one thing.")
        if m := SECRET.search(text):
            self.add("error", "SECRET", name, "This looks like a key or token. Remove it and replace the key.", text[:m.start()].count("\n") + 1)
        if head:
            self._links(name, 1, head.group(1))
        notes = self._notes(lines)
        good, used, claims = {}, set(), 0
        for key, (line, note) in notes.items():
            good[key] = self._citation(name, line, note)
        inside = {i for line, note in notes.values() for i in range(line, line + note.count("\n") + 1)}
        for i, line in lines:
            if i in inside:
                continue
            bare = CODE_SPAN.sub("", line)
            self._links(name, i, bare)
            marks = FOOTNOTE.findall(bare)
            used.update(marks)
            for key in marks:
                if key not in notes:
                    self.add("error", "FOOTNOTE_MISSING", name, f"[^{key}] has no text", i)
            claims += self._claim(name, i, line, bare, [good[k] for k in marks if good.get(k)], superseded, page_id)
        self.open[name] = without_source(text)
        for key in notes.keys() - used:
            self.add("warn", "FOOTNOTE_UNUSED", name, f"[^{key}] is not used", notes[key][0])
        if claims > 5:
            self.add("warn", "CLAIMS_MANY", name, f"{claims} tracked claims; the limit is 5")

    def _statements(self, changed: list[str], before: str) -> None:
        """Statements without a source: a warning if they are new, changed or lost their source since the commit `before`, else only information. A text that only moved is not new."""
        old = [git_bytes(self.files.vault, "cat-file", "blob", f"{before}:{n}", check=False).decode(errors="replace").replace("\r\n", "\n") for n in changed if before and n.startswith("wiki/") and n.endswith(".md")]
        known = {statement for page in old for _, statement in without_source(page)}
        for name, found in self.open.items():
            new = [x for x in found if name in changed and x[1] not in known]
            self._no_source("warn", name, new)
            self._no_source("info", name, [x for x in found if x not in new])

    def _no_source(self, severity: str, name: str, found: list) -> None:
        """One finding for each page, so that a long page does not hide the others."""
        if found:
            numbers = ", ".join(str(i) for i, _ in found[:12]) + (f" and {len(found) - 12} more" if len(found) > 12 else "")
            self.add(severity, "NO_SOURCE", name, f"{len(found)} {'new or changed ' if severity == 'warn' else ''}{'statement has' if len(found) == 1 else 'statements have'} no source, at line {numbers}. "
                     "Add a footnote with a quote, or tell the user that no source supports it.", found[0][0])

    def _frontmatter(self, name: str, head: str | None) -> None:
        if head is None:
            return self.add("error", "FRONTMATTER_MISSING", name, f"The page needs: {', '.join(REQUIRED)}")
        f = {k: v.strip().strip("\"'") for k, v in re.findall(r"^([\w-]+):[ \t]*(.*)$", head, re.M)}
        self.properties[name] = f
        if absent := [k for k in REQUIRED if not f.get(k)]:
            self.add("error", "FRONTMATTER_MISSING", name, f"Missing: {', '.join(absent)}")
        if found := LEARNER_KEYS & f.keys():
            self.add("error", "LEARNER_DATA", name, f"Not permitted in wiki/: {', '.join(sorted(found))}")
        if f.get("type") and FOLDERS.get(f["type"]) != name.split("/")[1]:
            self.add("error", "WRONG_FOLDER", name, f"Type {f['type']} belongs in wiki/{FOLDERS[f['type']]}/" if f["type"] in FOLDERS else f"Unknown type {f['type']}")
        if f.get("status") and f["status"] not in STATUS:
            self.add("error", "FRONTMATTER_VALUE", name, f"status must be one of: {', '.join(sorted(STATUS))}")
        if f.get("updated") and not re.fullmatch(r"\d{4}-\d\d-\d\d", f["updated"]):
            self.add("error", "FRONTMATTER_VALUE", name, "updated must be a date such as 2026-12-24")
        if f.get("id"):
            self._id(name, 1, f["id"], "pg")

    def _id(self, name: str, line: int, value: str, kind: str) -> None:
        if not re.fullmatch(kind + r"-[a-z2-7]{8}", value):
            self.add("error", "ID_INVALID", name, f"{value[:40]} must be {kind}- and 8 characters from a-z2-7", line)
        elif value in self.ids:
            self.add("error", "ID_DUPLICATE", name, f"{value} is also in {self.ids[value]}", line)
        else:
            self.ids[value] = name

    def _links(self, name: str, line: int, text: str) -> None:
        for m in WIKILINK.finditer(text):
            link = m.group(1).strip().removesuffix(".md").lower()
            if not link:  # a link to a heading in this page
                continue
            target = self.names.get(link)
            if self._forgotten(name, line, m.group(1).strip()):
                continue
            if not target:
                self.add("error", "LINK_BROKEN", name, f"No file for [[{m.group(1).strip()[:80]}]]", line, link=link.split("/")[-1])
            elif target.startswith("personal/"):
                self.add("error", "LINK_PERSONAL", name, "wiki/ must not refer to personal/", line)
            elif target != name:
                self.linked[target].add(name)

    # ---- evidence

    @staticmethod
    def _notes(lines) -> dict[str, tuple[int, str]]:
        """Footnote texts. An indented line continues the one before."""
        notes, key = {}, None
        for i, line in lines:
            if m := NOTE.match(line):
                key = m.group(1)
                notes[key] = (i, m.group(2))
            elif key and re.match(r"(?: {2,}|\t)\S", line):
                notes[key] = (notes[key][0], notes[key][1] + "\n" + line.strip())
            else:
                key = None
        return notes

    def _forgotten(self, name: str, line: int, rev: str) -> bool:
        at = forgotten.when(self.removed, rev.removesuffix(".md").split("/")[-1])
        if at:
            self.add("error", "SOURCE_FORGOTTEN", name, f"The user removed {rev[:80]} on {at}, but this page still refers to it. Remove its quote here, and give the statement another source or remove it.", line)
        return bool(at)

    def _source(self, rev: str) -> Source | None:
        """The text of a revision, only if it equals its recorded hash."""
        if rev in self.sources:
            return self.sources[rev]
        name, self.sources[rev] = self.raw[rev], None
        try:
            meta, body = parse_text(self.files.read(name).decode(), name)
        except (BrainError, UnicodeDecodeError):
            return self.add("error", "RAW_INVALID", name, "No readable provenance fields")
        if meta.get("sensitivity") != "public":
            hidden = self.cfg.data / "restricted" / f"{rev}.md"
            if not hidden.exists():
                return self.add("warn", "TEXT_NOT_HERE", name, "The text of this document is not on this computer, so its quotes cannot be checked")
            body = parse_text(hidden.read_bytes().decode(), name)[1]
        if sha(body) != meta.get("body_sha256") or meta.get("rev_id") != rev:
            return self.add("error", "RAW_CHANGED", name, "The text differs from its recorded hash. Restore the file from Git.")
        self.sources[rev] = Source(body)
        self.sources[rev].private = meta["sensitivity"] != "public"
        return self.sources[rev]

    def _citation(self, name: str, line: int, note: str) -> tuple[str, str, bool] | None:
        """Return the revision, the quote, and whether the quote is proved."""
        m = CITATION.fullmatch(note.strip())
        if not m:
            self.add("error", "CITATION_FORM", name, 'Write: [[<revision>|Title]] — "exact words"', line)
            return None
        rev, quote = m.group(1).strip(), m.group(2).strip()
        if self._forgotten(name, line, rev):
            return None
        if rev not in self.raw:
            known = self.names.get(rev.lower())
            self.add("error", "NOT_EVIDENCE" if known else "REVISION_UNKNOWN", name, f"{rev[:80]} is {'not a source in raw/' if known else 'not in raw/'}. Only a revision can be evidence.", line)
            return None
        self.linked[self.raw[rev]].add(name)
        if not self.quotes:
            return rev, quote, False
        source = self._source(rev)
        if source is None:
            if not (self.cfg.data / "restricted" / f"{rev}.md").exists():
                self.add("warn", "QUOTE_NOT_CHECKED", name, f"The text of {rev} cannot be used", line)
            return rev, quote, False
        if source.find(quote) is None:
            near = source.closest(quote)
            self.add("error", "QUOTE_NOT_FOUND", name, f"These words are not in {rev}." + (f' Closest text: "{near}"' if near and not source.private else " The source has no similar text." if not near else ""), line)
            return rev, quote, False
        if not check_length(quote):
            self.add("error", "QUOTE_SHORT", name, "Use at least 25 characters and 5 words, or a piece of code in `marks`", line)
            return rev, quote, False
        self.verified += 1
        self.quoted.add(rev)
        if source.private:
            self.add("warn", "QUOTE_PRIVATE", name, "This quote puts text of a private or licensed document into the vault", line)
        doc, _, seq = rev.rpartition(".r")
        if int(seq) < self.newest[doc]:
            self.add("info", "CITES_OLD_REVISION", name, f"{doc} has a newer revision, r{self.newest[doc]}", line)
        return rev, quote, True

    def _claim(self, name: str, i: int, full: str, line: str, evidence: list, superseded: list, page_id: str) -> int:
        block, kind = re.search(r"(?<!#)\^(clm-\S*)\s*$", line), re.search(r"\[class::\s*([^\]]*)\]", line)
        if not block and not kind:
            return 0
        if not block:
            self.add("error", "CLAIM_NO_ID", name, "A line with [class:: …] needs ^clm-… at its end", i)
            return 1
        key, fresh = block.group(1), block.group(1) not in self.ids
        self._id(name, i, key, "clm")
        value, revisions = kind.group(1).strip() if kind else "", {rev for rev, _, proved in evidence if proved}
        if value not in CLASSES:
            self.add("error", "CLAIM_CLASS", name, f"A claim needs [class:: …] with one of: {', '.join(sorted(CLASSES))}", i)
        elif value == "sourced" and not revisions:
            self.add("error", "CLAIM_NO_EVIDENCE", name, "A sourced claim needs a footnote with a proved quote on the same line", i)
        elif value == "synthesis" and len(revisions) < 2:
            self.add("error", "CLAIM_NO_EVIDENCE", name, "A synthesis needs proved quotes from two or more revisions on the same line", i)
        old = re.findall(r"\[supersedes::\s*(clm-[^\]\s]*)", line)
        superseded += [(name, i, c, key) for c in old]
        if value in CLASSES and fresh and key in self.ids:
            text, (subject, _, applies) = claim_text(full), (re.search(r"\[applies::\s*([^\]]*)\]", line) or ["", ""])[1].strip().partition(" ")
            self.claims.append({"claim_id": key, "page_id": page_id, "page": name, "line": i, "text": text, "text_sha256": sha(text), "class": value, "subject": subject or None, "applies": applies.strip() or None,
                                "supersedes": old, "evidence": sorted(set(evidence))})
        return 1

    # ---- index, log and staged changes

    def _index(self, texts: dict) -> None:
        listed, main = defaultdict(int), set()
        for name in [n for n in self.files.names if n == "wiki/index.md" or n.startswith("wiki/index/") and n.endswith(".md")]:
            for i, (line, code) in enumerate(fences(self.text(name) or ""), 1):
                if not code:
                    self._links(name, i, line)
                    for m in WIKILINK.finditer(line):
                        listed[target := self.names.get(m.group(1).strip().removesuffix(".md").lower())] += 1
                        if name == MAIN:
                            main.add(target)
        for name in self.pages:
            self.linked[name] = {n for n in self.linked[name] if not n.startswith("wiki/index")}
            if listed[name] != 1:
                self.add("error", "INDEX_ENTRY", name, "The page is not in wiki/index.md or in an index file of a domain" if not listed[name] else f"The page is in the index {listed[name]} times")
        if MAIN in self.files.names and large(self.text(MAIN) or "", entries := len(main & set(self.pages))):
            self.add("warn", "INDEX_LARGE", MAIN, f"{entries} pages in one index. The limit is {ENTRIES} pages or 40 kB. Divide it by domain with: brain wiki split-index")
        for name in self.files.names:
            if is_index(name) and name != MAIN and name.endswith(".md") and name not in main:
                self.add("warn", "INDEX_UNLISTED", name, "wiki/index.md has no link to this index file, so a reader does not find its pages")
        if "wiki/log.md" in self.files.names:
            for i, line in enumerate((self.text("wiki/log.md") or "").split("\n"), 1):
                if line.startswith("## ") and not re.fullmatch(r"## \[\d{4}-\d\d-\d\d\] \w+ \| .+", line):
                    self.add("warn", "LOG_FORM", "wiki/log.md", "Write: ## [YYYY-MM-DD] op | title", i)

    def changes(self, files: Staged) -> None:
        """Rules that compare the next commit with the last one."""
        for name in files.links:
            if name in files.changes:
                self.add("error", "SYMBOLIC_LINK", name, "Links to other files are not permitted in the vault")
        for name, how in files.changes.items():
            if re.fullmatch(r"raw/[a-z]+/.+\.md", name):
                if how != "A":
                    self.add("error", "RAW_CHANGED", name, "Files in raw/ are never edited or deleted")
                else:
                    self._source(Path(name).stem)
            elif how != "D" and name not in self.pages and name in files.names and SECRET.search(files.read(name).decode(errors="replace")):
                self.add("error", "SECRET", name, "This looks like a key or token. Remove it and replace the key.")
        pages = [n for n, how in files.changes.items() if n in self.pages]
        self._statements(list(files.changes), files.before)
        old = git_bytes(files.vault, "cat-file", "blob", f"{files.before}:wiki/log.md", check=False) if files.before else b""
        if "wiki/log.md" in files.changes and old.strip() and (files.changes["wiki/log.md"] == "D" or not files.read("wiki/log.md").startswith(old.rstrip())):
            self.add("error", "LOG_CHANGED", "wiki/log.md", "Only add entries at the end")
        elif pages and "wiki/log.md" not in files.changes:
            self.add("warn", "LOG_ENTRY", pages[0], "wiki/log.md has no new entry for this change")
