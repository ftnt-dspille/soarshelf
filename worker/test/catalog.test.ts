import { describe, expect, it } from 'vitest';
import worker from '../src/index';
import type { Env } from '../src/env';
import { KEEP_SITES, blobKey, sweepCatalog } from '../src/catalog';
import { sha256Hex } from '../src/http';
import { E, INTERNAL, ORIGIN, api, upload, user } from './helpers';

const enc = new TextEncoder();
const COMMIT = 'c'.repeat(40);

async function put(text: string, over: Partial<Env> = {}, name?: string) {
  const body = enc.encode(text);
  const sha = name ?? (await sha256Hex(body.buffer as ArrayBuffer));
  const res = await worker.fetch(
    new Request(`${ORIGIN}/api/internal/catalog/blobs/${sha}`, {
      method: 'PUT',
      body,
      headers: { ...INTERNAL, 'content-length': String(body.byteLength) }
    }),
    { ...E, ...over } as Env
  );
  return { sha, status: res.status };
}

const post = (path: string, body: unknown, headers: Record<string, string> = INTERNAL) =>
  api(path, { method: 'POST', body: JSON.stringify(body), headers: { ...headers, 'content-type': 'application/json' } });

const liveId = async () => (await E.DB.prepare('SELECT snapshot_id AS id FROM catalog_live').first<{ id: number }>())!.id;

async function publish(source: string, page: string, over: Record<string, unknown> = {}) {
  const item = await put(source);
  const file = await put(page);
  const site = await put(JSON.stringify({ '/index.html': [file.sha, page.length] }));
  const res = await post('/api/internal/catalog/snapshots', {
    parent: await liveId(), action: 'update', slug: 'demo', version: '1.0.0', by: 'boss', code: COMMIT,
    content: { 'connectors/demo': { sha: item.sha, version: '1.0.0' } }, site: site.sha, siteFiles: [file.sha], ...over
  });
  return { res, item: item.sha, file: file.sha, site: site.sha };
}

