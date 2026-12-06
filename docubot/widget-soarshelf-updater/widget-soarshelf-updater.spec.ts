// FEATURE TOUR for Soarshelf Updates (soarshelf content/widgets/soarshelf-updater, soarshelfUpdater 1.0.0): one picture
// per feature. The table reads the box's installed widgets and connectors and the public soarshelf catalog. The scratch
// dashboard is created through the API, tracked, and removed at teardown.
//
//   01-list        (su01-01)  the updater: each soarshelf item with its installed version, the latest, and its status
//   02-connector   (su01-02)  a connector row: Update in FortiSOAR with the soarshelf download link
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=soarshelf-updater ENV=/path/to/.env.box [ONLY=su01-02-connector]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'soarshelfUpdater-1.0.0';
const DASHBOARD = 'docubot widget capture soarshelf-updater';

const IPV4 = /\b(?!(?:192\.0\.2|198\.51\.100|203\.0\.113)\.)\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[soarshelf-updater ${new Date().toISOString().slice(11, 19)}] ${m}`);

let seeding: Promise<void> | undefined;
function needDashboard(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  seeding ??= (async () => {
    const body = {
      displayName: DASHBOARD, type: 'rows', templateType: 'dashboard', isDefault: false, hidden: false,
      config: {
        wid: randomUUID(), metadata: { customTemplateTitle: DASHBOARD },
        rows: [{ wid: randomUUID(), columns: [{ style: 'col-lg-12', widgets: [{ type: WIDGET_TYPE, config: { wid: randomUUID(), title: 'Soarshelf Updates', openInNewTab: true } }] }] }],
      },
    };
    const made: any = await soar.api('POST', '/api/3/dashboard', body);
    ctx.scratch.track({ kind: 'dashboard', id: String(made.uuid) });
    log(`scratch dashboard ${made.uuid} carries ${WIDGET_TYPE}`);
  })().catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

async function openUpdater(ctx: StepCtx): Promise<FortisoarSession> {
  const soar = await ctx.open(fortisoar, 'soar');
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  await w.frame(soar.page);
  await w.waitForRows(soar.page);
  return soar;
}

export default chapter('widget-soarshelf-updater', {
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'su01-01-list': async (ctx) => {
      const soar = await openUpdater(ctx);
      await soar.shot('01-list', { target: w.root(soar.page) });
    },

    'su01-02-connector': async (ctx) => {
      const soar = await openUpdater(ctx);
      await w.connectorRow(soar.page).waitFor({ state: 'visible', timeout: 90_000 });
      await w.connectorRow(soar.page).scrollIntoViewIfNeeded();
      await w.settle(soar.page);
      await soar.shot('02-connector', { target: w.table(soar.page) });
    },
  },
});
