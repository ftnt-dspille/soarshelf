// GET /api/popular: the items people download most, as slugs in order. No numbers: most of the raw count is
// tools that fetch the whole catalogue in a day, so a day only counts for an item when fewer than SWEEP items
// were fetched on it, and an item is ranked by how many such days it was fetched on.
export interface PopularEnv {
  DB?: { prepare(sql: string): { bind(...v: unknown[]): { all<T>(): Promise<{ results: T[] }> } } };
}
const SWEEP = 40;
const MIN_DAYS = 4;
const WINDOW_DAYS = 90;
const DAY_S = 86_400;

export const SQL = `WITH recent AS (SELECT slug, day FROM download_counts WHERE day >= ?1),
quiet AS (SELECT day FROM recent GROUP BY day HAVING COUNT(*) < ?2)
SELECT slug FROM recent WHERE day IN (SELECT day FROM quiet) GROUP BY slug HAVING COUNT(*) >= ?3 ORDER BY COUNT(*) DESC, slug LIMIT 12`;

export async function popular(env: PopularEnv, now = Date.now()): Promise<Response> {
  if (!env.DB) return Response.json({ slugs: [] });
  const since = new Date(now - WINDOW_DAYS * DAY_S * 1000).toISOString().slice(0, 10);
  const { results } = await env.DB.prepare(SQL).bind(since, SWEEP, MIN_DAYS).all<{ slug: string }>();
  // The table is read once a day per Cloudflare location, however many people open the home page.
  return Response.json({ slugs: results.map((r) => r.slug) }, { headers: { 'Cache-Control': `public, max-age=${DAY_S}` } });
}

export const onRequestGet = async ({ request, env, waitUntil }: { request: Request; env: PopularEnv; waitUntil: (p: Promise<unknown>) => void }): Promise<Response> => {
  const cache = (caches as unknown as { default: Cache }).default;
  const key = new URL('/api/popular', request.url).href;
  const hit = await cache.match(key);
  if (hit) return hit;
  try {
    const res = await popular(env);
    if (env.DB) waitUntil(cache.put(key, res.clone()));
    return res;
  } catch (e) {
    console.error('popular', e);
    return Response.json({ slugs: [] }, { status: 503 });
  }
};
