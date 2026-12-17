// soarshelf.pages.dev is the one address people use and sign in on: the sign-in
// cookies are host-bound and GitHub returns to this origin only. The older custom
// domain keeps serving data, downloads and the API (installed widgets and workflows
// still use it), but a browser opening one of its pages is sent here.
const CANONICAL = 'https://soarshelf.pages.dev';
const LEGACY_HOST = 'soarshelf.cse-fortisoar.com';

export const onRequest = ({ request, next }: { request: Request; next: () => Promise<Response> }): Promise<Response> | Response => {
  const url = new URL(request.url);
  const isPage = request.method === 'GET' && (request.headers.get('accept') ?? '').includes('text/html');
  if (url.hostname === LEGACY_HOST && isPage && !url.pathname.startsWith('/api/')) {
    return Response.redirect(`${CANONICAL}${url.pathname}${url.search}`, 302);
  }
  return next();
};
