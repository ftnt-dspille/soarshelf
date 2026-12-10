import type { Env } from './env';
import { HttpError } from './http';

/**
 * Cost guards (docs/cost.md). Every free-tier resource the Worker touches has
 * a ceiling here, and each ceiling is checked before the write it protects.
 */

export const DEFAULT_DAILY_SUBMISSION_CAP = 10;
export const DEFAULT_QUARANTINE_MAX_BYTES = 1024 * 1024 * 1024; // 1 GiB
export const DEFAULT_QUARANTINE_STALE_HOURS = 24;

/** Kill switch. Unset means on; any value other than "true" (after trimming, any case) means off. */
export function uploadsEnabled(env: Env): boolean {
  return env.UPLOADS_ENABLED === undefined || env.UPLOADS_ENABLED.trim().toLowerCase() === 'true';
}

export function requireUploadsEnabled(env: Env, message = 'Uploads are paused. Try again later.'): void {
  if (!uploadsEnabled(env)) throw new HttpError(503, message);
}

/** A numeric var, or the default when it is missing or not a non-negative integer. */
export function numVar(raw: string | undefined, fallback: number): number {
  if (raw === undefined || !/^\d+$/.test(raw.trim())) return fallback;
  return Number(raw.trim());
}

export const dailySubmissionCap = (env: Env) => numVar(env.DAILY_SUBMISSION_CAP, DEFAULT_DAILY_SUBMISSION_CAP);
export const quarantineMaxBytes = (env: Env) => numVar(env.QUARANTINE_MAX_BYTES, DEFAULT_QUARANTINE_MAX_BYTES);
export const quarantineStaleHours = (env: Env) => numVar(env.QUARANTINE_STALE_HOURS, DEFAULT_QUARANTINE_STALE_HOURS);

const PAUSED = 'Uploads are paused. Try again later.';
const dayBucket = () => Math.floor(Date.now() / 1000 / 86_400);
const DAILY_KEY = 'global:submissions';
export const quarantineKey = (id: string) => `q/${id}`;

/**
 * Read-only pre-check, before the body is read or Turnstile is called: refuses
 * outright when the daily count is full or the quarantine is already at its byte cap.
 */
export async function assertUploadCapacity(env: Env): Promise<void> {
  const cap = dailySubmissionCap(env);
  const maxBytes = quarantineMaxBytes(env);
  if (cap < 1 || maxBytes < 1) throw new HttpError(503, PAUSED);
  const [day, held] = await env.DB.batch<{ n?: number; total?: number }>([
    env.DB.prepare('SELECT n FROM rate_limits WHERE key = ?1 AND bucket = ?2').bind(DAILY_KEY, dayBucket()),
    env.DB.prepare('SELECT COALESCE(SUM(bytes), 0) AS total FROM quarantine')
  ]);
  if ((day.results[0]?.n ?? 0) >= cap || (held.results[0]?.total ?? 0) >= maxBytes) throw new HttpError(503, PAUSED);
}

/**
 * Reserve room for one upload before anything is written to R2: a slot in
 * today's global submission count, and `bytes` of the quarantine byte budget.
 * Both are conditional upserts, so parallel uploads can't overshoot either cap.
 * Throws 503 without writing when either cap is full.
 */
export async function reserveQuarantine(env: Env, id: string, bytes: number, now: string): Promise<() => Promise<void>> {
  const cap = dailySubmissionCap(env);
  const maxBytes = quarantineMaxBytes(env);
  if (cap < 1 || maxBytes < 1) throw new HttpError(503, PAUSED);

  const bucket = dayBucket();
  // Read first: a full cap is refused before any write.
  const cur = await env.DB.prepare('SELECT n FROM rate_limits WHERE key = ?1 AND bucket = ?2')
    .bind(DAILY_KEY, bucket)
    .first<{ n: number }>();
  if ((cur?.n ?? 0) >= cap) throw new HttpError(503, PAUSED);
  const slot = await env.DB.prepare(
    `INSERT INTO rate_limits (key, bucket, n) VALUES (?1, ?2, 1)
     ON CONFLICT (key, bucket) DO UPDATE SET n = n + 1 WHERE rate_limits.n < ?3
     RETURNING n`
  )
    .bind(DAILY_KEY, bucket, cap)
    .first<{ n: number }>();
  if (!slot) throw new HttpError(503, PAUSED);

  const ledger = await env.DB.prepare(
    `INSERT INTO quarantine (id, bytes, created_at)
     SELECT ?1, ?2, ?3 WHERE (SELECT COALESCE(SUM(bytes), 0) FROM quarantine) + ?2 <= ?4`
  )
    .bind(id, bytes, now, maxBytes)
    .run();
  if (!ledger.meta.changes) {
    await env.DB.prepare('UPDATE rate_limits SET n = n - 1 WHERE key = ?1 AND bucket = ?2').bind(DAILY_KEY, bucket).run();
    throw new HttpError(503, PAUSED);
  }

  // Undo for a failed upload: the slot and the bytes go back.
  return async () => {
    await env.DB.batch([
      env.DB.prepare('DELETE FROM quarantine WHERE id = ?1').bind(id),
      env.DB.prepare('UPDATE rate_limits SET n = n - 1 WHERE key = ?1 AND bucket = ?2').bind(DAILY_KEY, bucket)
    ]);
  };
}

/**
 * Delete a quarantined upload: the R2 object first, then its ledger row, so a
 * failed R2 delete leaves the row for the sweep to retry. Idempotent.
 */
export async function releaseQuarantine(env: Env, id: string): Promise<void> {
  await env.QUARANTINE.delete(quarantineKey(id));
  await env.DB.prepare('DELETE FROM quarantine WHERE id = ?1').bind(id).run();
}

/** Cron: delete quarantine objects that outlived intake (a lost Action, a crashed publish). */
export async function sweepQuarantine(env: Env, nowMs = Date.now()): Promise<number> {
  const cutoff = new Date(nowMs - quarantineStaleHours(env) * 3_600_000).toISOString();
  const { results } = await env.DB.prepare('SELECT id FROM quarantine WHERE created_at < ?1 ORDER BY created_at LIMIT 500')
    .bind(cutoff)
    .all<{ id: string }>();
  let released = 0;
  for (const r of results) {
    try {
      await releaseQuarantine(env, r.id);
      released++;
    } catch (e) {
      console.error('quarantine sweep failed', r.id, e);
    }
  }
  return released;
}
