import { DatabaseSync } from 'node:sqlite';
import { expect, it } from 'vitest';
import { popular, type PopularEnv } from '../functions/api/popular';

function env(rows: [slug: string, day: string][]): PopularEnv {
  const db = new DatabaseSync(':memory:');
  db.exec('CREATE TABLE download_counts (slug TEXT, day TEXT, n INTEGER, PRIMARY KEY (slug, day))');
  const add = db.prepare('INSERT INTO download_counts VALUES (?, ?, 1)');
  for (const r of rows) add.run(...r);
  return { DB: { prepare: (sql) => ({ bind: (...v) => ({ all: async <T>() => ({ results: db.prepare(sql).all(...(v as string[])) as T[] }) }) }) } };
}
const days = (n: number, from = 1) => Array.from({ length: n }, (_, i) => `2026-12-${String(from + i).padStart(2, '0')}`);
const now = Date.parse('2026-12-24T12:00:00Z');
const slugs = async (e: PopularEnv) => ((await (await popular(e, now)).json()) as { slugs: string[] }).slugs;

it('ranks by the days people fetched an item, and skips days when a tool fetched everything', async () => {
  const sweep = days(6, 10).flatMap((d) => Array.from({ length: 50 }, (_, i): [string, string] => [`item-${i}`, d]));
  const rows: [string, string][] = [
    ...sweep,
    ...days(5).map((d): [string, string] => ['five', d]),
    ...days(7).map((d): [string, string] => ['seven', d]),
    ...days(3).map((d): [string, string] => ['three', d]),
    ...days(9).map((d): [string, string] => ['last-year', d.replace('2026', '2025')])
  ];
  expect(await slugs(env(rows))).toEqual(['seven', 'five']);
});

it('answers an empty list without a database', async () => {
  expect(await slugs({})).toEqual([]);
});
