import type { Env, Session } from './env';
import { HttpError, b64url, json, nowIso, randomHex, requireSameOrigin, sha256Hex } from './http';
import { requireSession } from './session';
import { accountBlock, gate, trustOf } from './trust';
import { clientKey, hit } from './ratelimit';
import { verifyTurnstile } from './turnstile';
import { requireUploadsEnabled } from './guards';

/**
 * CLI sign-in: an RFC 8628 device grant, approved in the browser by a
 * signed-in GitHub user, ending in a personal upload token (docs/api.md "CLI").
 *
 * Secrets (device codes and tokens) are random, returned once, and stored
 * only as SHA-256 hashes. Nothing here logs a secret.
 */
export const DEVICE_TTL_S = 600;
/** Global cap on sign-ins started per UTC day: a per-address limit alone can't bound D1 writes. */
export const DEVICE_STARTS_PER_DAY = 200;
export const DEVICE_INTERVAL_S = 5;
export const TOKEN_TTL_DAYS = 90;
const TOKEN_PREFIX = 'sst_';
const TOKEN_SHAPE = /^sst_[A-Za-z0-9_-]{43}$/;
// No vowels or look-alikes (0/O, 1/I/L), so a code read aloud is unambiguous.
const CODE_ALPHABET = 'BCDFGHJKLMNPQRSTVWXZ23456789';
const CODE_SHAPE = /^[A-Z0-9-]{4,12}$/;
const SIGNIN_PAUSED = 'Sign-in is paused. Try again later.';
/**
 * A poll that is recorded (last_poll_at written) at most this often. Polls in
 * between are answered from the row already read: no write. The per-address
 * limit above is the authoritative slow_down; this is the device-level check.
 */
export const POLL_RECORD_MS = 60_000;

interface Device {
  device_hash: string;
  user_code: string;
  client: string;
  status: 'pending' | 'approved' | 'denied' | 'consumed';
  github_id: number | null;
  login: string | null;
  interval_s: number;
  last_poll_at: number;
  expires_at: number;
}

