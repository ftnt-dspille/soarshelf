import type { Env, Session } from './env';
import { HttpError, json, nowIso, randomHex, requireSameOrigin, sha256Hex } from './http';
import { requireSession } from './session';
import { bearerSession } from './cli';
import { looksLikeJwt, oidcSession, type Publisher } from './oidc';
import { verifyTurnstile } from './turnstile';
import { dailyLimit, gate, trustOf } from './trust';
import { MAX_ZIP, checkFile, cleanFilename, validateMeta } from './validate';
import { dispatchSubmission } from './github';
import { assertUploadCapacity, releaseQuarantine, requireUploadsEnabled, quarantineKey, reserveQuarantine } from './guards';

export const ID = /^[0-9a-f]{32}$/;
export const STATUSES = ['checking', 'rejected', 'in-review', 'publishing', 'published', 'error'] as const;

interface Row {
  id: string;
  github_id: number;
  login: string;
  filename: string;
  meta_json: string;
  status: string;
  decision: string | null;
  reasons_json: string;
  checks_json: string;
  pr_url: string | null;
  slug: string | null;
  created_at: string;
  updated_at: string;
}

function summary(r: Row) {
  const meta = JSON.parse(r.meta_json) as { title: string };
  return {
    id: r.id,
    title: meta.title,
    filename: r.filename,
    status: r.status,
    createdAt: r.created_at,
    updatedAt: r.updated_at,
    prUrl: r.pr_url,
    slug: r.slug
  };
}

