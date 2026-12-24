# Cost guards

The site is meant to stay inside the free tiers even under abuse. This page lists every
billable resource the Worker, the Pages Functions and the Actions use, the worst case
under the current limits, and the guard that holds it. Limits are defaults in
`worker/wrangler.toml` `[vars]` (or the Pages project's variables); change them there.

Free-tier figures are from Cloudflare's published limits (Workers, D1, R2, Pages) as of
2026-12. Recheck them when the plan changes.

## Resource table

Per day unless noted. "Worst case" is what the guards allow, not what we expect.

| Resource | Free limit | Our worst case with current limits | Guard |
|---|---|---|---|
| Workers requests (Worker and Pages Functions share one quota) | 100k/day, then hard-fail (Error 1027); no bill | Per-address limits alone allow about 172k/day from one address (poll 120/min). Refused requests still count. | Per-address D1 limits (device start 10/h, lookup 30/min, poll 120/min, report 20/h), the global sign-in cap (200/day), and the kill switch. **Not sufficient alone**: see "Owner settings" for a WAF rate-limit rule. |
| Pages Functions (`/api/*` proxy, downloads, pages served from storage) | Counted in the Workers quota above | Every request except the site's own code files (`/_app/*`, excluded in `static/_routes.json`). Browsers keep icons for a day (`static/_headers`). | `COUNT_DOWNLOADS=false` stops the D1 write per download. Past the daily quota Cloudflare can serve the last deployment's files instead (Pages project > Settings > Functions > Fail open). |
| D1 rows written | 100k/day, then hard-fail; no bill | Submissions: about 6 writes each, 40/day = about 240. Sign-in starts: 200/day = about 1,000. Polls: one write per pending device per minute, plus one rate-limit write per allowed poll (up to 120/min per address). Downloads: one write per counted package download, unlimited. | Submission cap; global sign-in cap; read-first rate limiter (refused requests write nothing); poll writes throttled to once a minute; `COUNT_DOWNLOADS=false`. Residual: a single address at the poll limit can spend about 170k writes/day, and downloads are uncapped. |
| D1 rows written by publishing | Same 100k/day | About 1,000 per publish (about 10 new files, plus marking the 935 files the new site uses). At 40 publishes a day that is 40k. A change to the site code replaces every page: about 1,500. | Daily submission cap (40). |
| D1 rows read | 5M/day | Hundreds of thousands at most under abuse (reads are cheap per request). | Same limits as above. |
| D1 rows read by `GET /api/popular` | Same 5M/day | About 4,300 per uncached answer. The home page asks once a day per browser, and the answer is kept a day in Cloudflare's cache. | The two caches; it only reads the last 90 days. |
| D1 rows read by publishing | Same 5M/day | A few thousand per publish, plus a few per uploaded file. An upload must never scan a whole table: publishing once added up every stored file for every upload, about 500k rows per publish. | `catalog_usage` holds the stored total, kept by triggers; a test bounds the rows read per upload. |
| D1 storage | 5 GB | Under 10 MB: quarantine ledger is bounded by the byte cap, rate-limit rows are pruned per key, the rest grows with real content only. | Byte cap; daily sweep. |
| R2 Class A ops (PUT, copy, list) | 1M/month, then billed when a card is on file | Quarantine PUT only after the reservation: at most 40/day, about 1,200/month. | Daily submission cap; reservation before the write. |
| R2 Class B ops (GET, HEAD) | 10M/month, then billed | Internal file reads: at most 40/day, about 1,200/month. DELETE is free. | Daily submission cap. |
| R2 storage | 10 GB-month, then billed | Quarantine holds at most 1 GiB at once (ledger-enforced), and objects are deleted at intake or by the daily sweep, so at most about 1 GB-month per day of stale data. | `QUARANTINE_MAX_BYTES` (1 GiB); `QUARANTINE_STALE_HOURS` (24); 30-day lifecycle rule as backstop. |
| R2 catalogue storage | Same 10 GB-month | At most 8 GiB, plus 1 GiB of quarantine. Now about 0.1 GB. | `CATALOG_MAX_BYTES`, reserved in D1 before each write. |
| R2 catalogue operations | Same 1M writes and 10M reads a month | About 10 writes per publish: 40 a day is 12k a month. A change to the site code writes about 150. One read per page or file view, so at most the 100k/day request quota: 3M a month. | Daily submission cap; the Workers request quota. |
| Pages builds (one per push to `main`) | 500/month; Direct Upload may or may not count (unverified, see below) | Current: 82 pushes to `main` in the last 30 days. Submissions make none after the switch to storage. | `ci.yml` deploys every push to `main` (no path filter). |
| Cron triggers | 5 per account | 1 (daily sweep). | n/a |
| Turnstile | No charge on the free plan (verify on the dashboard) | One siteverify per browser upload or CLI approval; bounded by the submission cap and per-address limits. | Kill switch and caps are checked before the Turnstile call on uploads. |
| GitHub Actions | Free for public repositories | One `submission` run per accepted or rejected intake, at most 40/day. CI runs per PR and per push. | Daily submission cap. |
| GitHub API (App token, dispatch, issues) | 5,000 requests/hour per installation | At most a few per submission, plus one issue per reported item at 3 reports. | Daily submission cap; report limit per address. |

## What each guard does

- `UPLOADS_ENABLED` (default `true`): anything other than `true` (after trimming and
  lowercasing) pauses submissions, the CLI sign-in start, lookup, approve, deny and token
  poll. The refusal is a 503 and happens before any D1 or R2 write. Token revocation,
  whoami and logout still work.
- `DAILY_SUBMISSION_CAP` (default 40, per UTC day, all accounts): once spent, a submission
  gets 503 `Uploads are paused` before the body is read and before any R2 write. The
  reservation is an atomic conditional upsert, so parallel uploads cannot overshoot.
- `QUARANTINE_MAX_BYTES` (default 1 GiB): table `quarantine` records each object's bytes;
  an upload reserves its bytes atomically before the R2 write, and a refused reservation
  is 503. Any failure after the reservation hands the slot and the bytes back.
- Quarantine cleanup: every intake result (`rejected`, `in-review`, `publishing`, `error`,
  `published`) deletes the object and its ledger row. A failed dispatch deletes it at once.
  The daily cron (`scheduled`, 04:17 UTC) deletes anything older than
  `QUARANTINE_STALE_HOURS`. The R2 lifecycle rule (30 days) is the backstop.
- D1 write budget: `hit()` reads the counter first and refuses over-limit requests with
  no write; only allowed requests upsert. The CLI poll writes `last_poll_at` at most once a
  minute for a pending device. `slow_down` for a too-fast poll is answered with no write;
  the server no longer bumps the interval, since the CLI adds 5 s itself (RFC 8628).
  Global sign-in cap: 200 starts per UTC day.
- Reports: 20 per address per hour, checked before the write.
- Download counting: `COUNT_DOWNLOADS=false` on the Pages project skips the D1 write; files
  are still served.

## Pages builds: content-only merges

After the switch to storage (`docs/storage.md`) publishing an item makes no Pages deployment; only site code does.
Before it:

`ci.yml` deploys on every push to `main`. A content-only merge needs a deploy (the site is
built from `content/`), so it is not waste. Docs-only and `.github`-only merges also deploy,
which is wasted but harmless. We did not add a path filter for the deploy step: with
`cancel-in-progress: true`, a docs-only push could cancel an in-flight content deploy and
then skip its own deploy, leaving the content unpublished. Fixing that needs deploy-state
tracking, so it is left as a follow-up. The concurrency group already collapses bursts of
merges into at most one running and one queued deploy.

## Not done (and why)

- Per-address poll limit on Cloudflare's rate-limiting binding (no D1 writes): not verified
  on the free plan.
- Pages build quota for Direct Upload: Cloudflare's limits page lists 500 builds a month
  but does not say whether Direct Upload deployments count. We budget as if they do.

## Owner settings (dashboard, not in code)

1. Billing: set a notification or budget alert on the account, and confirm the Workers plan
   is **Free** (Workers & Pages > Plans). R2 bills overage once a card is on file, so
   confirm R2 usage is below the free tier.
2. R2: confirm the 30-day lifecycle rule on `soarshelf-quarantine` (`docs/deploy.md` section 4).
   If it is missing, add it with `wrangler r2 bucket lifecycle add soarshelf-quarantine expire-30d --expire-days 30`
   (the same command as `docs/deploy.md`).
3. WAF: add a rate-limiting rule on `/api/cli/*` and `/downloads/*` (per address, e.g.
   60/minute), if your plan includes one. This is the only guard against Workers quota
   exhaustion by one address.
4. Pages project variables: `COUNT_DOWNLOADS` (set `false` to stop download counting) and
   the Worker's `UPLOADS_ENABLED` (set `false` to pause everything without a redeploy, via the
   Worker's dashboard variables).
5. Keep `DAILY_SUBMISSION_CAP` at or below 10 unless the Pages build budget is confirmed.
6. Deploy order: `pnpm run migrate:remote` (migration 0004 creates the `quarantine` ledger)
   before `pnpm run deploy`. Objects uploaded before the deploy have no ledger row, so the sweep
   skips them; the 30-day lifecycle rule removes them.
