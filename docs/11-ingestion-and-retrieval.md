# 11 — Ingestion and Retrieval

## 1. Ingestion stages

```mermaid
flowchart LR
  C[Connector] --> R[Resolve identity] --> F[Fetch] --> G{Status gate}
  G -->|good| B[(Blob)]
  G -->|404, login, script shell| X[Finding, no revision]
  B --> E[Extract and normalize] --> D{Body changed?}
  D -->|no| K[Record check date]
  D -->|yes| N[New revision and raw file] --> I[Index] --> T{Triage}
  T -->|indexed| L[Searchable only]
  T -->|queued| Q[Synthesis queue] --> S[Agent ingest run]
```

The stages up to **Index** use no model (ACQ-13).

## 2. Connectors

| Connector | Input | Notes | Phase |
|---|---|---|---|
| `url` | One URL | A published Markdown version is not searched for. Give its address if you want it. | 1 |
| `file` | One file | PDF, Markdown, HTML, text, and captions of a video (WebVTT, SRT) | 1 |
| `site` | First page, prefix, depth, limits | `brain crawl`, see below | 3, done |
| `course` | `site` plus asset hosts | `brain crawl --course`. Keeps order and section in `collection_member`. | 3, done |
| `import` | The export or output of another tool | Built in: xarchive JSON. Any other tool through `SourceItem/1`. Does not contact X. | 3, done early |
| `clipper` | Obsidian Web Clipper folder | `brain import FOLDER`, see below | 3, done |
| `rss`, `notion_in` | – | Deferred | – |

**X exports.** xarchive exists and is MIT-licensed. It calls a private API with session credentials, and X terms forbid scraping without consent ([R3-10](research/R3-technical-verification.md)). The user decided to support such tools (2026-12-24, [ADR-0022](adr/0022-other-tools-connect-through-sourceitem.md)). The user installs and runs the tool. `brain` reads the result.

**Tools from other projects.** There are three ways in:

| Way | Command | Use |
|---|---|---|
| Built-in reader | `brain import export.json` | An xarchive export. The format is detected. |
| Neutral file | `brain import items.jsonl` | One `SourceItem/1` object on each line |
| Configured tool | `brain import [file] --tool NAME` | `brain` runs the command and reads `SourceItem/1` lines from its output |

A tool is added in `brain.toml`, by the user only:

```toml
[tools.my-exporter]
command = ["node", "/path/to/convert.js", "{file}"]
```

There is no shell. The tool gets only `PATH`, `HOME`, `LANG` and `TMPDIR`. It has 15 minutes. If it fails, nothing is stored. The tool is **not** in a sandbox: it runs with the rights of the user.

### Working now: a part of a site, or a course (`src/brain/acquire/crawl.py`)

| Command | Effect |
|---|---|
| `brain crawl ADDRESS --dry-run` | Reads the pages for their links and shows what would be downloaded. Stores nothing. |
| `brain crawl ADDRESS` | Registers the crawl. Requests nothing. The same command again, or the ID of the crawl, shows how far it is, or changes its limits. |
| `brain work` | Downloads the pages. Each page adds the pages that it links to. Ctrl-C stops it, and the next `brain work` continues. |
| `brain crawl` | Lists the crawls |

**Scope.** Only pages of the same site below the path of the first page are requested.

| First page | Part of the site |
|---|---|
| `/guide/` or `/guide` | `/guide` and all below `/guide/`, not `/guidebook` |
| `/guide/intro.html` | All below `/guide/` |
| `/guide/intro` with `--prefix /guide/` | All below `/guide/` |

- The scope is checked again before each request, also after a redirect. A redirect out of the scope is not followed. The page is `failed`, and the dry run shows where the address leads.
- `http` and `https` are one site. `www.` is another site.
- An address with `..`, also in an encoded form, is outside.
- `--also ADDRESS` permits linked files below one more address, for example slides on another host. Links in those pages are not followed.

