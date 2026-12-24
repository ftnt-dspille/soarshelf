import { error } from '@sveltejs/kit';
import type { Activity, CollectionPage, ConnectorRef, CuratedCollection, Featured, ItemDetail, SiteIndex, UseCase } from './types';

type Fetch = typeof fetch;

// A prerendered page embeds every file its load fetches. Fetch the index only on pages that list the whole
// catalogue: anywhere else, one changed item would change (and re-upload) the page.
export async function loadIndex(fetch: Fetch): Promise<SiteIndex> {
  const res = await fetch('/data/index.json');
  if (!res.ok) error(500, 'Catalog index is missing. Run the pipeline build or restore the dev fixture.');
  return res.json();
}

export async function loadItem(fetch: Fetch, slug: string): Promise<ItemDetail> {
  // Slugs come from the URL; only allow the shape the pipeline produces.
  if (!/^[a-z0-9][a-z0-9-]{0,80}$/.test(slug)) error(404, 'Not found');
  const res = await fetch(`/data/items/${slug}.json`);
  if (res.status === 404) error(404, 'Not found');
  if (!res.ok) error(500, 'Could not load this item.');
  return res.json();
}

/** Map of connector machine name → display label, from the index or a page's own list. */
export function connectorLabels(index: { connectors: ConnectorRef[] }): Map<string, string> {
  return new Map(index.connectors.map((c) => [c.name, c.label]));
}

/** Map of connector machine name → icon URL, from the connector's package or its Content Hub listing. */
export function connectorIcons(index: { connectors: ConnectorRef[] }): Record<string, string> {
  return Object.fromEntries(index.connectors.filter((c) => c.icon).map((c) => [c.name, c.icon as string]));
}

/** Site-wide change log. Optional like featured: an older build just shows nothing. */
export async function loadActivity(fetch: Fetch): Promise<Activity> {
  const res = await fetch('/data/activity.json');
  return res.ok ? res.json() : { generated: '', events: [] };
}

/** Home-page graphs. Optional: an older build without the file just shows none. */
export async function loadFeatured(fetch: Fetch): Promise<Featured> {
  const res = await fetch('/data/featured.json');
  return res.ok ? res.json() : { items: [], connectorLabels: {} };
}

/** Curated collections. Optional: an older build without the file has none. */
export async function loadCollections(fetch: Fetch): Promise<CuratedCollection[]> {
  const res = await fetch('/data/collections.json');
  return res.ok ? ((await res.json()).collections ?? []) : [];
}

/** One collection with the cards of its items. */
export async function loadCollection(fetch: Fetch, slug: string): Promise<CollectionPage> {
  if (!/^[a-z0-9][a-z0-9-]{0,80}$/.test(slug)) error(404, 'Not found');
  const res = await fetch(`/data/collections/${slug}.json`);
  if (res.status === 404) error(404, 'Not found');
  if (!res.ok) error(500, 'Could not load this collection.');
  return res.json();
}

export async function loadUseCases(fetch: Fetch): Promise<UseCase[]> {
  const res = await fetch('/data/use-cases.json');
  if (!res.ok) error(500, 'Catalog data is missing. Run the pipeline build.');
  return res.json();
}
