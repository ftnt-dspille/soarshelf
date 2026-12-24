import type { Env } from './env';
import { HttpError, json, nowIso, randomHex } from './http';
import { numVar } from './guards';
import { requireInternal } from './internal';

/**
 * The published catalogue (docs/storage.md): content-addressed files in R2, and in D1 the list of published
 * states ("snapshots") with a pointer to the live one. The publish Action writes through the internal routes;
 * the site's Pages Functions read R2 and D1 directly.
 */

export const DEFAULT_CATALOG_MAX_BYTES = 8 * 1024 ** 3; // of R2's free 10 GB; the quarantine has its own 1 GiB cap
/** Built sites older than this many snapshots are deleted. Item sources are kept for good. */
export const KEEP_SITES = 20;
const MAX_BLOB = 25 * 1024 * 1024;
const MAX_SHAS = 10_000;

const SHA = /^[0-9a-f]{64}$/;
const COMMIT = /^[0-9a-f]{40}$/;
const ITEM = /^(playbooks|solution-packs|connectors|widgets)\/[a-z0-9][a-z0-9-]{0,80}$/;
const LOGIN = /^[A-Za-z0-9-]{1,39}(\[bot\])?$/;
const ACTIONS = new Set(['import', 'add', 'update', 'edit', 'remove', 'rollback', 'code']);

export const blobKey = (sha: string) => `b/${sha}`;
export const catalogMaxBytes = (env: Env) => numVar(env.CATALOG_MAX_BYTES, DEFAULT_CATALOG_MAX_BYTES);

interface Snapshot {
  id: number;
  parent: number;
  action: string;
  slug: string | null;
  version: string | null;
  by_login: string;
  note: string;
  content_json: string;
  site_sha: string;
  code_commit: string;
  created_at: string;
}

const view = (s: Snapshot) => ({
  id: s.id,
  parent: s.parent,
  action: s.action,
  slug: s.slug,
  version: s.version,
  by: s.by_login,
  note: s.note,
  content: JSON.parse(s.content_json) as Record<string, { sha: string; version: string }>,
  site: s.site_sha,
  code: s.code_commit,
  createdAt: s.created_at
});

const liveRow = (env: Env) =>
  env.DB.prepare('SELECT s.* FROM catalog_live l JOIN catalog_snapshots s ON s.id = l.snapshot_id').first<Snapshot>();

function shaList(v: unknown): string[] {
  if (!Array.isArray(v) || v.length > MAX_SHAS || !v.every((x) => typeof x === 'string' && SHA.test(x)))
    throw new HttpError(400, 'Bad file list');
  return [...new Set(v as string[])];
}

async function missingOf(env: Env, shas: string[]): Promise<string[]> {
  const { results } = await env.DB.prepare(
    'SELECT value AS sha FROM json_each(?1) WHERE value NOT IN (SELECT sha FROM catalog_blobs)'
  )
    .bind(JSON.stringify(shas))
    .all<{ sha: string }>();
  return results.map((r) => r.sha);
}

// --- public, read only: what is published, for CI builds and backups -------------------------------

/** GET /api/catalog: the live state. Everything in it is already public on the site. */
export async function current(_req: Request, env: Env): Promise<Response> {
  const s = await liveRow(env);
  if (!s) throw new HttpError(404, 'Nothing is published yet');
  return json(view(s));
}

/** GET /api/catalog/versions/<folder>/<slug>: every published source of one item, newest first. */
export async function versions(_req: Request, env: Env, item: string): Promise<Response> {
  if (!ITEM.test(item)) throw new HttpError(404, 'Not found');
  const { results } = await env.DB.prepare(
    `SELECT version, sha, snapshot_id AS snapshot, published_at AS publishedAt FROM catalog_versions
     WHERE item = ?1 ORDER BY snapshot_id DESC LIMIT 200`
  )
    .bind(item)
    .all();
  return json(results);
}

/** GET /api/catalog/sources/<sha>: one published item's source archive. Held uploads are not served here. */
export async function source(_req: Request, env: Env, sha: string): Promise<Response> {
  if (!SHA.test(sha)) throw new HttpError(404, 'Not found');
  const known = await env.DB.prepare('SELECT 1 AS x FROM catalog_versions WHERE sha = ?1 LIMIT 1').bind(sha).first();
  if (!known) throw new HttpError(404, 'Not found');
  return stored(env, sha, 'public, max-age=31536000, immutable');
}

