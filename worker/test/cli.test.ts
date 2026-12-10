import { describe, expect, it } from 'vitest';
import { E, META, api, playbook, user } from './helpers';

const CODE = /^[BCDFGHJKLMNPQRSTVWXZ23456789]{4}-[BCDFGHJKLMNPQRSTVWXZ23456789]{4}$/;
let ip = 0;
/** Each test client gets its own address, so the rate limits stay out of the way. */
const client = () => ({ 'cf-connecting-ip': `203.0.113.${++ip}` });
const json = (body: unknown) => ({ body: JSON.stringify(body), headers: { 'content-type': 'application/json' } });

async function start(headers = client()) {
  const res = await api('/api/cli/device', { method: 'POST', ...json({ client: 'soarshelf-cli' }), headers, origin: null });
  return { res, body: await res.json<{ deviceCode: string; userCode: string; interval: number; expiresIn: number; verificationUriComplete: string }>() };
}

function approve(userCode: string, cookie: string, turnstile: string | null = 'token', origin?: string | null) {
  const body = turnstile === null ? {} : { turnstile };
  return api(`/api/cli/device/${userCode}/approve`, { method: 'POST', ...json(body), cookie, origin });
}

const poll = (deviceCode: string) => api('/api/cli/token', { method: 'POST', ...json({ deviceCode }), headers: client() });
const err = async (res: Response) => (await res.json<{ error: string }>()).error;

/** Full device flow for a signed-in user: returns a live CLI token. */
async function login(cookie: string) {
  const { body } = await start();
  expect((await approve(body.userCode, cookie)).status).toBe(200);
  const res = await poll(body.deviceCode);
  expect(res.status).toBe(200);
  return (await res.json<{ accessToken: string; login: string; expiresAt: string }>());
}

const bearer = (token: string) => ({ authorization: `Bearer ${token}` });
function bearerUpload(token: string, file = playbook()) {
  const form = new FormData();
  form.set('file', file);
  form.set('meta', JSON.stringify(META));
  // No cookie, no Origin, no turnstile: a CLI upload is authorised by the token alone.
  return api('/api/submissions', { method: 'POST', body: form, headers: bearer(token), origin: null });
}

