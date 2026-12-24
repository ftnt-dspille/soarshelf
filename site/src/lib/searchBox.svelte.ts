// The search dialog's state, and its data: downloaded once, the first time someone searches.
import { createSiteSearch, type Group } from './siteSearch';

class SearchBox {
  open = $state(false);
  q = $state('');
  #index: Promise<(q: string) => Group[]> | null = null;

  show(q = '') {
    this.q = q;
    this.open = true;
  }

  index(): Promise<(q: string) => Group[]> {
    this.#index ??= fetch('/data/search.json')
      .then((r) => {
        if (!r.ok) throw new Error(`search data: ${r.status}`);
        return r.json();
      })
      .then(createSiteSearch)
      .catch((e) => {
        this.#index = null; // the next try downloads it again
        throw e;
      });
    return this.#index;
  }
}

export const searchBox = new SearchBox();
