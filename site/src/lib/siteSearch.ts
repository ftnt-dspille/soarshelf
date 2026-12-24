// The search that opens from any page: what connectors can do, then playbooks and items. No Svelte, no DOM.
import MiniSearch from 'minisearch';
import { indexTerm } from './filter';
import type { ItemType, SearchData } from './types';

export interface Hit {
  id: string;
  title: string;
  /** What it does, or which item a playbook is in. */
  detail: string;
  item: { slug: string; type: ItemType; name: string; icon: string | null };
  href: string;
}
export type GroupId = 'actions' | 'items' | 'playbooks';
export interface Group {
  id: GroupId;
  label: string;
  hits: Hit[];
}

const LABEL: Record<GroupId, string> = { actions: 'Actions', items: 'Connectors, widgets, packs and playbooks', playbooks: 'Inside playbooks' };

const words = (s: string) => s.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];

export function createSiteSearch(data: SearchData): (q: string) => Group[] {
  const items = data.items.map(([slug, type, name, summary, icon]) => ({ slug, type, name, summary, icon }));
  const item = (n: number) => items[n];
  const hits: Record<GroupId, Hit[]> = {
    actions: data.actions.map(([n, op, title, detail], i) => ({
      id: `a${i}`, title, detail, item: item(n), href: `/items/${item(n).slug}#action/${encodeURIComponent(op)}`
    })),
    items: items.map((it, i) => ({ id: `i${i}`, title: it.name, detail: it.summary, item: it, href: `/items/${it.slug}` })),
    playbooks: data.playbooks.map(([n, key, title], i) => ({
      id: `p${i}`, title, detail: item(n).name, item: item(n), href: `/items/${item(n).slug}#playbooks/${key}`
    }))
  };
  const index = (rows: Hit[]) => {
    const ms = new MiniSearch<Hit>({
      fields: ['title', 'product', 'detail'],
      extractField: (h, f) => (f === 'product' ? h.item.name : (h[f as 'id' | 'title' | 'detail'] as string)),
      processTerm: indexTerm,
      searchOptions: {
        processTerm: (t: string) => t.toLowerCase(),
        boost: { title: 5, product: 2 },
        prefix: true,
        fuzzy: (t: string) => (t.length > 4 ? 0.2 : false),
        combineWith: 'AND'
      }
    });
    ms.addAll(rows);
    const byId = new Map(rows.map((h) => [h.id, h]));
    return (q: string) => ms.search(q).map((r) => byId.get(String(r.id))!);
  };
  const find = { actions: index(hits.actions), items: index(hits.items), playbooks: index(hits.playbooks) };

  return (q) => {
    const asked = words(q);
    if (!asked.length) return [];
    const found: Record<GroupId, Hit[]> = { actions: find.actions(q), items: find.items(q), playbooks: find.playbooks(q) };
    // Someone typing a product's name wants the product; anything else reads as something to do.
    // Playbooks and packs are titled by what they do ("Create Jira tickets"), so they don't count as names.
    const named = found.items.some((h) => {
      if (h.item.type !== 'connector' && h.item.type !== 'widget') return false;
      const name = words(h.title).flatMap(indexTerm);
      return asked.every((w) => name.some((n) => n.startsWith(w)));
    });
    const order: GroupId[] = named ? ['items', 'actions', 'playbooks'] : ['actions', 'items', 'playbooks'];
    return order.filter((id) => found[id].length).map((id) => ({ id, label: LABEL[id], hits: found[id] }));
  };
}
