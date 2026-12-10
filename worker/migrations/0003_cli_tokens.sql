-- CLI sign-in (docs/api.md "CLI"). Device codes and tokens are stored as
-- SHA-256 hashes only: a database leak yields nothing usable.

-- RFC 8628 device grant. One row per `soarshelf login`.
CREATE TABLE cli_devices (
  device_hash   TEXT PRIMARY KEY,         -- sha256 of the device code the CLI polls with
  user_code     TEXT NOT NULL UNIQUE,     -- ABCD-EFGH, typed or linked from the browser
  client        TEXT NOT NULL,            -- shown on the approve page, e.g. "soarshelf-cli"
  status        TEXT NOT NULL DEFAULT 'pending',  -- pending | approved | denied | consumed
  github_id     INTEGER,                  -- set on approval
  login         TEXT,
  interval_s    INTEGER NOT NULL DEFAULT 5,
  last_poll_at  INTEGER NOT NULL DEFAULT 0,       -- epoch ms, for slow_down
  expires_at    INTEGER NOT NULL,         -- epoch ms
  created_at    TEXT NOT NULL
);

-- Personal upload tokens. `id` is public (listing and revoking); the secret
-- is never stored, only token_hash.
CREATE TABLE cli_tokens (
  id            TEXT PRIMARY KEY,         -- 16 hex chars
  token_hash    TEXT NOT NULL UNIQUE,
  github_id     INTEGER NOT NULL REFERENCES users(github_id),
  login         TEXT NOT NULL,
  client        TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  expires_at    TEXT NOT NULL,            -- ISO
  last_used_at  TEXT,
  revoked_at    TEXT
);
CREATE INDEX cli_tokens_by_user ON cli_tokens (github_id, created_at);

-- Fixed-window request counters for the CLI routes (per key and window).
CREATE TABLE rate_limits (
  key     TEXT NOT NULL,
  bucket  INTEGER NOT NULL,
  n       INTEGER NOT NULL,
  PRIMARY KEY (key, bucket)
);
