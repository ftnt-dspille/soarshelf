// Pure search + facet logic for /browse. No Svelte, no DOM: unit-tested in filter.test.ts.
import MiniSearch from 'minisearch';
import { byLastChange } from './format';
import type { ConnectorFacet, HubStatus, ItemSummary, ItemType, TestResult, UseCase } from './types';

export type SortKey = 'relevance' | 'newest' | 'updated' | 'name';

export interface FilterState {
  q: string;
  types: ItemType[];
  useCases: string[];
  connectors: string[];
  hub: HubStatus[];
  triggers: string[];
  tested: TestResult[];
  noCode: boolean;
  /** Connectors only: the grade report lists at least one gap for them. */
  needsWork: boolean;
  sort: SortKey;
}

export type FacetKey = 'types' | 'useCases' | 'connectors' | 'hub' | 'triggers' | 'tested';

export const EMPTY_FILTERS: FilterState = {
  q: '',
  types: [],
  useCases: [],
  connectors: [],
  hub: [],
  triggers: [],
  tested: [],
  noCode: false,
  needsWork: false,
  sort: 'relevance'
};

const ITEM_TYPES: ItemType[] = ['playbook', 'solution-pack', 'connector', 'widget'];
const HUB: HubStatus[] = ['complete', 'version-mismatch', 'needs-custom'];
const TESTED: TestResult[] = ['ran', 'imported'];
const SORTS: SortKey[] = ['relevance', 'newest', 'updated', 'name'];

// URL param names are short so shared links stay readable.
const PARAM: Record<FacetKey, string> = {
  types: 'type',
  useCases: 'uc',
  connectors: 'conn',
  hub: 'hub',
  triggers: 'trigger',
  tested: 'tested'
};

function list(params: { get(name: string): string | null }, key: string): string[] {
  return (params.get(key) ?? '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
}

// `page.url.searchParams` is a SvelteKit ReadonlyURLSearchParams; a plain
// URLSearchParams satisfies the same shape, so accept both structurally.
export function parseFilters(params: { get(name: string): string | null }): FilterState {
  const sort = params.get('sort') as SortKey;
  return {
    q: params.get('q') ?? '',
    types: list(params, PARAM.types).filter((t): t is ItemType => ITEM_TYPES.includes(t as ItemType)),
    useCases: list(params, PARAM.useCases),
    connectors: list(params, PARAM.connectors),
    hub: list(params, PARAM.hub).filter((h): h is HubStatus => HUB.includes(h as HubStatus)),
    triggers: list(params, PARAM.triggers),
    tested: list(params, PARAM.tested).filter((t): t is TestResult => TESTED.includes(t as TestResult)),
    noCode: params.get('nocode') === '1',
    needsWork: params.get('needswork') === '1',
    sort: SORTS.includes(sort) ? sort : 'relevance'
  };
}

export function serializeFilters(f: FilterState): string {
  const p = new URLSearchParams();
  if (f.q.trim()) p.set('q', f.q.trim());
  for (const k of Object.keys(PARAM) as FacetKey[]) {
    if (f[k].length) p.set(PARAM[k], f[k].join(','));
  }
  if (f.noCode) p.set('nocode', '1');
  if (f.needsWork) p.set('needswork', '1');
  if (f.sort !== 'relevance') p.set('sort', f.sort);
  const s = p.toString();
  return s ? `?${s}` : '';
}

export function activeFilterCount(f: FilterState): number {
  return (
    f.types.length + f.useCases.length + f.connectors.length + f.hub.length + f.triggers.length + f.tested.length +
    (f.noCode ? 1 : 0) + (f.needsWork ? 1 : 0)
  );
}

/** A connector the grade report lists at least one gap for; the "Needs work" filter keeps these. */
function hasGaps(item: ItemSummary): boolean {
  return item.type === 'connector' && (item.gapCount ?? 0) > 0;
}

export interface Search {
  /** slug → relevance score; null when the query is empty (everything matches). */
  scores(q: string): Map<string, number> | null;
}

// Product names are one word with a vendor prefix ("FortiAIGate"), and matching only works
// from the start of a word: index the name without the prefix too, so "aigate" finds it.
export function indexTerm(term: string): string | string[] {
  const t = term.toLowerCase();
  const m = /^forti(\w{2,})$/.exec(t);
  return m ? [t, m[1]] : t;
}

export function createSearch(items: ItemSummary[], connectors: ConnectorFacet[], useCases: UseCase[]): Search {
  const connLabel = new Map(connectors.map((c) => [c.name, c.label]));
  const ucLabel = new Map(useCases.map((u) => [u.id, u.label]));
  const ms = new MiniSearch<Record<string, string>>({
    idField: 'slug',
    fields: ['title', 'displayName', 'summary', 'tags', 'connectors', 'triggers', 'useCases', 'playbooks', 'forkOf'],
    processTerm: indexTerm,
    searchOptions: {
      processTerm: (term: string) => term.toLowerCase(),
      boost: { title: 3, displayName: 3, connectors: 2, tags: 1.5, playbooks: 1.5 },
      prefix: true,
      // Typo tolerance only for longer words: on a short one a single edit is
      // most of the word ("dad" would match "bad" and "add").
      fuzzy: (term: string) => (term.length > 4 ? 0.2 : false),
      combineWith: 'AND'
    }
  });
  ms.addAll(
    items.map((i) => ({
      slug: i.slug,
      title: i.title,
      displayName: i.displayName ?? '',
      summary: i.summary,
      tags: i.tags.join(' '),
      connectors: i.connectors.map((c) => `${c} ${connLabel.get(c) ?? ''}`).join(' '),
      triggers: i.triggers.join(' '),
      useCases: i.useCases.map((u) => ucLabel.get(u) ?? u).join(' '),
      playbooks: (i.playbooks ?? []).flat().join(' '),
      // A renamed fork of a hub connector isn't findable by its original's name otherwise.
      forkOf: i.enhanced ? `${i.enhanced.connector} ${i.enhanced.label}` : ''
    }))
  );
  return {
    scores(q) {
      const query = q.trim();
      if (!query) return null;
      let hits = ms.search(query);
      // Fall back to OR when every-word matching finds nothing.
      if (!hits.length) hits = ms.search(query, { combineWith: 'OR' });
      return new Map(hits.map((h) => [String(h.id), h.score]));
    }
  };
}

/**
 * The playbook a search found an item through, when its own title and summary
 * don't explain the match: the card names it and links straight to it.
 * `key` is the viewer's collection:playbook position.
 */
export function matchedPlaybook(item: ItemSummary, q: string): { name: string; key: string } | null {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length || !item.playbooks?.length) return null;
  const has = (text: string) => words.every((w) => text.toLowerCase().includes(w));
  if (has(`${item.title} ${item.displayName ?? ''} ${item.summary}`)) return null;
  for (const [ci, names] of item.playbooks.entries())
    for (const [pi, name] of names.entries()) if (has(name)) return { name, key: `${ci}:${pi}` };
  return null;
}