/** GET /api/catalog/sources: every published source ever, for the nightly backup. */
export async function sources(_req: Request, env: Env): Promise<Response> {
  const { results } = await env.DB.prepare(
    'SELECT item, version, sha, published_at AS publishedAt FROM catalog_versions ORDER BY item, snapshot_id'
  ).all();
  return json(results);
}

async function stored(env: Env, sha: string, cache: string): Promise<Response> {
  const obj = await env.CATALOG.get(blobKey(sha));
  if (!obj) throw new HttpError(404, 'Not found');
  return new Response(obj.body, {
    headers: {
      'content-type': 'application/octet-stream',
      'content-disposition': 'attachment',
      'cache-control': cache,
      'x-content-type-options': 'nosniff'
    }
  });
}

// --- internal: the publish Action -----------------------------------------------------------------

/** GET /api/internal/catalog/blobs/<sha>: any stored file, held uploads included. */
export async function getBlob(req: Request, env: Env, sha: string): Promise<Response> {
  requireInternal(req, env);
  if (!SHA.test(sha)) throw new HttpError(404, 'Not found');
  return stored(env, sha, 'no-store');
}

/** POST /api/internal/catalog/missing {shas}: which of these files still have to be uploaded. */
export async function missing(req: Request, env: Env): Promise<Response> {
  requireInternal(req, env);
  const b = (await req.json().catch(() => null)) as { shas?: unknown } | null;
  return json({ missing: await missingOf(env, shaList(b?.shas)) });
}

/** PUT /api/internal/catalog/blobs/<sha>: store one file. R2 refuses it when the bytes don't match the name. */
export async function putBlob(req: Request, env: Env, sha: string): Promise<Response> {
  requireInternal(req, env);
  if (!SHA.test(sha)) throw new HttpError(400, 'Bad file name');
  const bytes = Number(req.headers.get('content-length'));
  if (!Number.isInteger(bytes) || bytes < 1 || !req.body) throw new HttpError(411, 'File must declare its length');
  if (bytes > MAX_BLOB) throw new HttpError(413, 'File is too large');

  // The hard cap: room is reserved in one statement before anything is written.
  // catalog_usage is the stored total, kept by triggers (migration 0006): summing catalog_blobs here cost one
  // row read per stored file, for every file of a publish.
  const cap = catalogMaxBytes(env);
  const ins = await env.DB.prepare(
    `INSERT INTO catalog_blobs (sha, bytes, created_at)
     SELECT ?1, ?2, ?3 WHERE (SELECT bytes FROM catalog_usage) + ?2 <= ?4
     ON CONFLICT (sha) DO NOTHING`
  )
    .bind(sha, bytes, nowIso(), cap)
    .run();
  if (!ins.meta.changes) {
    const have = await env.DB.prepare('SELECT 1 AS x FROM catalog_blobs WHERE sha = ?1').bind(sha).first();
    if (have) return json({ ok: true, stored: false });
    throw new HttpError(507, `Catalogue storage is full (cap ${cap} bytes)`);
  }
  try {
    await env.CATALOG.put(blobKey(sha), req.body, { sha256: sha });
  } catch (e) {
    await env.DB.prepare('DELETE FROM catalog_blobs WHERE sha = ?1').bind(sha).run();
    console.error('catalog put failed', sha, e);
    throw new HttpError(400, 'File could not be stored (does it match its SHA-256?)');
  }
  return json({ ok: true, stored: true }, 201);
}

/**
 * POST /api/internal/catalog/snapshots: publish a state. `parent` must be the live snapshot the caller started
 * from, so two publishes can't overwrite each other: the second gets 409 and starts again.
 */
