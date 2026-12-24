import { loadCollection } from '#lib/data';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, params }) => ({ collection: await loadCollection(fetch, params.slug) });
