import { loadItem } from '#lib/data';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, params }) => ({ item: await loadItem(fetch, params.slug) });