export async function publish(req: Request, env: Env): Promise<Response> {
  requireInternal(req, env);
  const b = (await req.json().catch(() => null)) as Record<string, unknown> | null;
  const text = (v: unknown, max: number) => (typeof v === 'string' ? v.slice(0, max) : '');
  if (!b || !Number.isInteger(b.parent) || !ACTIONS.has(b.action as string)) throw new HttpError(400, 'Bad snapshot');
  const site = text(b.site, 64);
  const by = text(b.by, 60);
  const code = text(b.code, 40);
  if (!SHA.test(site) || !LOGIN.test(by) || !COMMIT.test(code)) throw new HttpError(400, 'Bad snapshot');

  const content = b.content as Record<string, { sha?: unknown; version?: unknown }> | null;
  if (!content || typeof content !== 'object' || Array.isArray(content)) throw new HttpError(400, 'Bad content list');
  const items = Object.entries(content).map(([item, v]) => {
    if (!ITEM.test(item) || typeof v?.sha !== 'string' || !SHA.test(v.sha) || typeof v.version !== 'string')
      throw new HttpError(400, `Bad item ${item.slice(0, 100)}`);
    return { item, sha: v.sha, version: v.version.slice(0, 40) };
  });
  if (!items.length) throw new HttpError(400, 'A snapshot with no items is refused');
  const siteShas = shaList(b.siteFiles);
  const gone = await missingOf(env, [...new Set([site, ...siteShas, ...items.map((i) => i.sha)])]);
  if (gone.length) throw new HttpError(409, `${gone.length} file(s) are not stored`, { missing: gone.slice(0, 50) });

  const now = nowIso();
  const contentJson = JSON.stringify(Object.fromEntries(items.map((i) => [i.item, { sha: i.sha, version: i.version }])));
  // One transaction. Every statement after the first acts only when this call's own insert happened.
  const token = randomHex();
  const mine = '(SELECT id FROM catalog_snapshots WHERE token = ?1)';
  const res = await env.DB.batch<{ id: number }>([
    env.DB.prepare(
      `INSERT INTO catalog_snapshots (token, parent, action, slug, version, by_login, note, content_json, site_sha, code_commit, created_at)
       SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11 WHERE (SELECT snapshot_id FROM catalog_live) = ?2 RETURNING id`
    ).bind(token, b.parent, b.action, text(b.slug, 81) || null, text(b.version, 40) || null, by, text(b.note, 500), contentJson, site, code, now),
    env.DB.prepare(`UPDATE catalog_live SET snapshot_id = ${mine} WHERE ${mine} IS NOT NULL`).bind(token),
    env.DB.prepare(
      `INSERT INTO catalog_versions (item, sha, version, snapshot_id, published_at)
       SELECT j.key, j.value ->> 'sha', j.value ->> 'version', ${mine}, ?3 FROM json_each(?2) j WHERE ${mine} IS NOT NULL
       ON CONFLICT (item, sha) DO NOTHING`
    ).bind(token, contentJson, now),
    env.DB.prepare(
      `UPDATE catalog_blobs SET last_site = ${mine} WHERE sha IN (SELECT value FROM json_each(?2)) AND ${mine} IS NOT NULL`
    ).bind(token, JSON.stringify([site, ...siteShas]))
  ]);
  const id = res[0].results[0]?.id;
  if (!id) throw new HttpError(409, 'Something else was published meanwhile. Start again from the live state.');
  return json({ id }, 201);
}

/**
 * Cron: delete files no kept state needs. Never touched: item sources, uploads waiting for review, the newest
 * KEEP_SITES built sites, and anything younger than a day (a publish that is still uploading).
 */
export async function sweepCatalog(env: Env, nowMs = Date.now()): Promise<number> {
  const { results } = await env.DB.prepare(
    `SELECT sha FROM catalog_blobs b
     WHERE created_at < ?1
       AND (last_site IS NULL OR last_site <= (SELECT snapshot_id FROM catalog_live) - ?2)
       AND NOT EXISTS (SELECT 1 FROM catalog_versions v WHERE v.sha = b.sha)
       AND NOT EXISTS (SELECT 1 FROM submissions s WHERE s.status IN ('in-review', 'publishing') AND b.sha IN (s.held_sha, s.review_sha))
     LIMIT 1000`
  )
    .bind(new Date(nowMs - 86_400_000).toISOString(), KEEP_SITES)
    .all<{ sha: string }>();
  if (!results.length) return 0;
  const shas = results.map((r) => r.sha);
  // R2 first, then the ledger: a failed delete leaves the rows for the next night.
  await env.CATALOG.delete(shas.map(blobKey));
  await env.DB.prepare('DELETE FROM catalog_blobs WHERE sha IN (SELECT value FROM json_each(?1))').bind(JSON.stringify(shas)).run();
  return shas.length;
}
