import type { Env } from './env';
import { HttpError, fail } from './http';
import * as auth from './auth';
import * as submissions from './submissions';
import * as internal from './internal';
import { report } from './reports';
import * as cli from './cli';
import * as catalog from './catalog';
import * as reviews from './reviews';
import { sweepQuarantine } from './guards';

type Handler = (req: Request, env: Env, ...params: string[]) => Promise<Response>;

const routes: [string, RegExp, Handler][] = [
  ['GET', /^\/api\/auth\/login$/, auth.login],
  ['GET', /^\/api\/auth\/callback$/, auth.callback],
  ['POST', /^\/api\/auth\/logout$/, auth.logout],
  ['GET', /^\/api\/me$/, auth.me],
  ['POST', /^\/api\/submissions$/, submissions.create],
  ['GET', /^\/api\/submissions$/, submissions.list],
  ['GET', /^\/api\/submissions\/([^/]+)$/, submissions.get],
  ['POST', /^\/api\/reports$/, report],
  ['POST', /^\/api\/cli\/device$/, cli.deviceStart],
  ['GET', /^\/api\/cli\/device\/([^/]+)$/, cli.deviceLookup],
  ['POST', /^\/api\/cli\/device\/([^/]+)\/approve$/, cli.approve],
  ['POST', /^\/api\/cli\/device\/([^/]+)\/deny$/, cli.deny],
  ['POST', /^\/api\/cli\/token$/, cli.tokenPoll],
  ['GET', /^\/api\/cli\/whoami$/, cli.whoami],
  ['POST', /^\/api\/cli\/logout$/, cli.logout],
  ['GET', /^\/api\/cli\/tokens$/, cli.listTokens],
  ['POST', /^\/api\/cli\/tokens\/([0-9a-f]{16})\/revoke$/, cli.revokeToken],
  ['GET', /^\/api\/internal\/submissions\/([^/]+)$/, internal.meta],
  ['GET', /^\/api\/internal\/submissions\/([^/]+)\/file$/, internal.file],
  ['POST', /^\/api\/internal\/submissions\/([^/]+)\/result$/, internal.result],
  ['GET', /^\/api\/reviews$/, reviews.list],
  ['GET', /^\/api\/reviews\/([^/]+)\/changes$/, reviews.changes],
  ['POST', /^\/api\/reviews\/([^/]+)$/, reviews.decide],
  ['GET', /^\/api\/catalog$/, catalog.current],
  ['GET', /^\/api\/catalog\/versions\/([^/]+\/[^/]+)$/, catalog.versions],
  ['GET', /^\/api\/catalog\/sources$/, catalog.sources],
  ['GET', /^\/api\/catalog\/sources\/([^/]+)$/, catalog.source],
  ['POST', /^\/api\/internal\/catalog\/missing$/, catalog.missing],
  ['GET', /^\/api\/internal\/catalog\/blobs\/([^/]+)$/, catalog.getBlob],
  ['PUT', /^\/api\/internal\/catalog\/blobs\/([^/]+)$/, catalog.putBlob],
  ['POST', /^\/api\/internal\/catalog\/snapshots$/, catalog.publish]
];

export default {
  /** Daily cron (wrangler.toml [triggers]): delete quarantine objects that outlived intake and files no kept site needs. */
  async scheduled(_controller, env): Promise<void> {
    const released = await sweepQuarantine(env);
    if (released) console.log(`quarantine sweep released ${released} object(s)`);
    const swept = await catalog.sweepCatalog(env);
    if (swept) console.log(`catalog sweep deleted ${swept} file(s)`);
  },

  async fetch(req: Request, env: Env): Promise<Response> {
    const path = new URL(req.url).pathname;
    try {
      for (const [method, pattern, handler] of routes) {
        const m = pattern.exec(path);
        if (m && req.method === method) return await handler(req, env, ...m.slice(1));
      }
      return fail(404, 'Not found');
    } catch (e) {
      if (e instanceof HttpError) return fail(e.status, e.message, e.extra);
      console.error(e);
      return fail(500, 'Something went wrong');
    }
  }
} satisfies ExportedHandler<Env>;
