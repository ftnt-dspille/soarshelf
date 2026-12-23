import type { Env, Session } from './env';
import { HttpError, json, nowIso, requireSameOrigin } from './http';
import { requireSession } from './session';
import { trustOf } from './trust';
import { ID } from './submissions';
import { blobKey } from './catalog';
import { dispatchDecision } from './github';

/** The review page's API: uploads that wait for a maintainer. Browser sessions only, never a CLI token. */
async function requireMaintainer(req: Request, env: Env): Promise<Session> {
  const s = await requireSession(req, env);
  // Same answer as an unknown route: other accounts don't learn what is waiting.
  if ((await trustOf(env, s)) !== 'maintainer') throw new HttpError(404, 'Not found');
  return s;
}

/** GET /api/reviews: what is waiting, oldest first. */
export async function list(req: Request, env: Env): Promise<Response> {
  await requireMaintainer(req, env);
  const { results } = await env.DB.prepare(
    `SELECT id, login, filename, size, meta_json, reasons_json, checks_json, slug, created_at FROM submissions
     WHERE status = 'in-review' AND held_sha IS NOT NULL ORDER BY created_at LIMIT 100`
  ).all<{ id: string; login: string; filename: string; size: number; meta_json: string; reasons_json: string; checks_json: string; slug: string | null; created_at: string }>();
  return json(
    results.map((r) => {
      const meta = JSON.parse(r.meta_json) as { title: string; summary?: string; version?: string; changes?: string };
      return {
      id: r.id,
      login: r.login,
      filename: r.filename,
      size: r.size,
      title: meta.title,
      summary: meta.summary ?? '',
      version: meta.version ?? '',
      changes: meta.changes ?? '',
      reasons: JSON.parse(r.reasons_json) as string[],
      checks: JSON.parse(r.checks_json) as unknown[],
      slug: r.slug,
      createdAt: r.created_at
      };
    })
  );
}

/** GET /api/reviews/<id>/changes: the file-by-file changes the check job wrote (pipeline review.py). */
export async function changes(req: Request, env: Env, id: string): Promise<Response> {
  await requireMaintainer(req, env);
  if (!ID.test(id)) throw new HttpError(404, 'Not found');
  const r = await env.DB.prepare('SELECT review_sha FROM submissions WHERE id = ?1').bind(id).first<{ review_sha: string | null }>();
  const obj = r?.review_sha ? await env.CATALOG.get(blobKey(r.review_sha)) : null;
  if (!obj) throw new HttpError(404, 'Not found');
  return new Response(obj.body, {
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff' }
  });
}

/** POST /api/reviews/<id> {action: approve|reject, note}. */
export async function decide(req: Request, env: Env, id: string): Promise<Response> {
  requireSameOrigin(req, env);
  const s = await requireMaintainer(req, env);
  if (!ID.test(id)) throw new HttpError(404, 'Not found');
  const b = (await req.json().catch(() => null)) as { action?: unknown; note?: unknown } | null;
  const note = typeof b?.note === 'string' ? b.note.trim().slice(0, 500) : '';
  if (b?.action !== 'approve' && b?.action !== 'reject') throw new HttpError(400, 'Approve or reject');
  if (b.action === 'reject' && !note) throw new HttpError(400, 'Say why, so the uploader can fix it');

  const status = b.action === 'approve' ? 'publishing' : 'rejected';
  // The status check is part of the update, so two clicks can't publish twice.
  const done = await env.DB.prepare(
    `UPDATE submissions SET status = ?1, reviewed_by = ?2, review_note = ?3, updated_at = ?4
     ${b.action === 'reject' ? ", reasons_json = json_array('Not accepted: ' || ?3)" : ''}
     WHERE id = ?5 AND status = 'in-review' AND held_sha IS NOT NULL`
  )
    .bind(status, s.login, note, nowIso(), id)
    .run();
  if (!done.meta.changes) throw new HttpError(409, 'This upload is no longer waiting for a review');
  if (b.action === 'approve') {
    try {
      if (env.GITHUB_APP_ID) await dispatchDecision(env, id, 'approved');
      else if (env.DEV_LOGIN !== '1') throw new Error('GitHub App is not configured');
    } catch (e) {
      console.error('approve dispatch failed', id, e);
      await env.DB.prepare(`UPDATE submissions SET status = 'in-review', updated_at = ?1 WHERE id = ?2`).bind(nowIso(), id).run();
      throw new HttpError(502, 'Could not start publishing. Try again.');
    }
  } else if (env.GITHUB_APP_ID) {
    await dispatchDecision(env, id, 'rejected').catch((e) => console.error('reject dispatch failed', id, e));
  }
  return json({ status });
}