describe('catalogue storage', () => {
  it('keeps every write behind the internal token', async () => {
    expect((await post('/api/internal/catalog/missing', { shas: [] }, {})).status).toBe(401);
    expect((await post('/api/internal/catalog/snapshots', {}, {})).status).toBe(401);
    expect((await api(`/api/internal/catalog/blobs/${'a'.repeat(64)}`)).status).toBe(401);
    expect((await api(`/api/internal/catalog/blobs/${'a'.repeat(64)}`, { method: 'PUT', body: 'x' })).status).toBe(401);
  });

  it('stores a file once and refuses bytes that do not match the name', async () => {
    const a = await put('hello');
    expect(a.status).toBe(201);
    expect((await put('hello')).status).toBe(200);
    expect((await put('other bytes', {}, 'd'.repeat(64))).status).toBe(400);
    expect(await E.DB.prepare('SELECT 1 FROM catalog_blobs WHERE sha = ?').bind('d'.repeat(64)).first()).toBeNull();
    const m = await (await post('/api/internal/catalog/missing', { shas: [a.sha, 'e'.repeat(64)] })).json<{ missing: string[] }>();
    expect(m.missing).toEqual(['e'.repeat(64)]);
  });

  it('stops at the hard cap without writing', async () => {
    const { n } = (await E.DB.prepare('SELECT COALESCE(SUM(bytes), 0) AS n FROM catalog_blobs').first<{ n: number }>())!;
    const full = await put('twelve bytes', { CATALOG_MAX_BYTES: String(n + 11) });
    expect(full.status).toBe(507);
    expect(await E.CATALOG.head(blobKey(full.sha))).toBeNull();
    expect((await put('twelve bytes', { CATALOG_MAX_BYTES: String(n + 12) })).status).toBe(201);
  });

  it('keeps the stored total right through uploads, repeats, failures and deletes', async () => {
    const totals = () =>
      E.DB.prepare('SELECT (SELECT bytes FROM catalog_usage) AS kept, (SELECT COALESCE(SUM(bytes), 0) FROM catalog_blobs) AS real').first<{ kept: number; real: number }>();
    const before = (await totals())!;
    expect(before.kept).toBe(before.real);
    const a = await put('counted once');
    await put('counted once');
    await put('never stored', {}, '9'.repeat(64));
    expect(await totals()).toEqual({ kept: before.real + 12, real: before.real + 12 });
    await E.DB.prepare('UPDATE catalog_blobs SET bytes = 20 WHERE sha = ?').bind(a.sha).run();
    expect(await totals()).toEqual({ kept: before.real + 20, real: before.real + 20 });
    await E.DB.prepare('DELETE FROM catalog_blobs WHERE sha = ?').bind(a.sha).run();
    expect(await totals()).toEqual(before);
  });

  it('does not read more rows per upload as the catalogue grows', async () => {
    await E.DB.prepare(
      `WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 2000)
       INSERT INTO catalog_blobs (sha, bytes, created_at) SELECT 'filler-' || i, 1, '2999-01-01' FROM n`
    ).run();
    let reads = 0;
    const DB = {
      prepare: (sql: string) => {
        const st = E.DB.prepare(sql);
        return {
          bind: (...v: unknown[]) => {
            const b = st.bind(...v);
            return {
              first: () => b.first(),
              run: async () => {
                const r = await b.run();
                reads += r.meta.rows_read;
                return r;
              }
            };
          }
        };
      }
    } as unknown as D1Database;
    expect((await put('one more file', { DB })).status).toBe(201);
    expect(reads).toBeGreaterThan(0);
    expect(reads).toBeLessThan(20);
    await E.DB.prepare("DELETE FROM catalog_blobs WHERE sha LIKE 'filler-%'").run();
  });

  it('publishes, lists versions and serves only published sources', async () => {
    const held = await put('a held upload');
    const one = await publish('source one', '<p>one</p>');
    expect(one.res.status).toBe(201);
    const two = await publish('source two', '<p>two</p>', { version: '1.0.1' });
    expect(two.res.status).toBe(201);
    const live = await (await api('/api/catalog')).json<{ content: Record<string, { sha: string }>; site: string }>();
    expect(live.content['connectors/demo'].sha).toBe(two.item);
    expect(live.site).toBe(two.site);
    const v = await (await api('/api/catalog/versions/connectors/demo')).json<{ sha: string }[]>();
    expect(v.map((x) => x.sha).slice(0, 2)).toEqual([two.item, one.item]);
    expect(await (await api(`/api/catalog/sources/${one.item}`)).text()).toBe('source one');
    expect((await api(`/api/catalog/sources/${held.sha}`)).status).toBe(404);
  });

  it('refuses a second publish from the same starting point and changes nothing', async () => {
    const parent = await liveId();
    const win = await publish('winner', '<p>w</p>');
    const lose = await publish('loser', '<p>l</p>', { parent });
    expect([win.res.status, lose.res.status]).toEqual([201, 409]);
    expect(await E.DB.prepare('SELECT 1 FROM catalog_versions WHERE sha = ?').bind(lose.item).first()).toBeNull();
    expect((await E.DB.prepare('SELECT last_site FROM catalog_blobs WHERE sha = ?').bind(lose.file).first<{ last_site: null }>())!.last_site).toBeNull();
  });

  it('refuses a state whose files are not stored, or that has no items', async () => {
    expect((await publish('s', '<p>s</p>', { siteFiles: ['f'.repeat(64)] })).res.status).toBe(409);
    expect((await publish('s', '<p>s</p>', { content: {} })).res.status).toBe(400);
    expect((await publish('s', '<p>s</p>', { content: { '../x': { sha: 'a'.repeat(64), version: '1' } } })).res.status).toBe(400);
  });

  it('sweeps old sites and orphans, never sources, held uploads or fresh files', async () => {
    const old = await publish('kept source', '<p>old page</p>');
    const orphan = await put('left over from a failed publish');
    const held = await put('held item');
    const u = await user('uploader');
    const { id } = await (await upload(u.cookie)).json<{ id: string }>();
    await post(`/api/internal/submissions/${id}/result`, { status: 'in-review', held: held.sha });
    const later = Date.now() + 2 * 86_400_000;

    expect(await sweepCatalog(E)).toBe(0); // everything is younger than a day
    await sweepCatalog(E, later);
    expect(await E.CATALOG.head(blobKey(old.file))).not.toBeNull(); // still one of the newest sites
    expect(await E.CATALOG.head(blobKey(orphan.sha))).toBeNull();
    expect(await E.CATALOG.head(blobKey(held.sha))).not.toBeNull();

    for (let i = 0; i < KEEP_SITES; i++) await publish('kept source', `<p>page ${i}</p>`);
    await sweepCatalog(E, later);
    expect(await E.CATALOG.head(blobKey(old.file))).toBeNull();
    expect(await E.CATALOG.head(blobKey(old.item))).not.toBeNull();
    expect((await publish('kept source', '<p>page 0</p>')).res.status).toBe(201);
  });
});

