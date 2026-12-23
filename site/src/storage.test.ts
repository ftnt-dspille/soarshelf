import { gzipSync } from 'node:zlib';
import { readFileSync } from 'node:fs';
import { beforeEach, describe, expect, it } from 'vitest';
import { forget, parseRedirects, resolve, serve, usesStorage } from '../functions/_lib/storage';
import { onRequest } from '../functions/_middleware';

const page = '<p>hi</p>'.repeat(40);
const stored: Record<string, Uint8Array> = {};
const put = (name: string, text: string, zip = true): [string, number, number] => {
  stored[`b/${name}`] = zip ? gzipSync(text) : new TextEncoder().encode(text);
  return [name, text.length, zip ? 1 : 0];
};
const redirects = readFileSync('static/_redirects', 'utf8') + '\n/items/old /items/new 301\n/downloads/old/* /downloads/new/:splat 301\n';
const files = {
  '/index.html': put('home', page),
  '/404.html': put('missing', 'not here'),
  '/browse.html': put('browse', page),
  '/me.html': put('me', page),
  '/items/new.html': put('item', page),
  '/sub/index.html': put('sub', page),
  '/data/index.json': put('data', '[1]'),
  '/downloads/new/a.tgz': put('tgz', 'bytes', false),
  '/_headers': put('headers', readFileSync('static/_headers', 'utf8')),
  '/_redirects': put('redirects', redirects)
};
put('site', JSON.stringify({ v: 1, files }), false);

let down = false;
const counted: string[] = [];
const env = {
  CATALOG_SOURCE: 'storage',
  DB: {
    prepare: (sql: string) => ({
      first: async () => {
        if (down) throw new Error('down');
        return { id: 7, sha: 'site' };
      },
      bind: (slug: string) => ({ run: async () => sql.startsWith('INSERT') && counted.push(slug) })
    })
  },
  CATALOG: {
    get: async (key: string) => {
      const b = stored[key];
      return b ? { body: new Response(b as never).body!, text: async () => new TextDecoder().decode(b), arrayBuffer: async () => b.buffer as ArrayBuffer } : null;
    }
  }
};
const get = (path: string, headers: Record<string, string> = {}, method = 'GET') =>
  serve(new Request(`https://x.example${path}`, { headers, method }), env as never);

beforeEach(() => {
  forget();
  down = false;
});

describe('addresses, as Pages answers them', () => {
  const site = { files: files as never, redirects: parseRedirects(redirects) };
  it.each([
    ['/', 200, '/index.html'],
    ['/browse', 200, '/browse.html'],
    ['//browse', 200, '/browse.html'],
    ['/browse/', 308, '/browse'],
    ['/browse.html', 308, '/browse'],
    ['/index.html', 308, '/'],
    ['/index', 308, '/'],
    ['/sub', 308, '/sub/'],
    ['/sub/', 200, '/sub/index.html'],
    ['/me', 200, '/me.html'],
    ['/me/123', 200, '/404.html'],
    ['/cli', 200, '/404.html'],
    ['/items/old', 301, '/items/new'],
    ['/downloads/old/a.tgz', 301, '/downloads/new/a.tgz'],
    ['/data', 404, '/404.html'],
    ['/BROWSE', 404, '/404.html'],
    ['/_headers', 404, '/404.html'],
    ['/constructor', 404, '/404.html'],
    ['/%E0%A4%A', 404, '/404.html']
  ])('%s -> %i %s', (path, status, target) => {
    const a = resolve(path, site);
    expect([a.status, a.location ?? a.file]).toEqual([status, target]);
  });
});

describe('responses', () => {
  it('sends the stored gzip as is, or the plain file to a client without gzip', async () => {
    const plain = await get('/browse');
    expect(plain.headers.get('content-encoding')).toBeNull();
    expect(await plain.text()).toBe(page);
    expect((await get('/browse', { 'accept-encoding': 'gzip' })).headers.get('content-encoding')).toBe('gzip');
  });

  it('carries the headers of static/_headers', async () => {
    const res = await get('/downloads/new/a.tgz');
    expect(res.headers.get('content-security-policy')).toBe("frame-ancestors 'none'; object-src 'none'; base-uri 'self', default-src 'none'; sandbox");
    expect(res.headers.get('content-disposition')).toBe('attachment');
    expect(res.headers.get('cache-control')).toBe('public, max-age=300');
    expect(res.headers.get('x-frame-options')).toBe('DENY');
    expect(await res.text()).toBe('bytes');
  });

  it('answers 304 to a known copy and never lets a 404 be cached', async () => {
    expect((await get('/browse', { 'if-none-match': 'W/"browse"' })).status).toBe(304);
    const res = await get('/nope');
    expect([res.status, res.headers.get('cache-control'), await res.text()]).toEqual([404, 'no-store', 'not here']);
  });

  it('keeps the query on a redirect', async () => {
    expect((await get('/browse/?q=a')).headers.get('location')).toBe('/browse?q=a');
  });
});

describe('middleware', () => {
  const run = (path: string, extra: object = {}) =>
    onRequest({
      request: new Request(`https://soarshelf.pages.dev${path}`),
      env: { ...env, ...extra } as never,
      next: async () => new Response('deployed'),
      waitUntil: () => undefined
    });

  it('serves the deployment unless storage is switched on, and the API always goes on', async () => {
    expect(usesStorage({ ...env, CATALOG_SOURCE: undefined } as never)).toBe(false);
    expect(await (await run('/browse', { CATALOG_SOURCE: 'repo' })).text()).toBe('deployed');
    expect(await (await run('/api/me')).text()).toBe('deployed');
    expect(await (await run('/browse')).text()).toBe(page);
  });

  it('counts package downloads', async () => {
    await run('/downloads/new/a.tgz');
    expect(counted).toEqual(['new']);
  });

  it('falls back to the deployment when storage is down', async () => {
    down = true;
    expect(await (await run('/browse')).text()).toBe('deployed');
  });
});
