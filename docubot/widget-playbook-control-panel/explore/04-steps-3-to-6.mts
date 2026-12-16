// Explore: drive steps 03 (records + bulk), 04 (runs), 05 (inputs) and 06 (configuration) once with the driver's own calls
// on the seeded state, one at a time, logging what each reached. Answers the pending input at the end (as step 05 does).
import { fortisoar } from '../../../../TEC/docubot/src/products/fortisoar/product';
import { DASHBOARD, COLLECTION } from '../seed';
import * as w from '../driver';
import type { FsrList } from '../../../../TEC/docubot/src/products/fortisoar/record-types';
import type { BaseRecord } from '../../../../TEC/docubot/src/products/fortisoar/pyfsr-types.generated';
import type { ExploreContext } from '../../../../TEC/docubot/src/core/explore-script';

export default async ({ open, log }: ExploreContext) => {
  const soar = await open(fortisoar, 'soar');
  const one = async (module: string, name: string) => String((await soar.api<FsrList<BaseRecord>>('GET', `/api/3/${module}?name=${encodeURIComponent(name)}`))['hydra:member'][0]?.uuid);
  const triage = await one('alerts', 'Suspicious PowerShell spawned by Office macro (FIN-WS-0142)');
  const beacon = await one('alerts', 'Periodic beacon to a newly registered domain from the Accounting VLAN');
  const inc = await one('incidents', 'Credential phishing campaign against finance approvers');
  const view = async () => {
    await soar.ui.dashboards.gotoDashboards();
    await soar.ui.dashboards.selectDashboard(DASHBOARD);
    await w.waitForCollection(soar.page, COLLECTION, 3);
  };
  const step = async (id: string, fn: () => Promise<void>) => {
    const t = Date.now();
    try { await fn(); log(`${id}: OK in ${Math.round((Date.now() - t) / 1000)}s`); }
    catch (e) { log(`${id}: FAILED ${String(e).split('\n').slice(0, 6).join(' | ')}`); throw e; }
  };
  await step('03-records', async () => { await view(); await w.openPanel(soar.page, 'records'); await w.waitForRecords(soar.page, [triage, beacon, inc]); await w.selectRecordsForBulk(soar.page, [triage, inc]); });
  await step('04-runs', async () => { await view(); await w.openPanel(soar.page, 'runs'); await w.waitForRuns(soar.page, 3); });
  await step('05-inputs', async () => { await view(); await w.openPanel(soar.page, 'inputs'); const id = await w.waitForPendingInput(soar.page); await w.selectPendingInput(soar.page, id); await w.answerPendingInput(soar.page, 'Keep monitoring'); });
  await step('06-configuration', async () => { await view(); await soar.ui.dashboards.enterEditMode(); await w.openConfigDialog(soar.page, COLLECTION); await w.closeConfigDialog(soar.page); await soar.ui.dashboards.gotoDashboards(); });
};