describe('review page API', () => {
  async function waiting(changes = '{"files":[]}') {
    const u = await user('someone');
    const { id } = await (await upload(u.cookie)).json<{ id: string }>();
    const held = await put(`item of ${id}`);
    const review = await put(changes);
    await post(`/api/internal/submissions/${id}/result`, {
      status: 'in-review', decision: 'review', reasons: ['Connectors are always reviewed'], slug: 'some-item', held: held.sha, review: review.sha
    });
    return { id, u, held: held.sha };
  }
  const act = (id: string, cookie: string | undefined, body: unknown, origin?: string | null) =>
    api(`/api/reviews/${id}`, { method: 'POST', cookie, origin, body: JSON.stringify(body), headers: { 'content-type': 'application/json' } });

  it('is for maintainers only', async () => {
    const { id, u } = await waiting();
    for (const c of [u.cookie, (await user('pat', 400, 2)).cookie]) {
      expect((await api('/api/reviews', { cookie: c })).status).toBe(404);
      expect((await api(`/api/reviews/${id}/changes`, { cookie: c })).status).toBe(404);
      expect((await act(id, c, { action: 'approve' })).status).toBe(404);
    }
    expect((await api('/api/reviews')).status).toBe(401);
    // a login that matches with the wrong account id gets nothing
    expect((await api('/api/reviews', { cookie: (await user('boss', 400, 77)).cookie })).status).toBe(404);
  });

  it('lists, shows changes and approves once', async () => {
    const boss = (await user('boss', 400, 1)).cookie;
    const { id, held } = await waiting('{"files":[{"path":"operations.py"}]}');
    const list = await (await api('/api/reviews', { cookie: boss })).json<{ id: string; slug: string }[]>();
    expect(list.find((r) => r.id === id)?.slug).toBe('some-item');
    expect(await (await api(`/api/reviews/${id}/changes`, { cookie: boss })).json()).toEqual({ files: [{ path: 'operations.py' }] });
    expect((await act(id, boss, { action: 'approve' }, 'https://evil.test')).status).toBe(403);
    expect((await act(id, boss, { action: 'approve' })).status).toBe(200);
    expect((await act(id, boss, { action: 'approve' })).status).toBe(409);
    const meta = await (await api(`/api/internal/submissions/${id}`, { headers: INTERNAL })).json<{ status: string; held: string }>();
    expect(meta).toMatchObject({ status: 'publishing', held });
  });

  it('needs a reason to reject, and tells the uploader', async () => {
    const boss = (await user('boss', 400, 1)).cookie;
    const { id, u } = await waiting();
    expect((await act(id, boss, { action: 'reject' })).status).toBe(400);
    expect((await act(id, boss, { action: 'reject', note: 'Remove the internal IP' })).status).toBe(200);
    const sub = await (await api(`/api/submissions/${id}`, { cookie: u.cookie })).json<{ status: string; reasons: string[] }>();
    expect(sub.status).toBe('rejected');
    expect(sub.reasons).toEqual(['Not accepted: Remove the internal IP']);
  });
});
