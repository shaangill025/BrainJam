-- index.sqlite: DERIVED. Safe to delete. `brain search` updates it, and `brain rebuild` makes it again from the vault and state.sqlite.
CREATE TABLE index_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT;   -- rules: version of the chunk and word rules
CREATE TABLE owner (                                                          -- one wiki page or one source revision
  owner_id TEXT PRIMARY KEY,         -- path of the page in the vault, or rev_id. A page ID can be absent or double in a draft.
  layer TEXT NOT NULL CHECK (layer IN ('wiki','evidence')),
  group_id TEXT NOT NULL,            -- the document: its revisions share one group
  kind TEXT NOT NULL, title TEXT NOT NULL, subject TEXT, dated TEXT, status TEXT, url TEXT, path TEXT NOT NULL,
  sensitivity TEXT NOT NULL, is_latest INTEGER NOT NULL DEFAULT 1,
  stamp TEXT NOT NULL                -- changes when the text must be read again
) STRICT;
CREATE TABLE chunk (
  chunk_id INTEGER PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES owner, seq INTEGER NOT NULL,
  title TEXT NOT NULL DEFAULT '', heading TEXT NOT NULL DEFAULT '',             -- heading: with the headings above it
  context TEXT NOT NULL DEFAULT '',  -- summary and aliases of a page
  locator TEXT NOT NULL, start_char INTEGER NOT NULL, end_char INTEGER NOT NULL, body TEXT NOT NULL
) STRICT;
CREATE INDEX chunk_owner ON chunk(owner_id, seq);
CREATE VIRTUAL TABLE chunk_fts USING fts5(title, heading, context, body, content='chunk', content_rowid='chunk_id', tokenize="porter unicode61 remove_diacritics 2 tokenchars '_'");
CREATE TRIGGER chunk_ai AFTER INSERT ON chunk BEGIN INSERT INTO chunk_fts(rowid,title,heading,context,body) VALUES (new.chunk_id,new.title,new.heading,new.context,new.body); END;
CREATE TRIGGER chunk_ad AFTER DELETE ON chunk BEGIN INSERT INTO chunk_fts(chunk_fts,rowid,title,heading,context,body) VALUES ('delete',old.chunk_id,old.title,old.heading,old.context,old.body); END;
-- Vectors are optional. See index_vec.sql.
