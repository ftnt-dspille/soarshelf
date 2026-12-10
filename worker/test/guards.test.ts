import { beforeEach, describe, expect, it } from 'vitest';
import worker from '../src/index';
import type { Env } from '../src/env';
import { uploadsEnabled } from '../src/guards';
import { E, INTERNAL, META, ORIGIN, api, user } from './helpers';

/**
 * Cost guards (docs/cost.md). The worker is called directly with an env that
 * overrides the vars under test, so each guard can be set to a small value
 * without touching the shared test config.
 */

const withEnv = (over: Partial<Env>) => ({ ...E, ...over }) as Env;

async function call(path: string, init: RequestInit & { cookie?: string; headers?: Record<string, string>; origin?: string | null; ip?: string } = {}, over: Partial<Env> = {}) {
  const headers = new Headers(init.headers);
  if (init.cookie) headers.set('cookie', init.cookie);
  if (init.origin !== null) headers.set('origin', init.origin ?? ORIGIN);
  if (init.ip) headers.set('cf-connecting-ip', init.ip);
  return worker.fetch(new Request(`${ORIGIN}${path}`, { ...init, headers, redirect: 'manual' }), withEnv(over));
}

/** Same-size playbooks, so a byte cap can be set to an exact number of uploads. */
const file = (i: number) => new File([JSON.stringify({ type: 'workflow_collections', data: [], n: 100000 + i })], 'playbook.json');

/** A multipart form with its Content-Length, as the runtime sets it for SELF.fetch. */
async function multipart(f: File, meta: object = META) {
  const form = new FormData();
  form.set('file', f);
  form.set('meta', JSON.stringify(meta));
  form.set('turnstile', 'token');
  const r = new Response(form);
  const body = await r.arrayBuffer();
  return { body, headers: { 'content-type': r.headers.get('content-type')!, 'content-length': String(body.byteLength) } };
}

async function upload(cookie: string, f: File, over: Partial<Env> = {}, ip?: string) {
  const m = await multipart(f);
  return call('/api/submissions', { method: 'POST', ...m, cookie, ip }, over);
}

const count = async (sql: string, ...binds: unknown[]) =>
  (await E.DB.prepare(sql).bind(...binds).first<{ n: number }>())?.n ?? 0;
const objects = async () => (await E.QUARANTINE.list()).objects.length;

beforeEach(async () => {
  // Storage persists across tests in this file: start each test from empty caps.
  await E.DB.prepare("DELETE FROM quarantine").run();
  await E.DB.prepare("DELETE FROM rate_limits WHERE key = 'global:submissions'").run();
});

describe('kill switch (UPLOADS_ENABLED)', () => {
  it('is on unless set to something other than true', () => {
    expect(uploadsEnabled({ ...E, UPLOADS_ENABLED: undefined } as Env)).toBe(true);
    expect(uploadsEnabled({ ...E, UPLOADS_ENABLED: ' TRUE ' } as Env)).toBe(true);
    expect(uploadsEnabled({ ...E, UPLOADS_ENABLED: 'false' } as Env)).toBe(false);
    expect(uploadsEnabled({ ...E, UPLOADS_ENABLED: 'ture' } as Env)).toBe(false);
    expect(uploadsEnabled({ ...E, UPLOADS_ENABLED: '' } as Env)).toBe(false);
  });

  it('pauses submissions before any R2 or D1 write', async () => {
    const u = await user('paused-up');
    const before = await objects();
    const res = await upload(u.cookie, file(1), { UPLOADS_ENABLED: 'false' });
    expect(res.status).toBe(503);
    expect((await res.json<{ error: string }>()).error).toMatch(/paused/);
    expect(await objects()).toBe(before);
    expect(await count('SELECT COUNT(*) AS n FROM submissions WHERE login = ?', 'paused-up')).toBe(0);
  });

  it('pauses the CLI sign-in flow: start, lookup, approve and token poll', async () => {
    const off = { UPLOADS_ENABLED: 'false' };
    const devices = () => count('SELECT COUNT(*) AS n FROM cli_devices');
    const before = await devices();
    const start = await call('/api/cli/device', { method: 'POST', body: JSON.stringify({ client: 'x' }), headers: { 'content-type': 'application/json' }, origin: null, ip: '203.0.113.90' }, off);
    expect(start.status).toBe(503);
    expect(await devices()).toBe(before);
    expect((await call('/api/cli/device/ABCD-EFGH', { origin: null }, off)).status).toBe(503);
    expect((await call('/api/cli/token', { method: 'POST', body: JSON.stringify({ deviceCode: 'x' }), headers: { 'content-type': 'application/json' }, origin: null }, off)).status).toBe(503);
    const u = await user('paused-approver');
    expect((await call('/api/cli/device/ABCD-EFGH/approve', { method: 'POST', body: '{"turnstile":"token"}', headers: { 'content-type': 'application/json' }, cookie: u.cookie }, off)).status).toBe(503);
    expect((await call('/api/cli/device/ABCD-EFGH/deny', { method: 'POST', cookie: u.cookie }, off)).status).toBe(503);
  });
});