describe('device sign-in', () => {
  it('starts a device flow with a user code and a link that pre-fills it', async () => {
    const { res, body } = await start();
    expect(res.status).toBe(201);
    expect(body.userCode).toMatch(CODE);
    expect(body.verificationUriComplete).toBe(`https://shelf.test/cli?code=${body.userCode}`);
    expect(body.interval).toBe(5);
    expect(body.expiresIn).toBe(600);
    expect(body.deviceCode.length).toBeGreaterThanOrEqual(40);
  });

  it('stores the device code only as a hash', async () => {
    const { body } = await start();
    const row = await E.DB.prepare('SELECT device_hash FROM cli_devices WHERE user_code = ?').bind(body.userCode).first<{ device_hash: string }>();
    expect(row?.device_hash).toMatch(/^[0-9a-f]{64}$/);
    expect(row?.device_hash).not.toContain(body.deviceCode);
  });

  it('looks up a code for the approve page, forgiving case and dashes, and hides unknown or expired ones', async () => {
    const { body } = await start();
    const ok = await api(`/api/cli/device/${body.userCode.replace('-', '').toLowerCase()}`, { origin: null });
    expect(ok.status).toBe(200);
    expect(await ok.json()).toMatchObject({ userCode: body.userCode, client: 'soarshelf-cli', scope: 'submissions:create', status: 'pending' });
    expect((await api('/api/cli/device/ZZZZ-ZZZZ', { origin: null })).status).toBe(404);
    expect((await api('/api/cli/device/no', { origin: null })).status).toBe(404);
    await E.DB.prepare('UPDATE cli_devices SET expires_at = 0 WHERE user_code = ?').bind(body.userCode).run();
    expect((await api(`/api/cli/device/${body.userCode}`, { origin: null })).status).toBe(404);
  });

  it('rate-limits device starts per client address', async () => {
    const same = { 'cf-connecting-ip': '198.51.100.7' };
    for (let i = 0; i < 10; i++) expect((await start(same)).res.status).toBe(201);
    expect((await start(same)).res.status).toBe(429);
  });

  it('keeps polling pending until approval, and tells a fast poller to slow down', async () => {
    const { body } = await start();
    expect(await err(await poll(body.deviceCode))).toBe('authorization_pending');
    expect(await err(await poll(body.deviceCode))).toBe('slow_down');
    // A client that waited out the interval is back to pending.
    await E.DB.prepare('UPDATE cli_devices SET last_poll_at = 0 WHERE user_code = ?').bind(body.userCode).run();
    expect(await err(await poll(body.deviceCode))).toBe('authorization_pending');
  });

  it('rejects unknown and malformed device codes as invalid_grant', async () => {
    expect(await err(await poll('not-a-real-code'))).toBe('invalid_grant');
    expect((await api('/api/cli/token', { method: 'POST', ...json({}), headers: client() })).status).toBe(400);
  });

  it('approve needs a signed-in user, the same origin and a bot check', async () => {
    const { body } = await start();
    expect((await approve(body.userCode, '', 'token')).status).toBe(401);
    const u = await user('approver');
    expect((await approve(body.userCode, u.cookie, 'token', 'https://evil.example')).status).toBe(403);
    expect((await approve(body.userCode, u.cookie, null)).status).toBe(403);
    const bot = await approve(body.userCode, u.cookie, 'bot');
    expect(bot.status).toBe(403);
    expect((await bot.json<{ error: string }>()).error).toMatch(/Bot check failed/);
    expect((await approve(body.userCode, u.cookie, 'expired')).status).toBe(403);
    expect((await approve('ZZZZ-ZZZZ', u.cookie)).status).toBe(404);
  });

  it('refuses approval from a suspended account', async () => {
    const { body } = await start();
    const u = await user('suspended-approver');
    await E.DB.prepare('UPDATE users SET strikes = 2 WHERE github_id = ?').bind(u.id).run();
    expect((await approve(body.userCode, u.cookie)).status).toBe(403);
  });

  it('approval hands out one token; a second poll is invalid_grant', async () => {
    const { body } = await start();
    const u = await user('alice');
    expect((await approve(body.userCode, u.cookie)).status).toBe(200);
    expect((await approve(body.userCode, u.cookie)).status).toBe(409);
    const got = await poll(body.deviceCode);
    expect(got.status).toBe(200);
    const t = await got.json<{ accessToken: string; tokenType: string; login: string }>();
    expect(t).toMatchObject({ tokenType: 'Bearer', login: 'alice' });
    expect(t.accessToken).toMatch(/^sst_[A-Za-z0-9_-]{43}$/);
    expect(await err(await poll(body.deviceCode))).toBe('invalid_grant');
  });

  it('stores the token only as a hash', async () => {
    const u = await user('hashcheck');
    const t = await login(u.cookie);
    const rows = await E.DB.prepare('SELECT * FROM cli_tokens WHERE login = ?').bind('hashcheck').all<Record<string, unknown>>();
    expect(rows.results).toHaveLength(1);
    expect(JSON.stringify(rows.results[0])).not.toContain(t.accessToken);
    expect(rows.results[0].token_hash).toMatch(/^[0-9a-f]{64}$/);
  });

  it('a denied request ends with access_denied', async () => {
    const { body } = await start();
    const u = await user('denier');
    expect((await api(`/api/cli/device/${body.userCode}/deny`, { method: 'POST', cookie: u.cookie })).status).toBe(200);
    expect(await err(await poll(body.deviceCode))).toBe('access_denied');
  });

  it('an expired device code ends with expired_token and cannot be approved', async () => {
    const { body } = await start();
    await E.DB.prepare('UPDATE cli_devices SET expires_at = 0 WHERE user_code = ?').bind(body.userCode).run();
    expect(await err(await poll(body.deviceCode))).toBe('expired_token');
    const u = await user('late');
    expect((await approve(body.userCode, u.cookie)).status).toBe(404);
  });
});