| Limit | Default | Option |
|---|---|---|
| Links from the first page | 5 | `--depth` |
| Pages, with the ones that failed | 200 | `--max-pages` |
| Size in total | 500 MB | `--max-mb` |

Pages near the first page get the free places first. `reached` names each limit that left something out. A higher limit continues the same crawl. A lower limit takes out pages that wait; stored pages stay. The size is known only after a download, so the last page can pass this limit. The dry run does not download files, so it cannot know their size.

**Left out.** Each address has one reason: `depth`, `max_pages`, `max_mb`, `robots` (robots.txt), `removed` (`brain forget`), `nofollow` (the site asks programs not to follow the link), `query` (a question mark in the address; `--queries` permits it), `file_type` (for example pictures, archives and slides in Office formats) or `outside`.

**Order.** The order is the order of the links on the first page. The pages below a page come directly after it. It does not depend on which page was downloaded first. The section is the headings above the link, without the title of the page: `Week 1 > Notes`.

**A course** (`--course`) has three differences:

- Links in the content come before links in a menu.
- A YouTube video or list is an item of the course, also without `--also`. No request is made. It is `failed` until you give its captions as a file, so the gap is visible. Then it is `stored`, at its place in the order. The dry run shows the same.
- The report is the source for the course page: the agent writes it, not the program.

**Stop and repeat**

- The links of a page are recorded before the page is stored. After a crash, only the page in progress is requested again.
- A finished page is not requested again. Use `brain refresh` for changed texts.
- A page that you ingested before is requested once, for its links. It keeps its place in the synthesis queue. A page that you saved by hand is not requested.
- An address that leads to another page of the crawl is not a second page.

**A page that the user removes** (`brain forget`)

- Its address, the words of the links to it and its section leave the crawl record. Also the words and headings that the page gave to other pages leave it, and the addresses outside the scope that only this page named.
- The hash of its address and its place stay. So the other pages keep their order, and a later link does not bring the page or its address back.
- If it was the first page, the crawl continues with its ID: `brain crawl crawl_<hash>`.
- If no other page is left, the whole record goes.

**Limits**

- The dry run requests each web page once, at the normal rate: about 200 pages in 4 minutes. The real run requests them again.
- A crawl does not look for new pages later.
- Links that only JavaScript makes are not found. Sitemaps are not read. Of one page, the first 5,000 links count; of one crawl, 10,000 addresses.
- Published Markdown versions are not preferred. `brain` needs the HTML page for the links, so this would be a second request for each page.
- `/guide/` and `/guide/index.html` are two documents. The user is told that the text is equal.
- In a table, the first column does not become a section.
- Videos of other sites are `outside`.
- If the database is lost and there is no backup, the order and the scope are lost too. `raw/` does not contain them.
- After `brain forget`, the crawl record keeps the site and the path of the crawl. They show where a removed first page was. The other pages stay with their addresses, also if only the removed page named them. The preview says this.
- An address that is found to lead to a removed page only after the removal stays in the record, with the words of its link. `brain` learns this only from the site.
- After `brain forget --allow`, a page comes back into its crawl only when a page that is downloaded later links to it, or if it is the first page and you run `brain crawl` with its address. `brain ingest` stores it at any time.

### Working now: captions of a video (`src/brain/acquire/captions.py`)

```bash
brain ingest talk.vtt --url https://www.youtube.com/watch?v=VIDEO --title "The title"
```

| Rule | Effect |
|---|---|
| Windows | The text has a heading such as `## t=142s` for each 60 to 90 seconds. A window ends at the end of a sentence if there is one. The last window can be shorter. |
| Locator | `brain quote` and `brain search` give `t=142s`: the start of the window, not the second of the word. `brain read "REVISION#t=142s"` shows the window. |
| Repeated lines | Automatic captions show a line two or three times. Each line stays once. The same words after a pause stay, because somebody said them again. |
| Address | All addresses of one YouTube video are one document: `youtu.be`, `embed`, `shorts`, `live`, with or without a time or a list. A bookmark or a course item for this video gets the text. |
| No address | Permitted, for example for your own recording. The document is known by the hash of the file. |
| Wrong times | A time that cannot be read refuses the file and names the line. Captions in the wrong order are sorted. |
| Words that look like Markdown | They stay words. A caption cannot make a heading, a time or a code block. |

