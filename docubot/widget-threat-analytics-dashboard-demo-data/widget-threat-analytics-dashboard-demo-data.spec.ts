// FEATURE PICTURES for the FortiGuard Threat Analytics (Demo, Enhanced) widget (soarshelf
// content/widgets/threat-analytics-dashboard-demo-data), one step per feature, the settings dialog last:
//   01-overview        the whole widget: filters, KPI tiles, the attack map, the threat / country / industry cards
//   02-filter-applied  a 14-day window and a country chosen in the pickers, then applied (the chip shows the filter)
//   03-attack-map      the map of malware events by country, with the top-countries list
//   04-exploit-view    the same map switched to the exploit attempts view
//   05-country-cards   a country picked on the map: the cards filter to it
//   06-threat-drawer   a threat opened from the cards: its drill-down drawer (rank, events, daily rate by window)
//   07-settings        the widget's own settings dialog (dashboard edit mode, the tile's pencil "Edit Widget")
// soarshelf packages all seven (its cap is 12), in name order: the pictures read as one tour.
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=threat-analytics-dashboard-demo-data ENV=/path/to/.env.box [ONLY=tad01-03-attack-map]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'fortiGuardThreatAnalyticsDemoEnhanced-2.0.1';  // the package this spec was written for (name-version)
const DASHBOARD = 'docubot widget capture threat-analytics-dashboard-demo-data';
const SETTINGS_HEADER = '';   // unused: the dialog is found by its Save button

const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[threat-analytics ${new Date().toISOString().slice(11, 19)}] ${m}`);

async function open(ctx: StepCtx): Promise<FortisoarSession> {
  return ctx.open(fortisoar, 'soar');
}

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
          columns: [{ style: 'col-lg-12', widgets: [{ type: WIDGET_TYPE, config: { wid: randomUUID(), title: 'FortiGuard Threat Analytics (Demo, Enhanced)' } }] }],
        }],
      },
    };
    const made = await soar.api<pyfsr.Dashboard>('POST', '/api/3/dashboard', body);
    ctx.scratch.track({ kind: 'dashboard', id: String(made.uuid) });
    log(`scratch dashboard ${made.uuid} carries ${WIDGET_TYPE}`);
  })().catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

async function openWidget(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  await w.frame(soar.page);
  await w.waitForData(soar.page);
}

export default chapter('widget-threat-analytics-dashboard-demo-data', {  // pictures stage under .docubot/staging/widgets/threat-analytics-dashboard-demo-data
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'tad01-01-overview': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('01-overview', { target: w.widget(soar.page) });
    },

    'tad01-02-filter-applied': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseRange(soar.page, 'Last 14 Days');
      await w.pickCountry(soar.page, 'China');
      await w.applyFilters(soar.page);
      await w.frame(soar.page);
      await soar.shot('02-filter-applied', { crop: [w.filters(soar.page), w.kpis(soar.page)], cropPadding: 8 });
    },

    'tad01-03-attack-map': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('03-attack-map', { crop: [w.mapDrawing(soar.page)], cropPadding: 24 });
    },

    'tad01-04-exploit-view': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.setMapView(soar.page, 'Exploits');
      await soar.shot('04-exploit-view', { crop: [w.mapDrawing(soar.page)], cropPadding: 24 });
    },

    'tad01-05-country-cards': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.pickTopCountry(soar.page, 0);
      await soar.shot('05-country-cards', { target: w.sections(soar.page) });
    },

    'tad01-06-threat-drawer': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.openThreat(soar.page, 0);
      await soar.shot('06-threat-drawer', { target: w.drawer(soar.page) });
      await w.closeThreat(soar.page);
    },

    'tad01-07-settings': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.ui.dashboards.enterEditMode();
      const dialog = await w.openSettingsDialog(soar.page, SETTINGS_HEADER);
      await soar.shot('07-settings', { target: dialog });
      await w.closeSettingsDialog(soar.page, SETTINGS_HEADER);
      await soar.ui.dashboards.gotoDashboards();
    },
  },
});
