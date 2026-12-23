// The published site, read from storage (docs/storage.md). A publish stores the built files in R2 under their
// SHA-256 and moves a pointer in D1; this module answers a page or file request from there the way Cloudflare
// Pages answers it from a deployment: same addresses, same redirects, same headers (static/_headers and
// static/_redirects are stored with the site and read here).

export interface StorageEnv {
  DB?: { prepare(sql: string): { first<T>(): Promise<T | null> } };
  CATALOG?: { get(key: string): Promise<{ body: ReadableStream; text(): Promise<string>; arrayBuffer(): Promise<ArrayBuffer> } | null> };
  /** "storage" serves the site from storage. Anything else serves the deployment's own files. */
  CATALOG_SOURCE?: string;
}

/** [sha of the stored file, size of the real file, 1 when stored gzipped] */
type Entry = [string, number, number];
type Files = Record<string, Entry>;
interface Rule {
  pattern: RegExp;
  to: string;
  status: number;
}
interface HeaderRule {
  pattern: RegExp;
  headers: [string, string][];
}
export interface Site {
  snapshot: number;
  files: Files;
  redirects: Rule[];
  headers: HeaderRule[];
}

const POINTER_MS = 10_000;
const CONTROL_FILES = new Set(['/_headers', '/_redirects', '/_routes.json']);
const TYPES: Record<string, string> = {
  html: 'text/html; charset=utf-8',
  json: 'application/json',
  js: 'application/javascript',
  mjs: 'application/javascript',
  css: 'text/css; charset=utf-8',
  svg: 'image/svg+xml',
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  gif: 'image/gif',
  webp: 'image/webp',
  ico: 'image/x-icon',
  xml: 'application/xml',
  txt: 'text/plain; charset=utf-8',
  yaml: 'text/yaml; charset=utf-8',
  woff: 'font/woff',
  woff2: 'font/woff2',
  zip: 'application/zip'
};

const escape = (s: string) => s.replace(/[.+?^${}()|[\]\\]/g, '\\$&');
const glob = (p: string) => new RegExp(`^${p.split('*').map(escape).join('(.*)')}$`);

export function parseRedirects(text: string): Rule[] {
  return text.split('\n').flatMap((line) => {
    const [from, to, status] = line.trim().split(/\s+/);
    return !from || from.startsWith('#') || !to ? [] : [{ pattern: glob(from), to, status: Number(status) || 302 }];
  });
}

export function parseHeaders(text: string): HeaderRule[] {
  const out: HeaderRule[] = [];
  for (const line of text.split('\n')) {
    if (!line.trim() || line.trim().startsWith('#')) continue;
    if (!/^\s/.test(line)) out.push({ pattern: glob(line.trim()), headers: [] });
    else {
      const i = line.indexOf(':');
      out.at(-1)?.headers.push([line.slice(0, i).trim(), line.slice(i + 1).trim()]);
    }
  }
  return out;
}

export interface Answer {
  status: number;
  file?: string;
  location?: string;
}

/** What Pages does with this path: a file, a redirect, or the 404 page. */
export function resolve(pathname: string, site: Pick<Site, 'files' | 'redirects'>): Answer {
  let path = pathname;
  try {
    path = decodeURIComponent(pathname);
  } catch {
    /* keep it as sent */
  }
  path = path.replace(/\/{2,}/g, '/');
  const has = (p: string) => Object.hasOwn(site.files, p) && !CONTROL_FILES.has(p);

  for (const r of site.redirects) {
    const m = r.pattern.exec(path);
    if (!m) continue;
    const to = r.to.replace(':splat', m[1] ?? '');
    if (r.status !== 200) return { status: r.status, location: to };
    path = to;
    break;
  }
  if (path.endsWith('/')) {
    if (has(`${path}index.html`)) return { status: 200, file: `${path}index.html` };
    const bare = path.slice(0, -1);
    if (has(`${bare}.html`) || has(bare)) return { status: 308, location: bare };
  } else {
    const html = path.endsWith('.html') ? path : `${path}.html`;
    if (has(html) && (path === html || path.endsWith('/index')))
      return { status: 308, location: html.endsWith('/index.html') ? html.slice(0, -'index.html'.length) : html.slice(0, -5) };
    if (has(path)) return { status: 200, file: path };
    if (has(html)) return { status: 200, file: html };
    if (has(`${path}/index.html`)) return { status: 308, location: `${path}/` };
  }
  return { status: 404, file: '/404.html' };
}