**`brain` does not download captions.** This was examined on 2026-12-27:

| Way | Result |
|---|---|
| The address of the captions | The robots.txt of YouTube closes `/api/`, and with it `/api/timedtext` |
| Programs in general | The terms of YouTube (version of 2023-12-15) forbid automated access without permission in writing |
| The official YouTube Data API | It gives the captions only to an account that can edit the video |

So a request gives an honest refusal that names the way with a file. How you get the file, and if you may, is your decision: for example, the author of the video or the course gives it to you.

**Limits**

- The file must be UTF-8. SBV, TTML and the captions inside a video file are not read.
- A quote that goes over the end of a window is not found. Quote one of the two parts.
- If a sentence is really said twice without a pause, in two captions, it stays once.
- The name of the speaker (`<v Ann>`) is not kept.
- A list of videos is one item. Its videos are not known.

### Working now: a folder of the Obsidian Web Clipper (`src/brain/acquire/clipper.py`)

`brain import FOLDER --dry-run` shows the counts. `brain import FOLDER` copies the clips. The originals are only read.

| Rule | Effect |
|---|---|
| What is a clip | A Markdown file with a web address in `source` or `url`. Other notes are counted and not stored. |
| What is used | `title`, the address, `author`, `published` and `created`. All other properties are ignored: a clip cannot choose its sensitivity, its queue or its ID. The original bytes stay in `blobs/`. |
| Again | Equal clips are `unchanged`. A clip that you changed is a new revision. |
| Two clips of one page | The newer one counts: first `created`, then the longer file name, because Obsidian adds a number to the second file. The older one is reported. |
| A page that `brain` has from another place | Its text stays, because a clip can be only a part of the page. To replace it, use `brain ingest FILE`. |
| Links and hidden folders | A symbolic link is not followed. `.obsidian` and `.trash` are not read, and also not the vault and the data folder of `brain`. |
| Files with a problem | The report names up to 10 of them. For a private import it names none. |
| Triage | `indexed`, as in each bulk import |

Limits: pictures are not copied. A page that you clipped is not downloaded by `brain work` or `brain refresh`. All clips of one import together can have 500 MB.

## 3. Identity

```text
canonical(url):
  lower-case scheme and host; remove default port, fragment and known tracking parameters
  keep all other query parameters, sorted                      # corrects F2
  apply resolver rule: arXiv abs/pdf/html -> one ID; GitHub blob/raw -> repo, path, ref; YouTube -> the video
  follow redirects (public addresses only); every step becomes an alias
document = alias lookup, else new
```

File names use `rev_id`, so two URLs can never write to one file (F2, F3).

### Working now: arXiv, GitHub and YouTube rules (`src/brain/acquire/address.py`)

`ingest`, `import`, `work`, `refresh` and `--url` use the same rules. A rule reads only the address. It gives the name of the source and the address to request.

| Source | Addresses that are one document | Name | What is requested |
|---|---|---|---|
| arXiv paper | `/abs/`, `/pdf/` and `/html/` on `arxiv.org`, `www.` and `export.`, with or without a version or `.pdf`. Old numbers too: `math.GT/0309136` is `math/0309136`. | `https://arxiv.org/abs/<number>` | The PDF from `arxiv.org` |
| GitHub file | `/blob/` and `/raw/` on `github.com`, and `raw.githubusercontent.com`, also with `refs/heads/` or `refs/tags/`. Upper and lower case in owner and repository are equal. | `https://github.com/<owner>/<repo>/blob/<ref>/<path>` | The file from `raw.githubusercontent.com` |

