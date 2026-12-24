import { expect, it } from 'vitest';

const loads = import.meta.glob('./routes/**/+*.ts', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;

// docs/data-contract.md, "What a page loads".
it('only pages that list the whole catalogue embed the index', () => {
  const users = Object.keys(loads).filter((f) => /\bloadIndex\b/.test(loads[f]));
  expect(users.sort()).toEqual(['./routes/+page.ts', './routes/browse/+page.ts', './routes/collections/+page.ts', './routes/dev/graphs/+page.ts']);
});

it('the item page loads the playbook viewer on demand', () => {
  const page = import.meta.glob('./routes/items/*/+page.svelte', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
  const [text] = Object.values(page);
  expect(text).toContain("import('#lib/components/PlaybookViewer.svelte')");
  expect(text).not.toMatch(/^\s*import .*PlaybookViewer/m);
});