describe('global daily submission cap', () => {
  it('refuses with 503 once the day is full, without writing to R2 or the user row', async () => {
    const over = { DAILY_SUBMISSION_CAP: '2' };
    const [a, b, c] = [await user('cap-a'), await user('cap-b'), await user('cap-c')];
    expect((await upload(a.cookie, file(10), over)).status).toBe(201);
    expect((await upload(b.cookie, file(11), over)).status).toBe(201);
    const held = await objects();
    const res = await upload(c.cookie, file(12), over);
    expect(res.status).toBe(503);
    expect((await res.json<{ error: string }>()).error).toMatch(/paused/);
    expect(await objects()).toBe(held);
    expect(await count('SELECT COUNT(*) AS n FROM submissions WHERE login = ?', 'cap-c')).toBe(0);
    expect(await count("SELECT n FROM rate_limits WHERE key = 'global:submissions'")).toBe(2);
  });

  it('treats a cap of zero as paused', async () => {
    const u = await user('cap-zero');
    expect((await upload(u.cookie, file(13), { DAILY_SUBMISSION_CAP: '0' })).status).toBe(503);
  });
});

describe('quarantine byte cap', () => {
  it('holds the total at the cap and frees room when intake finishes', async () => {
    const size = file(0).size;
    const over = { QUARANTINE_MAX_BYTES: String(size * 2), DAILY_SUBMISSION_CAP: '100' };
    const [a, b, c] = [await user('bytes-a'), await user('bytes-b'), await user('bytes-c')];
    const ida = await (await upload(a.cookie, file(20), over)).json<{ id: string }>();
    expect((await upload(b.cookie, file(21), over)).status).toBe(201);
    expect((await upload(c.cookie, file(22), over)).status).toBe(503);
    expect(await count('SELECT COALESCE(SUM(bytes), 0) AS n FROM quarantine')).toBe(size * 2);

    // Intake finishes for the first upload: its bytes are handed back.
    const done = await call(`/api/internal/submissions/${ida.id}/result`, {
      method: 'POST',
      headers: { ...INTERNAL, 'content-type': 'application/json' },
      body: JSON.stringify({ status: 'in-review' })
    });
    expect(done.status).toBe(200);
    expect((await upload(c.cookie, file(23), over)).status).toBe(201);
  });

  it('refuses an upload larger than the whole budget, leaving no ledger row', async () => {
    const u = await user('bytes-tiny');
    expect((await upload(u.cookie, file(30), { QUARANTINE_MAX_BYTES: '1' })).status).toBe(503);
    expect(await count('SELECT COUNT(*) AS n FROM quarantine')).toBe(0);
  });

  it('hands the slot and bytes back when the R2 write itself fails', async () => {
    const u = await user('bytes-r2down');
    const broken = { put: async () => { throw new Error('r2 unavailable'); }, delete: async () => {} } as unknown as R2Bucket;
    const res = await upload(u.cookie, file(31), { QUARANTINE: broken, DAILY_SUBMISSION_CAP: '5' });
    expect(res.status).toBe(500);
    expect(await count('SELECT COUNT(*) AS n FROM quarantine')).toBe(0);
    expect(await count("SELECT n FROM rate_limits WHERE key = 'global:submissions'")).toBe(0);
    expect(await count('SELECT COUNT(*) AS n FROM submissions WHERE login = ?', 'bytes-r2down')).toBe(0);
  });
});