| YouTube video | `watch?v=`, `embed`, `shorts` and `live` on `youtube.com` and `youtube-nocookie.com`, and `youtu.be`. Upper and lower case in the ID are different. | `https://www.youtube.com/watch?v=<ID>` | Nothing (section 2) |

The new address replaces the old one before the network checks, also after a redirect. So robots.txt, the private address check, the rate and the size limit apply to the address that is really requested.

**arXiv versions.** Only the PDF is requested, because the abstract, the HTML and the PDF have different texts, and one document needs one kind of text. A version is a revision with a `subject_version`. Without a version in the address, arXiv gives the newest PDF, and `brain` reads the version from its file name.

- `refresh` always asks for the newest version, also if you stored `v1`.
- If you store an old version after a newer one, the old one becomes a revision, and the newer text is written once more after it. The newer text so stays the present one for search and claims, and no change is reported. `newest_rev` in the result names it.

**GitHub refs.** A different ref is a different document.

| Ref | Behaviour |
|---|---|
| Branch | The text can change. `refresh` stores a new revision. |
| Tag | The same as a branch, because a tag can be moved |
| Full commit hash | The text cannot change |

A file with code is stored as one code block, so its spaces and comments stay as they are. A token in the query of a raw address is not stored or sent.

**Documents from before these rules** keep their ID, address and stored files. The new name becomes an alias.

- If a paper or file was stored twice before, both documents stay. Each old address finds its own document.
- Linked pages without a text are joined.
- If the abstract page or the GitHub page was stored, the next fetch adds the PDF or the file as a revision with the cause `reextracted`. This is not reported as a change of the source.

**Limits**

- A bookmark that links to a version of a paper gives the newest version, because `import` stores only the name of the paper.
- If an old document has no version and you ask for a version of that paper, `brain` cannot know which one is newer. The version that you asked for becomes the present text until the next refresh.
- The first fetch after a change from a web page to a PDF or file can hide a real change at the same moment.
- A paper without a PDF, or with a scanned PDF, is refused with a reason.
- arXiv asks for 15 seconds between requests, so the first paper of a run takes at least that long.
- For a branch or tag, the commit is not known. A short commit hash is treated like a branch name.
- If a branch and a tag have the same name, they are one document here.
- Private repositories cannot be read. Save the file and ingest it.
- Gists, wiki pages, issues, folders and the start page of a repository have no rule. DOI links work only through their redirect to arXiv.

### Working now: equal text at two addresses

Equal bodies at different URLs do not merge (ADR-0005). Both sources are stored, and the user is told:

| Command | JSON | Text |
|---|---|---|
| `ingest` | `same_text_as`: up to 10 other sources | One line `SAME TEXT` for each |
| `import`, `work`, `refresh` | `same_text`: one pair for each new text | The first 10 pairs |

- A `possible_duplicate` finding is also stored, one for each later source. It is closed when the texts differ again, or when the user dismisses it (`brain review`).
- Only the newest text of each source is compared, and only exactly equal text counts.
- Posts are left out, because two people often write the same few words.
- The address of a source that is not public is not shown.

## 4. Extraction

| Kind | Default | Optional | Locator |
|---|---|---|---|
| Web | `markdownify` on the main element, with code blocks copied without conversion. A published `.md` page is preferred. | Playwright, later | Heading path |
| PDF | `pypdfium2` with page markers | Docling | `page=N` |
| Video | Captions with timestamps, 60–90 s windows, repeated lines removed | Whisper, later | `t=142s` |
| Post | Export parser | – | Post ID |
| Repo file | Raw file | – | Text: heading path. Code: `start`, and `line` in the result of `brain quote`. The path is in the address. |
| EPUB | Later | – | Chapter |

An extraction test compares the output with a stored reference for headings, code whitespace and tables (F10, F11). Spike S10 compared two converters on five pages. `trafilatura`, the earlier default, kept 330 of 480 code lines and lost all 19 headings of one page. `markdownify` with a rule for code blocks kept all code lines and headings. It does not remove page furniture by itself, so the extractor must select the main element.

