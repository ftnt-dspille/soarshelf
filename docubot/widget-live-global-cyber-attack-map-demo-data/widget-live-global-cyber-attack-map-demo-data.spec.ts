// FEATURE PICTURES for the FortiGuard Threat Map (Demo, Enhanced) widget (soarshelf content/widgets/live-global-cyber-attack-map-demo-data),
// one step per feature, the settings dialog last:
//   01-overview        the whole widget: outbreak picker, map (2D), heat layer, attack log
//   02-outbreak-switch another outbreak chosen in the picker: the map and the log reload for it
//   03-heat-off        the map with the heat layer switched off (the attack arcs alone)
//   04-globe-3d        the 3D globe: the map area in the globe projection
//   05-attack-log      the attack log under the map: vulnerability, source and target, severity, type
//   06-settings        the widget's own settings dialog (dashboard edit mode, the tile's pencil "Edit Widget")
// soarshelf packages all six (its cap is 12), in name order: the pictures read as one tour.
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=live-global-cyber-attack-map-demo-data ENV=/path/to/.env.box [ONLY=lmd01-03-heat-off]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'fortiGuardThreatMapDemoEnhanced-2.0.1';   // the package this spec was written for (name-version)
const DASHBOARD = 'docubot widget capture live-global-cyber-attack-map-demo-data';
const SETTINGS_HEADER = 'Edit Threat Map';

// Content policy for a PUBLIC repo: redaction is on. Attack sources and targets are the feed's cities and countries (UI
// content); every IPv4 address and e-mail is masked.
const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[threat-map-demo ${new Date().toISOString().slice(11, 19)}] ${m}`);

async function open(ctx: StepCtx): Promise<FortisoarSession> {
  return ctx.open(fortisoar, 'soar');
}

/** The scratch dashboard that carries the widget (one tile, the widget at the version under test). Built once, tracked
 *  the moment it exists, removed at teardown. */
let seeding: Promise<void> | undefined;
function needDashboard(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  seeding ??= (async () => {
    const body = {
      displayName: DASHBOARD,
      type: 'rows',
      templateType: 'dashboard',
      isDefault: false,
      hidden: false,
      config: {
        wid: randomUUID(),
        metadata: { customTemplateTitle: DASHBOARD },
        rows: [{
          wid: randomUUID(),
          columns: [{ style: 'col-lg-12', widgets: [{ type: WIDGET_TYPE, config: { wid: randomUUID(), title: 'FortiGuard Threat Map (Demo, Enhanced)' } }] }],
        }],
      },
    };
    const made = await soar.api<pyfsr.Dashboard>('POST', '/api/3/dashboard', body);
    ctx.scratch.track({ kind: 'dashboard', id: String(made.uuid) });
    log(`scratch dashboard ${made.uuid} carries ${WIDGET_TYPE}`);
  })().catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

/** Land on the scratch dashboard with the widget loaded and its feed drawn. */
async function openWidget(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  await w.waitForMap(soar.page);
  await w.frame(soar.page);
}

export default chapter('widget-live-global-cyber-attack-map-demo-data', {  // pictures stage under .docubot/staging/widgets/live-global-cyber-attack-map-demo-data
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'lmd01-01-overview': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('01-overview', { target: w.widget(soar.page) });
    },

    'lmd01-02-outbreak-switch': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.pickOutbreak(soar.page, 1);            // the second outbreak in the picker
      await w.frame(soar.page);
      await soar.shot('02-outbreak-switch', { target: w.widget(soar.page) });
    },

    'lmd01-03-heat-off': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.setHeat(soar.page, false);
      await soar.shot('03-heat-off', { target: w.mapArea(soar.page) });
    },

    'lmd01-04-globe-3d': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.setProjection(soar.page, '3d');
      await soar.shot('04-globe-3d', { target: w.mapArea(soar.page) });
    },

    'lmd01-05-attack-log': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('05-attack-log', { target: w.attackLog(soar.page) });
    },

    'lmd01-06-settings': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.ui.dashboards.enterEditMode();
      const dialog = await w.openSettingsDialog(soar.page, SETTINGS_HEADER);
      await soar.shot('06-settings', { target: dialog });
      await w.closeSettingsDialog(soar.page, SETTINGS_HEADER);
      await soar.ui.dashboards.gotoDashboards();   // discards the edit session; nothing was saved
    },
  },
});