function matchesFacet(item: ItemSummary, f: FilterState, key: FacetKey): boolean {
  const sel = f[key] as string[];
  if (!sel.length) return true;
  switch (key) {
    case 'types':
      return sel.includes(item.type);
    case 'hub':
      return sel.includes(item.hubStatus);
    case 'useCases':
      return item.useCases.some((u) => sel.includes(u));
    case 'connectors':
      return item.connectors.some((c) => sel.includes(c));
    case 'triggers':
      return item.triggers.some((t) => sel.includes(t));
    case 'tested':
      return !!item.tested && sel.includes(item.tested.result);
  }
}

/** Items matching every facet except `skip` (used for counts) plus the search and no-code toggle. */
function matches(item: ItemSummary, f: FilterState, scores: Map<string, number> | null, skip?: FacetKey): boolean {
  if (scores && !scores.has(item.slug)) return false;
  if (f.noCode && item.hasCode) return false;
  if (f.needsWork && !hasGaps(item)) return false;
  for (const k of Object.keys(PARAM) as FacetKey[]) {
    if (k !== skip && !matchesFacet(item, f, k)) return false;
  }
  return true;
}

export function applyFilters(items: ItemSummary[], f: FilterState, search: Search): ItemSummary[] {
  const scores = search.scores(f.q);
  const out = items.filter((i) => matches(i, f, scores));
  const byName = (a: ItemSummary, b: ItemSummary) => a.title.localeCompare(b.title);
  const byNewest = (a: ItemSummary, b: ItemSummary) => b.published.localeCompare(a.published) || byName(a, b);
  const byUpdated = (a: ItemSummary, b: ItemSummary) => byLastChange(a, b) || byNewest(a, b);
  if (f.sort === 'name') return out.sort(byName);
  if (f.sort === 'updated') return out.sort(byUpdated);
  if (f.sort === 'newest' || !scores) return out.sort(byNewest);
  return out.sort((a, b) => scores.get(b.slug)! - scores.get(a.slug)! || byName(a, b));
}

/**
 * Counts per facet value, computed against everything else that's selected
 * (so picking one connector still shows how many items the others would add).
 */
export function facetCounts(items: ItemSummary[], f: FilterState, search: Search): Record<FacetKey, Map<string, number>> {
  const scores = search.scores(f.q);
  const out = {} as Record<FacetKey, Map<string, number>>;
  for (const key of Object.keys(PARAM) as FacetKey[]) {
    const counts = new Map<string, number>();
    for (const item of items) {
      if (!matches(item, f, scores, key)) continue;
      const values =
        key === 'types'
          ? [item.type]
          : key === 'hub'
            ? [item.hubStatus]
            : key === 'tested'
              ? item.tested
                ? [item.tested.result]
                : []
              : (item[key] as string[]);
      for (const v of new Set(values)) counts.set(v, (counts.get(v) ?? 0) + 1);
    }
    out[key] = counts;
  }
  return out;
}

export function toggle<T extends string>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}