**Release labels** (`src/brain/acquire/extract.py`). Buttons are left out, because they are usually menus. There is one exception: some changelogs (sites that Mintlify makes) show the version of each release in a button. This label becomes the heading of its release, because `brain` reads a version from a heading. Such a page has the extractor `html@2`; all other pages keep `html@1`, because their text is the same. If the page changed since an older `brain` stored it, the old page is first read again in the new way (cause `reextracted`). Only then are the two compared, so the new headings are not reported as changes. Limit: a version in another kind of button is still lost.

**PDF rules** (`src/brain/acquire/pdf.py`). Each page starts with the heading `## Page N`, so a quote can name its page and Obsidian can link to it (`[[res_….r1#Page 5]]`). The title comes from the PDF properties, or from the largest letters on the first page. A word that is split at a line end is joined only if the document has the same word elsewhere; otherwise the printed form stays. A scan, a PDF with a password, and a PDF with unreadable fonts are refused with a reason. Tables and formulas lose their layout. The limit is `max_pdf_pages` in `[fetch]` of `brain.toml` (default 1,000).

**Useful text** (`src/brain/acquire/useful.py`). Some sites answer "OK" for an error page or an empty frame. In a first real batch, about 10 of 76 stored pages were of this kind. A web page is refused with a reason if:

- its title says that the page is gone, and it has fewer than 200 words
- it has fewer than 25 words, with the words of links and without pictures
- it is a YouTube page. `brain` does not request these pages. The reason names the way with a captions file (section 2).

`brain work --recheck` uses these rules on pages that were downloaded before. It requests and deletes nothing: the page stays in `raw/`, its state becomes `skipped`, and the search leaves it out. Pages that the user asked for or that the wiki uses are not touched. A member-only preview is not detected, because it has real sentences.

**Saved pages.** `brain ingest page.html` accepts a page that was saved from a browser. Use it for pages that need a login or JavaScript.

**Known limit.** Some older pages, for example on sqlite.org, do not mark their main content. Their menu text stays in the evidence. A rule that guesses could also remove real content, so there is none. If a changed menu causes false revisions, save the page by hand and ingest the file.

## 5. Triage

Rules come first. The model cost is zero until a document is `queued`.

| Signal | Result |
|---|---|
| The user asked for this source | `queued` |
| Same `subject` as an existing page, or a monitored document changed | `queued` (maintenance) |
| Normative or primary source | Not built: `brain` does not know the authority of a source. Use `queue_sites`. |
| Bookmark with no link and under 40 words | `indexed` |
| Everything else in a bulk import | `indexed` |

### Working now: rules for stored sources (`src/brain/acquire/triage.py`)

| Command | Effect |
|---|---|
| `brain triage run --dry-run` | Shows what the rules select, with the reason. Changes nothing. `--all` also shows the reason for each source that is not selected. |
| `brain triage run` | Marks these sources as `queued`, and puts back the ones that the rules do not select any more |
| `brain triage set queued\|indexed SOURCE…` | Your own choice. No rule changes it later. |

**Nothing is synthesized by itself.** `queued` only means that the source waits for you and your agent.

The first rule that fits gives the reason:

| Order | Rule | Result |
|---|---|---|
| 1 | The address is below one of `index_sites` | `indexed` |
| 2 | The address is below one of `queue_sites` | `queued` |
| 3 | The title has one of `queue_words` as a whole word | `queued` |
| 4 | A post with no link and under 40 words | `indexed` |
| 5 | A wiki page names the address | `queued` |
| 6 | At least `linked_from` other sources link to it | `queued` |
| 7 | No rule fits | `indexed` |

The settings are in `brain.toml`. These are the defaults:

```toml
[triage]
queue_sites = []     # for example ["docs.python.org/3/library"]
queue_words = []     # for example ["postgres"]
index_sites = []
linked_from = 3      # 0: rule 6 is off
limit = 20
```

