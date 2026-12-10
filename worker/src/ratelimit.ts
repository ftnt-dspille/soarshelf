import type { Env } from './env';
import { HttpError } from './http';

/**
 * Fixed-window counter in D1. Each (key, window) is one row, so a burst from
 * one client can't exhaust a shared limit for everyone else: callers build
 * the key from the client address and the route. Old windows are pruned as
 * they're touched.
 *
 * Cost: a request over its limit is refused after one read and no write
 * (docs/cost.md). Only requests that are allowed write a row.
 */
export async function hit(env: Env, key: string, limit: number, windowSec: number, message: string): Promise<void> {
  const bucket = Math.floor(Date.now() / 1000 / windowSec);
  const cur = await env.DB.prepare('SELECT n FROM rate_limits WHERE key = ?1 AND bucket = ?2')
    .bind(key, bucket)
    .first<{ n: number }>();
  if ((cur?.n ?? 0) >= limit) throw new HttpError(429, message);
  // Conditional upsert: a parallel request that took the last slot is refused here, atomically.
  const row = await env.DB.prepare(
    `INSERT INTO rate_limits (key, bucket, n) VALUES (?1, ?2, 1)
     ON CONFLICT (key, bucket) DO UPDATE SET n = n + 1 WHERE rate_limits.n < ?3
     RETURNING n`
  )
    .bind(key, bucket, limit)
    .first<{ n: number }>();
  if (!row) throw new HttpError(429, message);
  await env.DB.prepare('DELETE FROM rate_limits WHERE key = ?1 AND bucket < ?2')
    .bind(key, bucket - 1)
    .run();
}

/** Client address for rate-limit keys. Cloudflare always sets this in production. */
export const clientKey = (req: Request): string => req.headers.get('cf-connecting-ip') ?? 'unknown';
