// Explore: seed the demo data once (tracked on the explore ledger), open the scratch dashboard, report what the widget drew.
//   make widget-explore W=playbook-control-panel ENV=<env> SCRIPT=docubot/widget-playbook-control-panel/explore/01-seed-and-view.mts
// The kit through its tsconfig aliases. The script is .ts on purpose: it loads as CommonJS, which sees
// every name the kit's barrels re-export with `export *` (an .mts script would not).
import { fortisoar } from 'docubot/products/fortisoar';
import { seed, DASHBOARD } from '../seed';
import type { ExploreContext } from 'docubot';

export default async ({ open, track, log }: ExploreContext) => {
  const soar = await open(fortisoar, 'soar');
  const s = await seed(soar, (kind: string, id: string, label?: string) => track({ kind, id, ...(label ? { label } : {}) }));
  log(`seeded: ${JSON.stringify(s)}`);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  const root = soar.page.locator('[data-testid="pcp-root"]').first();
  await root.waitFor({ state: 'visible', timeout: 60_000 });
  const state = await soar.page.evaluate(() => {
    const el = document.querySelector('[data-testid="pcp-root"]') as HTMLElement;
    const sc = window.angular.element(el).scope() ?? {};
    const rows = Array.isArray(sc.playbooks) ? (sc.playbooks as Array<{ name?: string; active?: boolean; kind?: string }>) : [];
    return { title: el.querySelector('[data-testid="pcp-title"]')?.textContent?.trim(), count: el.querySelector('[data-testid="pcp-count"]')?.textContent?.trim(),
      playbooks: rows.map((p) => `${p.name} active=${p.active} kind=${p.kind}`), loading: sc.loading, error: sc.error,
      text: el.innerText.slice(0, 600) };
  });
  log(`widget: ${JSON.stringify(state, null, 1)}`);
};