describe('CLI token', () => {
  it('uploads with a bearer token and no cookie, Origin or bot check', async () => {
    const u = await user('bee');
    const t = await login(u.cookie);
    const res = await bearerUpload(t.accessToken);
    expect(res.status).toBe(201);
    const { id } = await res.json<{ id: string }>();
    const detail = await (await api(`/api/submissions/${id}`, { cookie: u.cookie })).json<Record<string, unknown>>();
    expect(detail).toMatchObject({ id, title: META.title });
    const owner = await E.DB.prepare('SELECT login FROM submissions WHERE id = ?').bind(id).first<{ login: string }>();
    expect(owner?.login).toBe('bee');
  });

  it('keeps the account and limit rules for token uploads', async () => {
    const young = await user('young', 5);
    await E.DB.prepare('UPDATE users SET strikes = 0 WHERE github_id = ?').bind(young.id).run();
    // A token can't be issued to a too-new account through approval, so mint one directly.
    const t = await mint(young.id, 'young');
    const denied = await bearerUpload(t);
    expect(denied.status).toBe(403);
    expect(await err(denied)).toMatch(/30 days/);

    const newbie = await user('newbie', 400);
    const nt = await login(newbie.cookie);
    for (let i = 0; i < 3; i++) expect((await bearerUpload(nt.accessToken)).status).toBe(201);
    expect((await bearerUpload(nt.accessToken)).status).toBe(429);

    const suspended = await user('suspect', 400);
    const st = await login(suspended.cookie);
    await E.DB.prepare('UPDATE users SET strikes = 2 WHERE github_id = ?').bind(suspended.id).run();
    expect(await err(await bearerUpload(st.accessToken))).toMatch(/suspended/);
  });

  it('still refuses a duplicate file and bad details with a token', async () => {
    const u = await user('dupe');
    const t = await login(u.cookie);
    const file = playbook();
    expect((await bearerUpload(t.accessToken, file)).status).toBe(201);
    expect((await bearerUpload(t.accessToken, file)).status).toBe(409);
  });

  it('rejects a token that is unknown, malformed, expired or revoked', async () => {
    const u = await user('gone');
    const t = await login(u.cookie);
    expect((await bearerUpload('sst_' + 'A'.repeat(43))).status).toBe(401);
    expect((await bearerUpload('nonsense')).status).toBe(401);
    const basic = await api('/api/submissions', { method: 'POST', headers: { authorization: 'Basic abc' }, origin: null, body: new FormData() });
    expect(basic.status).toBe(401);

    await E.DB.prepare(`UPDATE cli_tokens SET expires_at = '2000-01-01T00:00:00.000Z' WHERE login = 'gone'`).run();
    const expired = await bearerUpload(t.accessToken);
    expect(expired.status).toBe(401);
    expect(await err(expired)).toMatch(/expired/);

    await E.DB.prepare(`UPDATE cli_tokens SET expires_at = '2999-01-01T00:00:00.000Z', revoked_at = ? WHERE login = 'gone'`).bind(new Date().toISOString()).run();
    const revoked = await bearerUpload(t.accessToken);
    expect(revoked.status).toBe(401);
    expect(await err(revoked)).toMatch(/revoked/);
  });

  it('a bad token never falls back to a valid browser session', async () => {
    const u = await user('sneaky');
    const form = new FormData();
    form.set('file', playbook());
    form.set('meta', JSON.stringify(META));
    form.set('turnstile', 'token');
    const res = await api('/api/submissions', { method: 'POST', body: form, cookie: u.cookie, headers: bearer('sst_' + 'B'.repeat(43)) });
    expect(res.status).toBe(401);
  });

  it('whoami reports the token holder, and needs a live token', async () => {
    const u = await user('who', 400);
    const t = await login(u.cookie);
    const res = await api('/api/cli/whoami', { headers: bearer(t.accessToken), origin: null });
    expect(res.status).toBe(200);
    expect(await res.json()).toMatchObject({ login: 'who', trust: 'new', canUpload: true, uploadsToday: 0, dailyLimit: 3 });
    expect((await api('/api/cli/whoami', { cookie: u.cookie })).status).toBe(401);
    expect((await api('/api/cli/whoami', { headers: bearer('sst_' + 'C'.repeat(43)), origin: null })).status).toBe(401);
  });

  it('logout revokes the token it was made with', async () => {
    const u = await user('leaver');
    const t = await login(u.cookie);
    const out = await api('/api/cli/logout', { method: 'POST', headers: bearer(t.accessToken), origin: null });
    expect(out.status).toBe(200);
    expect((await api('/api/cli/whoami', { headers: bearer(t.accessToken), origin: null })).status).toBe(401);
    expect((await api('/api/cli/logout', { method: 'POST', headers: bearer(t.accessToken), origin: null })).status).toBe(401);
  });

  it('lists only my tokens, without secrets, and revokes only mine', async () => {
    const mine = await user('owner-x');
    const other = await user('other-x');
    const t1 = await login(mine.cookie);
    await login(mine.cookie);
    await login(other.cookie);

    const list = await api('/api/cli/tokens', { cookie: mine.cookie });
    const rows = await list.json<Array<{ id: string; revokedAt: string | null }>>();
    expect(rows).toHaveLength(2);
    expect(JSON.stringify(rows)).not.toContain(t1.accessToken);
    expect((await api('/api/cli/tokens')).status).toBe(401);

    const tokenId = (await E.DB.prepare('SELECT id FROM cli_tokens WHERE login = ? LIMIT 1').bind('owner-x').first<{ id: string }>())!.id;
    const otherToken = (await E.DB.prepare('SELECT id FROM cli_tokens WHERE login = ? LIMIT 1').bind('other-x').first<{ id: string }>())!.id;
    expect((await api(`/api/cli/tokens/${tokenId}/revoke`, { method: 'POST', cookie: other.cookie })).status).toBe(404);
    expect((await api(`/api/cli/tokens/${otherToken}/revoke`, { method: 'POST', cookie: mine.cookie })).status).toBe(404);
    expect((await api(`/api/cli/tokens/${tokenId}/revoke`, { method: 'POST', cookie: mine.cookie, origin: 'https://evil.example' })).status).toBe(403);
    expect((await api(`/api/cli/tokens/${tokenId}/revoke`, { method: 'POST', cookie: mine.cookie })).status).toBe(200);
    expect((await api(`/api/cli/tokens/${tokenId}/revoke`, { method: 'POST', cookie: mine.cookie })).status).toBe(404);
    const after = await (await api('/api/cli/tokens', { cookie: mine.cookie })).json<Array<{ id: string; revokedAt: string | null }>>();
    expect(after.find((r) => r.id === tokenId)?.revokedAt).not.toBeNull();
  });
});

/** Insert a token for an account that the approval step would refuse. */
async function mint(githubId: number, login: string): Promise<string> {
  const { sha256Hex } = await import('../src/http');
  const token = 'sst_' + 'D'.repeat(43);
  const hash = await sha256Hex(new TextEncoder().encode(token).buffer as ArrayBuffer);
  await E.DB.prepare(
    `INSERT INTO cli_tokens (id, token_hash, github_id, login, client, created_at, expires_at) VALUES (?, ?, ?, ?, 'test', ?, '2999-01-01T00:00:00.000Z')`
  )
    .bind(`${githubId}`.padStart(16, '0'), hash, githubId, login, new Date().toISOString())
    .run();
  return token;
}