interface TokenRow {
  id: string;
  github_id: number;
  login: string;
  account_created_at: string;
  client: string;
  created_at: string;
  expires_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

const enc = new TextEncoder();
const secret = () => b64url(crypto.getRandomValues(new Uint8Array(32)));
const hashSecret = (s: string) => sha256Hex(enc.encode(s).buffer as ArrayBuffer);
const readJson = async (req: Request): Promise<Record<string, unknown> | null> => {
  const b = await req.json().catch(() => null);
  return b && typeof b === 'object' && !Array.isArray(b) ? (b as Record<string, unknown>) : null;
};

function userCode(): string {
  const raw = [...crypto.getRandomValues(new Uint8Array(8))].map((b) => CODE_ALPHABET[b % CODE_ALPHABET.length]).join('');
  return `${raw.slice(0, 4)}-${raw.slice(4)}`;
}

/** Typed codes may be lower case, with or without the dash. */
function normalizeCode(raw: string): string | null {
  const c = raw.toUpperCase().replace(/\s+/g, '');
  if (!CODE_SHAPE.test(c)) return null;
  const bare = c.replace(/-/g, '');
  return bare.length === 8 ? `${bare.slice(0, 4)}-${bare.slice(4)}` : null;
}

const cleanClient = (v: unknown) =>
  typeof v === 'string' && /^[A-Za-z0-9 ._-]{1,40}$/.test(v.trim()) ? v.trim() : 'CLI';

async function findDeviceByCode(env: Env, code: string): Promise<Device | null> {
  return env.DB.prepare('SELECT * FROM cli_devices WHERE user_code = ?').bind(code).first<Device>();
}

/** POST /api/cli/device: start a sign-in. The CLI gets the device code, the user gets the code. */
export async function deviceStart(req: Request, env: Env): Promise<Response> {
  requireUploadsEnabled(env, SIGNIN_PAUSED);
  await hit(env, `cli-device:${clientKey(req)}`, 10, 3600, 'Too many sign-in attempts. Wait a while and try again.');
  await hit(env, 'global:cli-device', DEVICE_STARTS_PER_DAY, 86_400, 'Too many sign-ins today. Try again tomorrow.');
  const body = await readJson(req);
  const client = cleanClient(body?.client);
  const deviceCode = secret();
  const expiresAt = Date.now() + DEVICE_TTL_S * 1000;
  let code = '';
  for (let attempt = 0; ; attempt++) {
    code = userCode();
    try {
      await env.DB.prepare(
        `INSERT INTO cli_devices (device_hash, user_code, client, interval_s, expires_at, created_at)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6)`
      )
        .bind(await hashSecret(deviceCode), code, client, DEVICE_INTERVAL_S, expiresAt, nowIso())
        .run();
      break;
    } catch (e) {
      // A user-code collision is vanishingly rare; anything else is a real error.
      if (!/UNIQUE/i.test(String(e)) || attempt >= 4) throw e;
    }
  }
  return json(
    {
      deviceCode,
      userCode: code,
      verificationUri: `${env.SITE_ORIGIN}/cli`,
      verificationUriComplete: `${env.SITE_ORIGIN}/cli?code=${code}`,
      expiresIn: DEVICE_TTL_S,
      interval: DEVICE_INTERVAL_S
    },
    201
  );
}

/** GET /api/cli/device/:code: what the approve page shows (no secrets). */
export async function deviceLookup(req: Request, env: Env, raw: string): Promise<Response> {
  requireUploadsEnabled(env, SIGNIN_PAUSED);
  await hit(env, `cli-lookup:${clientKey(req)}`, 30, 60, 'Too many lookups. Wait a minute and try again.');
  const code = normalizeCode(raw);
  const d = code ? await findDeviceByCode(env, code) : null;
  if (!d || d.expires_at <= Date.now()) throw new HttpError(404, 'That code is not valid or has expired.');
  return json({ userCode: d.user_code, client: d.client, scope: 'submissions:create', status: d.status, expiresAt: new Date(d.expires_at).toISOString() });
}

async function decide(req: Request, env: Env, raw: string, status: 'approved' | 'denied', s: Session): Promise<Response> {
  const code = normalizeCode(raw);
  const r = code
    ? await env.DB.prepare(
        `UPDATE cli_devices SET status = ?1, github_id = ?2, login = ?3
         WHERE user_code = ?4 AND status = 'pending' AND expires_at > ?5`
      )
        .bind(status, s.id, s.login, code, Date.now())
        .run()
    : null;
  if (r?.meta.changes) return json({ ok: true });
  const d = code ? await findDeviceByCode(env, code) : null;
  if (!d || d.expires_at <= Date.now()) throw new HttpError(404, 'That code is not valid or has expired.');
  throw new HttpError(409, 'This code has already been used.');
}

/** POST /api/cli/device/:code/approve: a signed-in user confirms the CLI. Bot check, as on upload. */
export async function approve(req: Request, env: Env, raw: string): Promise<Response> {
  requireUploadsEnabled(env, SIGNIN_PAUSED);
  requireSameOrigin(req, env);
  const s = await requireSession(req, env);
  const blocked = await accountBlock(env, s, await trustOf(env, s));
  if (blocked) throw new HttpError(403, blocked);
  const b = await readJson(req);
  const turnstile = typeof b?.turnstile === 'string' ? b.turnstile : '';
  if (!turnstile) throw new HttpError(403, 'Please complete the bot check.');
  const botError = await verifyTurnstile(env, turnstile, req.headers.get('cf-connecting-ip'));
  if (botError) throw new HttpError(403, botError);
  return decide(req, env, raw, 'approved', s);
}

/** POST /api/cli/device/:code/deny: the CLI's next poll gets access_denied. */
export async function deny(req: Request, env: Env, raw: string): Promise<Response> {
  requireUploadsEnabled(env, SIGNIN_PAUSED);
  requireSameOrigin(req, env);
  const s = await requireSession(req, env);
  return decide(req, env, raw, 'denied', s);
}

/** POST /api/cli/token: the CLI polls with its device code (RFC 8628 section 3.5). */
export async function tokenPoll(req: Request, env: Env): Promise<Response> {
  requireUploadsEnabled(env, SIGNIN_PAUSED);
  await hit(env, `cli-token:${clientKey(req)}`, 120, 60, 'slow_down');
  const b = await readJson(req);
  const deviceCode = typeof b?.deviceCode === 'string' ? b.deviceCode : '';
  if (!deviceCode || deviceCode.length > 128) throw new HttpError(400, 'invalid_grant');
  const d = await env.DB.prepare('SELECT * FROM cli_devices WHERE device_hash = ?')
    .bind(await hashSecret(deviceCode))
    .first<Device>();
  if (!d) throw new HttpError(400, 'invalid_grant');
  const now = Date.now();
  if (d.status === 'consumed') throw new HttpError(400, 'invalid_grant');
  if (d.expires_at <= now) throw new HttpError(400, 'expired_token');

  // Polling faster than the interval (minus a second of jitter) is slow_down.
  // The CLI adds 5 s to its own interval on slow_down (RFC 8628 section 3.5), so
  // the server keeps no interval state and writes nothing for a too-fast poll.
  const tooFast = d.last_poll_at > 0 && now - d.last_poll_at < d.interval_s * 1000 - 1000;
  if (tooFast) throw new HttpError(400, 'slow_down');

  if (d.status === 'pending') {
    // Most pending polls cost no write: last_poll_at is refreshed at most once a minute.
    if (now - d.last_poll_at >= POLL_RECORD_MS) {
      await env.DB.prepare('UPDATE cli_devices SET last_poll_at = ?1 WHERE device_hash = ?2').bind(now, d.device_hash).run();
    }
    throw new HttpError(400, 'authorization_pending');
  }
  if (d.status === 'denied') throw new HttpError(400, 'access_denied');

  // Approved: consume the device code in the same statement that proves it was approved,
  // so two parallel polls can't both mint a token.
  const claim = await env.DB.prepare(`UPDATE cli_devices SET status = 'consumed' WHERE device_hash = ? AND status = 'approved'`)
    .bind(d.device_hash)
    .run();
  if (!claim.meta.changes) throw new HttpError(400, 'invalid_grant');

  const token = TOKEN_PREFIX + secret();
  const id = randomHex(8);
  const expires = new Date(now + TOKEN_TTL_DAYS * 86_400_000).toISOString();
  await env.DB.prepare(
    `INSERT INTO cli_tokens (id, token_hash, github_id, login, client, created_at, expires_at)
     VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)`
  )
    .bind(id, await hashSecret(token), d.github_id, d.login, d.client, nowIso(), expires)
    .run();
  return json({ accessToken: token, tokenType: 'Bearer', expiresAt: expires, login: d.login }, 200);
}

/**
 * The CLI token on this request, or null when there is no Authorization header.
 * A header that is present but not a live token is a 401: a bad token never
 * falls back to a cookie.
 */
export async function bearerSession(req: Request, env: Env): Promise<Session | null> {
  const auth = req.headers.get('authorization');
  if (auth === null) return null;
  const m = /^Bearer (\S+)$/.exec(auth);
  if (!m || !TOKEN_SHAPE.test(m[1])) throw new HttpError(401, 'Invalid token');
  const row = await env.DB.prepare(
    `SELECT t.id, t.github_id, u.login, u.account_created_at, t.client, t.created_at, t.expires_at, t.last_used_at, t.revoked_at
     FROM cli_tokens t JOIN users u ON u.github_id = t.github_id
     WHERE t.token_hash = ?`
  )
    .bind(await hashSecret(m[1]))
    .first<TokenRow>();
  if (!row) throw new HttpError(401, 'Invalid token');
  if (row.revoked_at) throw new HttpError(401, 'Token revoked. Run soarshelf login again.');
  const expMs = Date.parse(row.expires_at);
  if (!(expMs > Date.now())) throw new HttpError(401, 'Token expired. Run soarshelf login again.');
  await env.DB.prepare('UPDATE cli_tokens SET last_used_at = ? WHERE id = ?').bind(nowIso(), row.id).run();
  return {
    id: row.github_id,
    login: row.login,
    avatar: '',
    created: row.account_created_at,
    exp: Math.floor(expMs / 1000),
    tokenId: row.id
  };
}

async function requireBearer(req: Request, env: Env): Promise<Session> {
  const s = await bearerSession(req, env);
  if (!s) throw new HttpError(401, 'Missing token. Run soarshelf login.');
  return s;
}

/** GET /api/cli/whoami: what the CLI's token may do right now. */
export async function whoami(req: Request, env: Env): Promise<Response> {
  const s = await requireBearer(req, env);
  const g = await gate(env, s);
  return json({
    login: s.login,
    trust: g.trust,
    canUpload: g.canUpload,
    reason: g.reason,
    uploadsToday: g.uploadsToday,
    dailyLimit: g.dailyLimit,
    expiresAt: new Date(s.exp * 1000).toISOString()
  });
}

/** POST /api/cli/logout: revoke the token this request was made with. */
export async function logout(req: Request, env: Env): Promise<Response> {
  const s = await requireBearer(req, env);
  await env.DB.prepare('UPDATE cli_tokens SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL')
    .bind(nowIso(), s.tokenId)
    .run();
  return json({ ok: true });
}

/** GET /api/cli/tokens: the signed-in user's tokens, for the site's list. Never the secrets. */
export async function listTokens(req: Request, env: Env): Promise<Response> {
  const s = await requireSession(req, env);
  const { results } = await env.DB.prepare(
    'SELECT id, client, created_at, expires_at, last_used_at, revoked_at FROM cli_tokens WHERE github_id = ? ORDER BY created_at DESC LIMIT 50'
  )
    .bind(s.id)
    .all<Omit<TokenRow, 'github_id' | 'login' | 'account_created_at'>>();
  return json(
    results.map((r) => ({
      id: r.id,
      client: r.client,
      createdAt: r.created_at,
      expiresAt: r.expires_at,
      lastUsedAt: r.last_used_at,
      revokedAt: r.revoked_at
    }))
  );
}

/** POST /api/cli/tokens/:id/revoke: owner only. Someone else's id is a 404, as elsewhere. */
export async function revokeToken(req: Request, env: Env, id: string): Promise<Response> {
  requireSameOrigin(req, env);
  const s = await requireSession(req, env);
  const r = await env.DB.prepare('UPDATE cli_tokens SET revoked_at = ? WHERE id = ? AND github_id = ? AND revoked_at IS NULL')
    .bind(nowIso(), id, s.id)
    .run();
  if (!r.meta.changes) throw new HttpError(404, 'Not found');
  return json({ ok: true });
}
