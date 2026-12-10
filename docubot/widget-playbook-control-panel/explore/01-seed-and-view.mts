// Explore: seed the demo data once (tracked on the explore ledger), open the scratch dashboard, report what the widget drew.
//   make widget-explore W=playbook-control-panel ENV=<env> SCRIPT=docubot/widget-playbook-control-panel/explore/01-seed-and-view.mts
// The kit's driver by path: explore scripts load outside the spec's module mapping.
import { fortisoar } from '../../../../TEC/docubot/src/products/fortisoar/product';
import { seed, DASHBOARD } from '../seed';

export default async ({ open, track, log }: any) => {
  const soar = await open(fortisoar, 'soar');
  const s = await seed(soar, (kind: string, id: string, label?: string) => track({ kind, id, ...(label ? { label } : {}) }));
  log(`seeded: ${JSON.stringify(s)}`);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  const root = soar.page.locator('[data-testid="pcp-root"]').first();
  await root.waitFor({ state: 'visible', timeout: 60_000 });
  const state = await soar.page.evaluate(() => {
    const el = document.querySelector('[data-testid="pcp-root"]') as HTMLElement;
    const sc: any = (window as any).angular.element(el).scope();
    return { title: el.querySelector('[data-testid="pcp-title"]')?.textContent?.trim(), count: el.querySelector('[data-testid="pcp-count"]')?.textContent?.trim(),
      playbooks: (sc.playbooks || []).map((p: any) => `${p.name} active=${p.active} kind=${p.kind}`), loading: sc.loading, error: sc.error,
      text: el.innerText.slice(0, 600) };
  });
  log(`widget: ${JSON.stringify(state, null, 1)}`);
};