- At most `limit` sources wait because of a rule. What waits already stays first. Then come rules 2, 3, 5 and 6, then more links, then the newest. When one of them is in the wiki, the next `brain triage run` fills its place.
- `example.org` also has `docs.example.org`. `example.org/docs` does not have `example.org/docs2`.
- The rules never change a source that you ingested, that you chose, that is in the wiki, or whose text changed after the wiki used it.
- An import of a new text does not end `queued`.
- `brain wiki revert` gives a source the state from before the wiki used it, `queued` or `indexed`. It stays in the wiki if another page still has its newest text. For runs from before 2026-12-28, the state is not known, and the source waits again.
- A page can have a title that fits `queue_words` on purpose. The effect is only a place in the list.
- The rules run only when you or an agent starts the command.
- If the database is lost and there is no backup, your choices are lost too.

### Dashboards

`brain dashboards` writes `dashboards/coverage.md`. For each site, and for each topic (a crawl, a course or a folder of an import), it shows how many sources are stored, selected, used in the wiki, waiting and failed, and how many are only an address. It shows the reasons of the failed downloads and of the selection. There are counts only, no percentages: they do not say what you know. A private source is counted in one row without its site, and a topic with a private source has no name.

It also writes `dashboards/knowledge.md` with the counts by state. Each source is in exactly one:

| State | Meaning |
|---|---|
| captured | Only the address is known. It waits for `brain work`, or it is a post on X, which `brain` does not fetch. |
| failed | The download failed and is not tried again by itself |
| indexed only | Stored and in the search, not worked into the wiki |
| queued | Stored, waits to be worked into the wiki |
| synthesized | A page has a proved quote from the newest revision, or a wiki run named this source with `--source`. This is not a proof that the wiki covers the whole source. |
| set aside | Stored, but without useful text. Not in the search. |