describe('quarantine cleanup', () => {
  it('deletes the object and its ledger row when intake reports a result', async () => {
    const u = await user('cleanup-result');
    const { id } = await (await upload(u.cookie, file(40))).json<{ id: string }>();
    expect(await E.QUARANTINE.head(`q/${id}`)).not.toBeNull();
    await call(`/api/internal/submissions/${id}/result`, {
      method: 'POST',
      headers: { ...INTERNAL, 'content-type': 'application/json' },
      body: JSON.stringify({ status: 'rejected', decision: 'reject', reasons: ['x'] })
    });
    expect(await E.QUARANTINE.head(`q/${id}`)).toBeNull();
    expect(await count('SELECT COUNT(*) AS n FROM quarantine WHERE id = ?', id)).toBe(0);
  });

  it('removes the object when the Action could not be dispatched', async () => {
    const u = await user('cleanup-dispatch');
    // A GitHub App id with no key makes the installation token step fail.
    const m = await multipart(file(41));
    const res = await call('/api/submissions', { method: 'POST', ...m, cookie: u.cookie }, { GITHUB_APP_ID: '1', DEV_LOGIN: '0' });
    expect(res.status).toBe(201);
    const { id } = await res.json<{ id: string }>();
    expect(await E.QUARANTINE.head(`q/${id}`)).toBeNull();
    expect(await count("SELECT COUNT(*) AS n FROM submissions WHERE id = ? AND status = 'error'", id)).toBe(1);
    expect(await count('SELECT COUNT(*) AS n FROM quarantine WHERE id = ?', id)).toBe(0);
  });

  it('the daily cron sweeps objects older than the stale window and keeps fresh ones', async () => {
    const u = await user('cleanup-cron');
    const old = (await (await upload(u.cookie, file(42))).json<{ id: string }>()).id;
    const fresh = (await (await upload(u.cookie, file(43))).json<{ id: string }>()).id;
    await E.DB.prepare('UPDATE quarantine SET created_at = ? WHERE id = ?')
      .bind(new Date(Date.now() - 48 * 3_600_000).toISOString(), old)
      .run();
    await worker.scheduled({} as ScheduledController, E);
    expect(await E.QUARANTINE.head(`q/${old}`)).toBeNull();
    expect(await count('SELECT COUNT(*) AS n FROM quarantine WHERE id = ?', old)).toBe(0);
    expect(await E.QUARANTINE.head(`q/${fresh}`)).not.toBeNull();
    expect(await count('SELECT COUNT(*) AS n FROM quarantine WHERE id = ?', fresh)).toBe(1);
  });
});

