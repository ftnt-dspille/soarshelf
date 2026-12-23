# Upload API (phase 2)

A Cloudflare Worker served on the site's own origin under `/api/*`, so the
site's CSP (`connect-src 'self'`) and same-site session cookies just work.
Types are mirrored in `site/src/lib/api.ts`.

## Flow

```
browser ──POST /api/submissions──► Worker ──► R2 quarantine (private)
                                     │
                                     └─ repository_dispatch {id} ──► GitHub Action
                                                                     │ GET  /api/internal/submissions/:id/file
                                                                     │ soarshelf intake-submission
                                                                     │ publish, or hold for /review
                                                                     └ POST /api/internal/submissions/:id/result
browser ──GET /api/submissions/:id──► status + check report
```

Only the submission **id** crosses into GitHub in the dispatch payload. The
Action fetches everything else from the Worker with a shared secret, so no
user-controlled text is ever interpolated into a workflow.

## Auth

| Route | |
|---|---|
| `GET /api/auth/login?next=/submit` | Redirect to GitHub OAuth (scope: none; public profile only). Sets a short-lived `state` cookie. |
| `GET /api/auth/callback` | Exchanges the code, reads the profile, sets the `session` cookie (HMAC-signed, HttpOnly, Secure, SameSite=Lax, 7 days), redirects to `next`. |
| `POST /api/auth/logout` | Clears the session. |
| `GET /api/me` | `Me` or `401`. |

```ts
interface Me {
  login: string;
  avatarUrl: string;
  trust: 'new' | 'contributor' | 'trusted' | 'maintainer';
  canUpload: boolean;
  reason: string | null;           // why not, e.g. "GitHub account must be 30 days old"
  uploadsToday: number;
  dailyLimit: number;
}
```

## Submissions

`POST /api/submissions`: `multipart/form-data`. From the browser: same-origin only (checked via `Origin`), with the cookie and a `turnstile` token. From the CLI: `Authorization: Bearer <token>` instead (see CLI below), no cookie, no `Origin`, no `turnstile`. The same account, strike, daily-limit and duplicate checks apply to both.

| Field | |
|---|---|
| `file` | `.json` ≤ 2 MB or `.zip` ≤ 20 MB |
| `meta` | JSON string, `SubmissionMeta` |
| `turnstile` | Turnstile token |

```ts
interface SubmissionMeta {
  title: string;                   // 4-80 chars
  summary: string;                 // 10-160 chars
  description: string;             // markdown, ≤ 5000 chars
  useCases: string[];              // 1-3 ids from index.useCases
  tags: string[];                  // ≤ 8, each [a-z0-9-]{2,24}
  version: string;                 // semver-ish, or '' (the package's own version; an update
                                   // without one gets the next patch number)
  changes: string;                 // ≤ 500 chars: changelog note when this updates your item
  minVersion: string | null;
  source: string | null;           // https URL, required for connectors
  enhances: {                     // null when not an enhanced fork of a hub connector
    connector: string;             // the original's machine name, e.g. "aws" (≤ 80)
    version?: string;             // Content Hub version it was branched from (≤ 20)
    changes?: string;             // what the fork changes (≤ 500)
  } | null;
  rightsConfirmed: true;           // "I wrote this or have the right to share it under MIT"
}
```

Responses: `201 { id }`, `400 { error }` (validation), `401`, `403 { error }`
(account too new / suspended), `409 { error, id }` (identical file already
submitted), `413`, `429 { error }` (daily limit).

`GET /api/submissions`: my submissions, newest first: `SubmissionSummary[]`.
`GET /api/submissions/:id`: `Submission` (only the owner, or a maintainer).

```ts
type SubmissionStatus =
  | 'checking'      // queued / Action running
  | 'rejected'      // blocking findings; nothing was published
  | 'in-review'     // held, waiting for a maintainer on /review
  | 'publishing'    // the site is being updated
  | 'published'     // merged
  | 'error';        // pipeline failure; maintainers notified

interface SubmissionSummary {
  id: string; title: string; filename: string; status: SubmissionStatus;
  createdAt: string; updatedAt: string; prUrl: string | null; slug: string | null;
}

interface Submission extends SubmissionSummary {
  meta: SubmissionMeta;
  decision: 'publish' | 'review' | 'reject' | null;
  reasons: string[];
  checks: CheckResult[];           // same shape as the item page
}
```

## CLI sign-in

`soarshelf login` works like `gh auth login`: the browser opens, the user
signs in with GitHub and approves, and the CLI stores a token. It is an RFC 8628
device grant with the site's own sign-in in place of the device page.

```
CLI ──POST /api/cli/device──────────► code pair (device code, ABCD-EFGH)
CLI opens <site>/cli?code=ABCD-EFGH
browser ──GitHub OAuth (if needed)──► /cli shows code, client, scope
browser ──POST /api/cli/device/ABCD-EFGH/approve (cookie, Origin, Turnstile)
CLI ──POST /api/cli/token {deviceCode} (every `interval` s)──► accessToken (once)
CLI ──POST /api/submissions  Authorization: Bearer ...
```