// Kept while this copy of the function lives: the pointer for a few seconds, the file list until it changes.
let pointer: { at: number; id: number; sha: string } | null = null;
let loaded: { sha: string; site: Site } | null = null;

export function forget(): void {
  pointer = null;
  loaded = null;
}

async function read(env: StorageEnv, [sha, , zipped]: Entry): Promise<string> {
  const obj = await env.CATALOG!.get(`b/${sha}`);
  if (!obj) throw new Error(`stored file ${sha} is missing`);
  return zipped ? new Response(obj.body.pipeThrough(new DecompressionStream('gzip') as never)).text() : obj.text();
}

async function liveSite(env: StorageEnv): Promise<Site> {
  if (!pointer || Date.now() - pointer.at > POINTER_MS) {
    const row = await env.DB!.prepare(
      'SELECT s.id, s.site_sha AS sha FROM catalog_live l JOIN catalog_snapshots s ON s.id = l.snapshot_id'
    ).first<{ id: number; sha: string }>();
    if (!row) throw new Error('nothing is published in storage');
    pointer = { at: Date.now(), ...row };
  }
  const { id, sha } = pointer;
  if (loaded?.sha !== sha) {
    const { files } = JSON.parse(await read(env, [sha, 0, 0])) as { files: Files };
    const [redirects, headers] = await Promise.all(
      ['/_redirects', '/_headers'].map((p) => (files[p] ? read(env, files[p]) : ''))
    );
    loaded = { sha, site: { snapshot: id, files, redirects: parseRedirects(redirects), headers: parseHeaders(headers) } };
  }
  return { ...loaded.site, snapshot: id };
}

const acceptsGzip = (req: Request) => {
  // Cloudflare rewrites accept-encoding on the way in; the visitor's own value is on request.cf.
  const own = (req as { cf?: { clientAcceptEncoding?: string } }).cf?.clientAcceptEncoding;
  return /\bgzip\b/.test(own ?? req.headers.get('accept-encoding') ?? '');
};

export const usesStorage = (env: StorageEnv): boolean =>
  env.CATALOG_SOURCE?.trim().toLowerCase() === 'storage' && !!env.DB && !!env.CATALOG;

export async function serve(request: Request, env: StorageEnv): Promise<Response> {
  const url = new URL(request.url);
  const site = await liveSite(env);
  const { status, file, location } = resolve(url.pathname, site);
  const headers = new Headers({ 'access-control-allow-origin': '*' });
  if (status === 200) headers.set('cache-control', 'public, max-age=0, must-revalidate');
  const set = new Set<string>();
  for (const rule of site.headers.filter((r) => r.pattern.test(url.pathname)))
    for (const [k, v] of rule.headers) {
      const name = k.toLowerCase();
      if (set.has(name)) headers.append(k, v);
      else headers.set(k, v);
      set.add(name);
    }
  headers.set('x-catalog-snapshot', String(site.snapshot));

  if (location) {
    headers.set('location', encodeURI(location) + url.search);
    return new Response(null, { status, headers });
  }
  if (status === 404) headers.set('cache-control', 'no-store');
  const entry = file && site.files[file];
  if (!entry) return new Response('Not found', { status: 404, headers });
  const [sha, size, zipped] = entry;
  headers.set('content-type', TYPES[file.split('.').pop()!.toLowerCase()] ?? 'application/octet-stream');
  const gzip = !!zipped && acceptsGzip(request);
  if (status === 200) {
    headers.set('etag', gzip ? `W/"${sha}"` : `"${sha}"`);
    const known = (request.headers.get('if-none-match') ?? '').split(',').map((t) => t.trim().replace(/^W\//, ''));
    if (known.includes(`"${sha}"`)) return new Response(null, { status: 304, headers });
  }
  if (zipped) headers.set('vary', 'accept-encoding');
  else headers.set('content-length', String(size));
  if (gzip) headers.set('content-encoding', 'gzip');
  if (request.method === 'HEAD') return new Response(null, { status, headers });

  const obj = await env.CATALOG!.get(`b/${sha}`);
  if (!obj) throw new Error(`stored file ${sha} is missing`);
  const body = zipped && !gzip ? obj.body.pipeThrough(new DecompressionStream('gzip') as never) : obj.body;
  // "manual": the body is already gzipped.
  return new Response(body, { status, headers, ...(gzip ? { encodeBody: 'manual' } : {}) } as ResponseInit);
}