describe('D1 write budget', () => {
  it('refuses a rate-limited poll before any write', async () => {
    const ip = '198.51.100.201';
    const start = await call('/api/cli/device', { method: 'POST', body: JSON.stringify({ client: 'x' }), headers: { 'content-type': 'application/json' }, origin: null, ip });
    const { deviceCode } = await start.json<{ deviceCode: string }>();
    const bucket = Math.floor(Date.now() / 1000 / 60);
    await E.DB.prepare("INSERT INTO rate_limits (key, bucket, n) VALUES (?, ?, 120) ON CONFLICT (key, bucket) DO UPDATE SET n = 120")
      .bind(`cli-token:${ip}`, bucket)
      .run();
    const before = await E.DB.prepare('SELECT last_poll_at FROM cli_devices WHERE device_hash = (SELECT device_hash FROM cli_devices LIMIT 1)').first<{ last_poll_at: number }>();
    const res = await call('/api/cli/token', { method: 'POST', body: JSON.stringify({ deviceCode }), headers: { 'content-type': 'application/json' }, origin: null, ip });
    expect(res.status).toBe(429);
    expect((await res.json<{ error: string }>()).error).toBe('slow_down');
    expect(await count('SELECT n FROM rate_limits WHERE key = ? AND bucket = ?', `cli-token:${ip}`, bucket)).toBe(120);
    const after = await E.DB.prepare('SELECT last_poll_at FROM cli_devices WHERE device_hash = (SELECT device_hash FROM cli_devices LIMIT 1)').first<{ last_poll_at: number }>();
    expect(after?.last_poll_at).toBe(before?.last_poll_at);
  });

  it('answers a pending poll without writing, and records it at most once a minute', async () => {
    const ip = '198.51.100.202';
    const start = await call('/api/cli/device', { method: 'POST', body: JSON.stringify({ client: 'x' }), headers: { 'content-type': 'application/json' }, origin: null, ip });
    const { deviceCode, userCode } = await start.json<{ deviceCode: string; userCode: string }>();
    const poll = () => call('/api/cli/token', { method: 'POST', body: JSON.stringify({ deviceCode }), headers: { 'content-type': 'application/json' }, origin: null, ip });
    const stamp = (v: number) => E.DB.prepare('UPDATE cli_devices SET last_poll_at = ? WHERE user_code = ?').bind(v, userCode).run();
    const read = async () => (await E.DB.prepare('SELECT last_poll_at FROM cli_devices WHERE user_code = ?').bind(userCode).first<{ last_poll_at: number }>())!.last_poll_at;

    // 10 s since the last recorded poll: past the slow_down window, inside the minute, so no write.
    const tenAgo = Date.now() - 10_000;
    await stamp(tenAgo);
    const quiet = await poll();
    expect((await quiet.json<{ error: string }>()).error).toBe('authorization_pending');
    expect(await read()).toBe(tenAgo);

    // A minute later the poll is recorded again.
    await stamp(Date.now() - 61_000);
    const recorded = Date.now();
    expect((await (await poll()).json<{ error: string }>()).error).toBe('authorization_pending');
    expect(await read()).toBeGreaterThanOrEqual(recorded);
  });

  it('still answers a too-fast poll with slow_down, with no interval write', async () => {
    const ip = '198.51.100.203';
    const start = await call('/api/cli/device', { method: 'POST', body: JSON.stringify({ client: 'x' }), headers: { 'content-type': 'application/json' }, origin: null, ip });
    const { deviceCode, userCode } = await start.json<{ deviceCode: string; userCode: string }>();
    const poll = () => call('/api/cli/token', { method: 'POST', body: JSON.stringify({ deviceCode }), headers: { 'content-type': 'application/json' }, origin: null, ip });
    await E.DB.prepare('UPDATE cli_devices SET last_poll_at = ? WHERE user_code = ?').bind(Date.now(), userCode).run();
    expect((await (await poll()).json<{ error: string }>()).error).toBe('slow_down');
    const row = await E.DB.prepare('SELECT interval_s FROM cli_devices WHERE user_code = ?').bind(userCode).first<{ interval_s: number }>();
    expect(row?.interval_s).toBe(5);
  });

  it('refuses sign-ins once the global daily start cap is spent', async () => {
    const bucket = Math.floor(Date.now() / 1000 / 86_400);
    await E.DB.prepare("INSERT INTO rate_limits (key, bucket, n) VALUES ('global:cli-device', ?, 200) ON CONFLICT (key, bucket) DO UPDATE SET n = 200")
      .bind(bucket)
      .run();
    const before = await count('SELECT COUNT(*) AS n FROM cli_devices');
    const res = await call('/api/cli/device', { method: 'POST', body: JSON.stringify({ client: 'x' }), headers: { 'content-type': 'application/json' }, origin: null, ip: '198.51.100.205' });
    expect(res.status).toBe(429);
    expect(await count('SELECT COUNT(*) AS n FROM cli_devices')).toBe(before);
    await E.DB.prepare("DELETE FROM rate_limits WHERE key = 'global:cli-device'").run();
  });

  it('refuses a report over the per-address limit before writing it', async () => {
    const ip = '198.51.100.204';
    const u = await user('reporter-cap');
    const bucket = Math.floor(Date.now() / 1000 / 3600);
    await E.DB.prepare("INSERT INTO rate_limits (key, bucket, n) VALUES (?, ?, 20) ON CONFLICT (key, bucket) DO UPDATE SET n = 20")
      .bind(`report:${ip}`, bucket)
      .run();
    const before = await count('SELECT COUNT(*) AS n FROM reports');
    const res = await api('/api/reports', {
      method: 'POST',
      cookie: u.cookie,
      headers: { 'cf-connecting-ip': ip, 'content-type': 'application/json' },
      body: JSON.stringify({ slug: 'some-item', reason: 'This looks wrong to me.' })
    });
    expect(res.status).toBe(429);
    expect(await count('SELECT COUNT(*) AS n FROM reports')).toBe(before);
  });
});