export async function create(req: Request, env: Env): Promise<Response> {
  requireUploadsEnabled(env);
  // A CLI token replaces the browser's cookie + Origin + bot check. Everything
  // else (account age, strikes, daily limit, quarantine) is identical.
  // A GitHub Actions OIDC token (trusted publishing) is a JWT; a CLI token is not.
  const auth = req.headers.get('authorization') ?? '';
  const jwt = /^Bearer (\S+)$/.exec(auth)?.[1];
  let publisher: Publisher | null = null;
  let bearer: Session | null = null;
  if (jwt && looksLikeJwt(jwt)) {
    const o = await oidcSession(jwt, env);
    bearer = o.session;
    publisher = o.publisher;
  } else bearer = await bearerSession(req, env);
  let s: Session;
  if (bearer) s = bearer;
  else {
    requireSameOrigin(req, env);
    s = await requireSession(req, env);
  }

  // Cheapest refusals first: who you are, then how big, then the bot check.
  const g = await gate(env, s);
  if (!g.canUpload) throw new HttpError(g.reason?.startsWith('Daily') ? 429 : 403, g.reason ?? 'Uploads not allowed');
  await assertUploadCapacity(env);
  // Without a declared length formData() would buffer the whole body before
  // any size check. Browsers always send one for a multipart upload.
  const declared = Number(req.headers.get('content-length'));
  if (!declared) throw new HttpError(411, 'Upload must declare its length');
  if (declared > MAX_ZIP + 256 * 1024) throw new HttpError(413, 'File is too large');

  const form = await req.formData().catch(() => null);
  if (!form) throw new HttpError(400, 'Expected a multipart form');
  const file = form.get('file');
  const metaRaw = form.get('meta');
  const token = form.get('turnstile');
  if (!(file instanceof File) || typeof metaRaw !== 'string' || (!bearer && typeof token !== 'string'))
    throw new HttpError(400, 'Missing file, details or bot check');

  if (!bearer) {
    const botError = await verifyTurnstile(env, token as string, req.headers.get('cf-connecting-ip'));
    if (botError) throw new HttpError(403, botError);
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(metaRaw);
  } catch {
    throw new HttpError(400, 'Listing details are not valid JSON');
  }
  const meta = validateMeta(parsed);
  if (!meta.ok) throw new HttpError(400, meta.error);

  const bytes = await file.arrayBuffer();
  const kind = checkFile(file.name, bytes);
  if (!kind.ok) throw new HttpError(bytes.byteLength > MAX_ZIP ? 413 : 400, kind.error);

  const sha = await sha256Hex(bytes);
  const dupe = await env.DB.prepare('SELECT id FROM submissions WHERE sha256 = ?').bind(sha).first<{ id: string }>();
  if (dupe) throw new HttpError(409, 'This exact file has already been submitted', { id: dupe.id });

  const id = randomHex();
  const filename = cleanFilename(file.name);
  const now = nowIso();
  // Global caps (daily count, quarantine bytes) are reserved before anything is
  // written. Every failure below hands the reservation back.
  const undo = await reserveQuarantine(env, id, bytes.byteLength, now);
  // Reserve the row first, in one statement that also counts today's uploads:
  // D1 runs each statement atomically, so parallel requests can't all slip
  // under the limit between gate() and here.
  let ins: D1Result;
  try {
    ins = await env.DB.prepare(
      `INSERT INTO submissions (id, github_id, login, filename, size, sha256, meta_json, status, created_at, updated_at)
       SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7, 'checking', ?8, ?8
       WHERE (SELECT COUNT(*) FROM submissions WHERE github_id = ?2 AND created_at >= ?9) < ?10`
    )
      .bind(id, s.id, s.login, filename, bytes.byteLength, sha, JSON.stringify(publisher ? { ...meta.value, publisher } : meta.value), now,
            now.slice(0, 10), dailyLimit(g.trust))
      .run();
  } catch (e) {
    await undo();
    // The same file uploaded twice at once: the UNIQUE(sha256) loser lands here.
    if (/UNIQUE/i.test(String(e))) throw new HttpError(409, 'This exact file has already been submitted');
    throw e;
  }
  if (!ins.meta.changes) {
    await undo();
    throw new HttpError(429, `Daily limit reached (${dailyLimit(g.trust)} uploads). Try again tomorrow.`);
  }

  // Private bucket, never served. The intake result deletes the object; a daily
  // cron sweeps any that outlive it, and a lifecycle rule is the backstop (docs/cost.md).
  try {
    await env.QUARANTINE.put(quarantineKey(id), bytes, {
      httpMetadata: { contentType: 'application/octet-stream' },
      customMetadata: { filename, login: s.login, sha256: sha }
    });
  } catch (e) {
    await undo();
    await env.DB.prepare('DELETE FROM submissions WHERE id = ?').bind(id).run();
    throw e;
  }

  try {
    if (env.GITHUB_APP_ID) await dispatchSubmission(env, id);
    else if (env.DEV_LOGIN !== '1') throw new Error('GitHub App is not configured');
  } catch (e) {
    console.error('dispatch failed', id, e);
    await env.DB.prepare(`UPDATE submissions SET status = 'error', updated_at = ? WHERE id = ?`).bind(nowIso(), id).run();
    await releaseQuarantine(env, id).catch((err) => console.error('quarantine release failed', id, err));
  }
  return json({ id }, 201);
}

export async function list(req: Request, env: Env): Promise<Response> {
  const s = await requireSession(req, env);
  const { results } = await env.DB.prepare(
    'SELECT * FROM submissions WHERE github_id = ? ORDER BY created_at DESC LIMIT 100'
  )
    .bind(s.id)
    .all<Row>();
  return json(results.map(summary));
}

async function canSee(env: Env, s: Session, r: Row): Promise<boolean> {
  return r.github_id === s.id || (await trustOf(env, s)) === 'maintainer';
}

export async function get(req: Request, env: Env, id: string): Promise<Response> {
  const s = await requireSession(req, env);
  if (!ID.test(id)) throw new HttpError(404, 'Not found');
  const r = await env.DB.prepare('SELECT * FROM submissions WHERE id = ?').bind(id).first<Row>();
  // Same 404 for "missing" and "not yours": ids aren't an oracle.
  if (!r || !(await canSee(env, s, r))) throw new HttpError(404, 'Not found');
  return json({
    ...summary(r),
    meta: JSON.parse(r.meta_json),
    decision: r.decision,
    reasons: JSON.parse(r.reasons_json),
    checks: JSON.parse(r.checks_json)
  });
}