An address that leads to another stored source is not counted. The other parts of the page are in [10 §10](10-wiki-schema-and-vault-structure.md#10-dashboards).

An answer that relies on unsynthesized evidence says so.

## 6. Refresh

| Policy | Use |
|---|---|
| `never` | Posts, books, files at a commit |
| `weekly`, `monthly` | Documentation, changelogs and standards pages that support tracked claims |
| `on_demand` | Other web documents, when the user chooses it |

Order of checks: ETag or Last-Modified, then the hash of the normalized body. Only 3 of 8 tested documentation URLs sent an ETag ([R3-21](research/R3-technical-verification.md)), so the body hash is the real test. Sitemap dates are a hint only.

### Working now: `brain refresh` (`src/brain/acquire/refresh.py`)

| Command | Effect |
|---|---|
| `brain refresh` | Fetches the web pages that the wiki cites again. A page that was checked in the last 20 hours waits. |
| `brain refresh SOURCE…` | Only these pages, at once. A document ID, a revision ID or a web address. |
| `brain refresh --all` | Every stored web page, also pages that the wiki does not cite |
| `brain refresh --due` | Only the pages that are due by their schedule, the longest overdue first |

- It runs only when the user or an agent starts it. The fetch rules are the same as for `ingest`: robots.txt, address checks and one request at a time for each site.
- The program sends the last ETag or Last-Modified. After a 304 or an equal text, only the check date changes.
- A new text becomes a new revision. The old revision stays. If the wiki used the document, it returns to the synthesis queue.
- A page that cannot be read is `not_checked`, never `unchanged`, and its check date stays. After two problems in a row, or HTTP 429, the site gets no more requests in this run.
- If the address now leads to another stored document, nothing is stored.
- X posts, imported items and files that the user saved are not fetched. The user must export or save them again.

### Working now: schedules (`src/brain/acquire/schedule.py`, `src/brain/currency/coverage.py`)

**Nothing runs by itself: if nobody starts `brain refresh --due`, a page with a schedule is never checked, and `brain` does not remind you.**

| Command | Effect |
|---|---|
| `brain schedule set POLICY SOURCE…` | Sets `never`, `on_demand`, `weekly` or `monthly` for these sources, or for none of them if one is not possible |
| `brain schedule coverage` | What nobody watches: packages of your projects, skills and claims ([14 §8](14-continuous-competency-intelligence.md#8-what-the-user-sees)) |
| `brain schedule list [SOURCE…] [--due]` | What is due or overdue, the next date, and the tracked claims that are not monitored, with the reason |
| `brain refresh --due` | Checks what is due |

| Policy | Due after | Overdue after |
|---|---|---|
| `weekly` | 7 days | 8 days |
| `monthly` | 28 days | 32 days |

- The default is `never`. `brain` never chooses a schedule, also not for a page that the wiki cites.
- A page is due 4 hours early, so a run at about the same time each week finds it. A month has 28 days here, so a run each Monday or on the first day of each month is never too late.
- `never` and `on_demand` have the same effect today: the page is never due. `on_demand` only records the choice. The other forms of `brain refresh` ignore the policy.
- Any successful check counts, also `brain ingest` or `brain refresh SOURCE`. A failed check does not count. The page stays due, and the next run tries it again.
- A failed page does not stop the others. Two problems in a row, or HTTP 429, end the requests to that site only.
- Four sites run at the same time, and each gets one request at a time. A page can therefore start before a longer overdue page of a busy site.
- A run that was stopped continues with the next `brain refresh --due`. Each finished page has its new date. After a crash, only the pages in progress are fetched again.
- `brain work` does not check these pages. It only downloads pages that were never stored.
- Only pages that `brain` fetched from the web can have a schedule. Files, posts and imported items cannot.
- If the database is lost and there is no backup, the schedules are lost too. `raw/` does not contain them.

**Monitored claims.** A tracked claim is monitored only if at least one of its sources has the policy `weekly` or `monthly` and its last successful check is not older than 8 or 32 days. A schedule that nobody follows monitors nothing. One such source is enough: `brain` does not say that the other sources of the claim are unchecked. A monitored claim is not proved to be correct.

A page with text that changes on each visit, such as a date or a counter, gets a new revision each time.

A monitored library must have its **changelog** registered as well as its documentation. In S3, two removals were announced only in the changelog.

## 7. Query routing

```text
route(question):
  asks for an exact quote, a specific source or verification   -> evidence search, then read
  asks about a very recent change                               -> check currency, refresh, evidence
  otherwise -> read index.md (or domain index) -> open up to 5 pages -> follow links
     covered and current       -> answer from the pages, with their citations
     partly covered            -> wiki search -> evidence search for the gap
     not covered               -> evidence search -> say that the wiki has no page
     no evidence               -> abstain; offer external research
```

The agent decides coverage. The application supplies facts: page status, open findings, claims under review, evidence dates. Each answer states its basis: `wiki`, `evidence`, `external` or `model knowledge`. The last one is never shown as a citation.

## 8. Search

- **Lexical:** FTS5 over title, heading, context and body with weights 5, 3, 2, 1. The weights are starting values.
- **Vector (optional):** exact scan. Filters use `chunk_id IN (SELECT …)`.
- **Fusion:** `score = Σ 1/(60 + rank)`. Change it only with labelled queries.
- **Shape:** wiki and evidence are ranked separately and returned in two lists. Evidence volume then cannot hide wiki pages. At most 2 results per document. A bookmark's text attaches to the document that it links.
- **Scope:** latest revisions, unless `--all-revisions` or `--rev` is set.
- **Chunks:** by heading, 300–350 tokens, with 10–15% overlap inside long sections only. The maximum follows the model in `index_meta`.

**Working now** (`src/brain/retrieve/`): `brain search`, `brain read` and `brain rebuild`, lexical only.

- **The index updates itself** before each search. It reads only new and changed texts. A damaged or old index is made again. `brain rebuild` is never necessary in normal use.
- **Words:** English word endings are ignored, so `timeouts` finds `timeout`. Common words are dropped. Other words are combined with OR, and the ranking prefers passages with more of them. Inside single quotes, `'"exact phrase" -word'` gives a phrase and an exclusion. There is no other syntax.
- **Not found:** `words_not_found` lists words that are in no text. The agent can then say that the subject is not covered.
- **Private text** is in the index file, which only the user can read. `search` and `read` do not show it without `--private`. `search` gives only the number of private documents that match.
- **Changed evidence:** if a source differs from its recorded hash when it is indexed, it is not searchable and the result says so.
- **Passages** are exact pieces of the text, at most 1,400 characters. `--rev` removes the limit of 2 per document.
- **Not searched:** `notes/`, `learning/` and `personal/`. Languages without spaces between words, such as Chinese, are found only by complete phrases.
- **Not built:** vectors, and the rule that attaches a bookmark's text to the linked page. The post is a separate result.

**Relevance, one small test.** 27 questions about two papers and RFC 9309 were written before the first search. Inside the correct document, the first passage had the answer for 20 of 27, and the first five for 27 of 27. Across the three documents, the correct one was first for 23 of 27. The author of the program wrote the questions, some expected answers were common words, and there were only three documents. The test shows no large fault. It is not the evaluation of [18](18-evaluation-and-benchmarking.md).

**Speed, development computer,** 10,000 synthetic documents and 50,000 passages: rebuild 7–10 s, index 148 MB. A search inside the program, with three words and without the 90 most common ones: p50 27 ms, p95 52 ms. **This is just over the target of 50 ms (NFR-01).** With words that are in most passages: p95 161 ms. Starting the program adds about 0.2 s.

### Measured latency (S2, Apple M1, 8 GB, synthetic 384-dimension vectors)

| Chunks | FTS top 50, p50 / p95 | Vector top 50, p50 / p95 | 1% filter with `IN` | 1% filter, over-fetch 500 |
|---|---|---|---|---|
| 5,000 | 1.2 / 3.9 ms | 3.6 / 7.0 ms | 50 rows, 1.3 ms | 3 rows, 5.3 ms |
| 20,000 | 0.6 / 1.3 ms | 13 / 19 ms | 50 rows, 6.2 ms | 8 rows, 20 ms |
| 50,000 | 2.2 / 7.4 ms | 32 / 43 ms | 50 rows, 15 ms | 3 rows, 52 ms |
| 200,000 | 7.3 / 15 ms | 132 / 147 ms | 50 rows, 68 ms | 6 rows, 207 ms |

These numbers show speed only. Random vectors say nothing about relevance. The time to embed a query is not included.

## 9. Import of 5,000 bookmarks

1. `brain import export.json --dry-run` reports posts, links and top domains.
2. Posts become documents at once, in groups of 250. A stop loses at most one group, and a second run continues. Links become `fetch` jobs with a rate limit per host.
3. `brain work --max-minutes 60` drains jobs.

   - Four sites run at the same time. One site gets one request at a time, at the normal rate.
   - A temporary failure runs again after about 1, 5 and 20 minutes, in a later run. The fourth failure is final. `--retry-failed` starts again.
   - `failed` also counts pages without useful text (section 4).
   - A site with three temporary failures in a row, or one HTTP 429, is left alone for the rest of the run.
   - After eight links in a row without an answer, `brain` checks the network. It asks up to three sites that gave a page before for their `robots.txt`. If one answers, the links are bad and the run continues. If none answers, or if there is no such site, the run stops with `network problem`. An HTTP error is an answer, so it does not count.
   - A Git or disk error also stops the run. Neither stop marks the waiting links as failed.
   - Ctrl-C finishes the pages in progress. After a crash, a job runs again when its lease of 15 minutes ends.
   - Links to X posts are recorded, never requested.
 It can stop and continue at any time.
4. Failures are grouped by reason: login, script page, gone, robots.
5. `brain triage run` marks a small set as `queued` (section 5). The user selects from the list. Nothing is synthesized automatically.
