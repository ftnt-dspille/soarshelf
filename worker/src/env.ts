export interface Env {
  DB: D1Database;
  QUARANTINE: R2Bucket;
  /** Published files, by SHA-256 (docs/storage.md). */
  CATALOG: R2Bucket;

  SITE_ORIGIN: string; // e.g. https://soarshelf.example (no trailing slash)
  REPO: string; // owner/name of the content repository

  GITHUB_CLIENT_ID: string;
  GITHUB_CLIENT_SECRET: string;
  GITHUB_APP_ID: string;
  GITHUB_APP_INSTALLATION_ID: string;
  GITHUB_APP_PRIVATE_KEY: string; // PKCS#8 PEM

  SESSION_SECRET: string;
  TURNSTILE_SECRET: string;
  INTERNAL_TOKEN: string;

  /** Cost guards (docs/cost.md). Plain strings from wrangler.toml [vars]. */
  UPLOADS_ENABLED?: string; // kill switch: anything but "true" pauses uploads and sign-in
  DAILY_SUBMISSION_CAP?: string; // global submissions per UTC day
  QUARANTINE_MAX_BYTES?: string; // total bytes held in R2 quarantine at once
  QUARANTINE_STALE_HOURS?: string; // the cron deletes quarantine objects older than this

  CATALOG_MAX_BYTES?: string; // hard cap on everything the catalogue bucket holds

  /** "1" only in local .dev.vars: sign in as a fixed user without GitHub, on localhost only. */
  DEV_LOGIN?: string;
}

export type Trust = 'new' | 'contributor' | 'trusted' | 'maintainer';

export interface Session {
  id: number;
  login: string;
  avatar: string;
  /** GitHub account creation time (ISO), for the account-age gate. */
  created: string;
  /** Expiry, seconds since epoch. */
  exp: number;
  /** Set when the caller authenticated with a CLI token (not a browser session). */
  tokenId?: string;
}
