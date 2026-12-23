import { serve, usesStorage, type StorageEnv } from './_lib/storage';
import { count, type CountEnv } from './downloads/[[path]]';

// soarshelf.pages.dev is the one address people use and sign in on: the sign-in
// cookies are host-bound and GitHub returns to this origin only. The older custom
// domain keeps serving data, downloads and the API (installed widgets and workflows
// still use it), but a browser opening one of its pages is sent here.
const CANONICAL = 'https://soarshelf.pages.dev';
const LEGACY_HOST = 'soarshelf.cse-fortisoar.com';

interface Context {
  request: Request;
  env: StorageEnv & CountEnv;
  next: () => Promise<Response>;
  waitUntil: (p: Promise<unknown>) => void;
}

export const onRequest = async ({ request, env, next, waitUntil }: Context): Promise<Response> => {
  const url = new URL(request.url);
  const reads = request.method === 'GET' || request.method === 'HEAD';
  const isPage = request.method === 'GET' && (request.headers.get('accept') ?? '').includes('text/html');
  const isApi = url.pathname.startsWith('/api/');
  if (url.hostname === LEGACY_HOST && isPage && !isApi) {
    return Response.redirect(`${CANONICAL}${url.pathname}${url.search}`, 302);
  }
  if (isApi || !reads || !usesStorage(env)) return next();
  try {
    const res = await serve(request, env);
    count(request, res, env, waitUntil);
    return res;
  } catch (e) {
    // Storage is unreachable: the deployment still holds the site as it was at the last code deploy.
    console.error('storage read failed', url.pathname, e);
    return next();
  }
};