| Route | Auth | |
|---|---|---|
| `POST /api/cli/device` `{client?}` | none, 10/h per address | `201 { deviceCode, userCode, verificationUri, verificationUriComplete, expiresIn: 600, interval: 5 }` |
| `GET /api/cli/device/:code` | none, 30/min per address | `{ userCode, client, scope, status, expiresAt }` or `404`. No secrets. |
| `POST /api/cli/device/:code/approve` `{turnstile}` | cookie + `Origin` + bot check; account must not be suspended | `200`; `409` if already decided; `404` unknown or expired |
| `POST /api/cli/device/:code/deny` | cookie + `Origin` | `200` |
| `POST /api/cli/token` `{deviceCode}` | device code, 120/min per address | `200 { accessToken, tokenType: "Bearer", expiresAt, login }` once, then `400 { error }` |
| `GET /api/cli/whoami` | Bearer | `{ login, trust, canUpload, reason, uploadsToday, dailyLimit, expiresAt }` |
| `POST /api/cli/logout` | Bearer | revokes that token, `200 { ok }` |
| `GET /api/cli/tokens` | cookie | your tokens: `{ id, client, createdAt, expiresAt, lastUsedAt, revokedAt }`, never the secret |
| `POST /api/cli/tokens/:id/revoke` | cookie + `Origin` | owner only; another user's id is `404` |

Poll errors follow RFC 8628: `authorization_pending` (keep polling), `slow_down`
(poll less often; the CLI adds 5 s to its interval), `access_denied` (the user
clicked Deny), `expired_token` (the code ran out after 10 minutes), and
`invalid_grant` (unknown code, or the token was already issued). A rate-limited
poll is `429 { error: "slow_down" }`.

**Token model**

- The token is `sst_` plus 256 random bits. It is returned once, by the poll
  that wins the approval, and the device code is consumed in the same statement,
  so two parallel polls can't mint two tokens.
- Only SHA-256 hashes are stored: of the device code (`cli_devices`) and of the
  token (`cli_tokens`). A database leak yields no usable credential.
- A token belongs to a GitHub account (`github_id`). It is never a broader
  credential: it can upload, check `whoami`, and revoke itself. It can't read
  other submissions or call internal routes.
- Expiry is 90 days from issue. Revocation (site list, or `logout`) is immediate.
- An `Authorization` header that is present but not a live token is `401`. It
  never falls back to a browser cookie.
- Bearer requests bypass the bot check and `Origin` only because a browser can't
  attach an `Authorization` header cross-site. The gate still applies: account
  age, strikes, daily limit, duplicate file.
- Secrets are never logged. Error responses name the reason (`Token revoked`,
  `Token expired`) and never echo the token.

The CLI keeps the token in `SOARSHELF_TOKEN` (wins, never written), the OS
keyring when the optional `keyring` package is installed, or a `0600` file under
`~/.config/soarshelf/`.

## Reports

`POST /api/reports` `{ slug, reason }` (signed in). One report per user per
item. Three distinct reports flag the item for a maintainer (GitHub issue).

## Reviews (maintainers, browser session only)

An upload that needs a person's look is stored and waits. Other accounts get `404` on all of these.

| Route | |
|---|---|
| `GET /api/reviews` | Uploads waiting, oldest first: who, title, reasons, check report. |
| `GET /api/reviews/:id/changes` | `{files: [{path, status, added, removed, diff, note}]}` against the published version. |
| `POST /api/reviews/:id` `{action: "approve" \| "reject", note}` | Approve starts the publish. Reject needs a note, which the uploader sees. `409` when it was already decided. |

## Catalogue (public, read only)

| Route | |
|---|---|
| `GET /api/catalog` | The live state: every item with its version and archive SHA-256, and who published last. |
| `GET /api/catalog/versions/:folder/:slug` | Every published version of one item, newest first. |
| `GET /api/catalog/sources` | Every version of every item (for the backup). |
| `GET /api/catalog/sources/:sha` | One item's folder as a `.tar.gz`. Held uploads are not served. |

## Internal (Action → Worker)

Authenticated with `Authorization: Bearer $INTERNAL_TOKEN`. Not callable
from browsers (no CORS, token never leaves Worker secrets / Actions secrets).

| Route | |
|---|---|
| `GET /api/internal/submissions/:id` | `{ id, login, githubId, filename, meta }` |
| `GET /api/internal/submissions/:id/file` | the quarantined bytes |
| `POST /api/internal/submissions/:id/result` | `{ status, decision, reasons, checks, prUrl, slug, strike }` |

## Abuse controls

| Control | Value |
|---|---|
| GitHub account age | ≥ 30 days |
| Turnstile | every browser upload and CLI approval (CLI uploads use the token, see CLI sign-in) |
| CLI tokens | 90-day expiry, revocable, hash-only storage, same gate as the browser |
| CLI rate limits | device start 10/h per address and 200/day in total, lookup 30/min, poll 120/min, per client address (D1 fixed window `rate_limits`) |
| Daily uploads | `new` 3, others 20 |
| Duplicate file (sha256) | rejected with the existing id |
| Strikes | +1 for a reject on secrets or copyright; 2 strikes = uploads suspended |
| Quarantine | Deleted when intake reports a result, by a daily sweep after 24 h, and by a 30-day bucket lifecycle rule. At most 1 GiB held at once; 10 submissions a day in total (`docs/cost.md`) |
