-- The published catalogue (docs/storage.md). Files live in the soarshelf-catalog R2 bucket under their own
-- SHA-256; these tables say which files exist, what each published state holds and which state is live.

-- One row per stored file. Inserted before the R2 write, so SUM(bytes) is the bucket's size and the byte cap
-- (CATALOG_MAX_BYTES) is an atomic check.
CREATE TABLE catalog_blobs (
  sha         TEXT PRIMARY KEY,           -- SHA-256 of the stored bytes, hex
  bytes       INTEGER NOT NULL,
  created_at  TEXT NOT NULL,
  last_site   INTEGER                     -- newest snapshot whose site uses it; NULL for item sources
);

-- One row per published state, append only. Undo is a new snapshot that points at older files.
CREATE TABLE catalog_snapshots (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  parent       INTEGER NOT NULL,          -- 0 for the first
  token        TEXT NOT NULL UNIQUE,      -- random, so one publish recognises its own row inside its transaction
  action       TEXT NOT NULL,             -- import | add | update | edit | remove | rollback | code
  slug         TEXT,
  version      TEXT,
  by_login     TEXT NOT NULL,
  note         TEXT NOT NULL DEFAULT '',
  content_json TEXT NOT NULL,             -- {"connectors/aws-extended": {"sha": ..., "version": ...}, ...}
  site_sha     TEXT NOT NULL,             -- the site manifest: URL path -> stored file
  code_commit  TEXT NOT NULL,             -- the soarshelf commit whose code built the site
  created_at   TEXT NOT NULL
);

CREATE TABLE catalog_live (
  one         INTEGER PRIMARY KEY CHECK (one = 1),
  snapshot_id INTEGER NOT NULL
);
INSERT INTO catalog_live (one, snapshot_id) VALUES (1, 0);

-- Every source an item has ever been published with. These files are never deleted.
CREATE TABLE catalog_versions (
  item         TEXT NOT NULL,             -- connectors/aws-extended
  sha          TEXT NOT NULL,
  version      TEXT NOT NULL,
  snapshot_id  INTEGER NOT NULL,
  published_at TEXT NOT NULL,
  PRIMARY KEY (item, sha)
);

-- An upload that waits for a maintainer: its cleaned item and the changes shown on the review page.
ALTER TABLE submissions ADD COLUMN held_sha TEXT;
ALTER TABLE submissions ADD COLUMN review_sha TEXT;
ALTER TABLE submissions ADD COLUMN reviewed_by TEXT;
ALTER TABLE submissions ADD COLUMN review_note TEXT;
