// FEATURE TOUR for the C3 chart widget (soarshelf content/widgets/chart-widget-for-dashboards-and-record-views,
// c3ChartsV2 2.0.0), one picture per feature, in the order the package shows them. Every tile runs in the widget's own
// demo mode (each chart type ships a demo fixture), so the pictures show every chart type drawn and depend on no
// record on the box. The scratch dashboard is created through the API, tracked, and removed at teardown.
//
//   01-gallery           (c3c01-01)  six chart types side by side: bar, donut, line, stacked bar, gauge, calendar heatmap
//   02-type-switch       (c3c01-02)  a tile with the chart-type switch, switched from bar to donut by its own buttons
//   03-mitre-heatmap     (c3c01-03)  the MITRE ATT&CK heatmap, full width
//   04-more-types        (c3c01-04)  horizontal bar, stacked area and pie
//   05-settings          (c3c01-05)  the widget's settings dialog (dashboard edit mode, the tile's pencil)
//   06-settings-examples (c3c01-06)  the settings dialog's Examples tab
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=chart-widget-for-dashboards-and-record-views ENV=/path/to/.env.box [ONLY=c3c01-02-type-switch]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'c3ChartsV2-2.0.0';
const DASHBOARD = 'docubot widget capture c3 charts';

// title -> chart type. Titles are unique: the driver finds a tile by its title.
const GALLERY: Array<[string, string]> = [
  ['Alerts by source (bar)', 'bar'],
  ['Alerts by severity (donut)', 'donut'],
  ['Alerts over time (line)', 'line'],
  ['Status by severity (stacked bar)', 'stacked-bar'],
  ['SLA met (gauge)', 'gauge'],
  ['Activity calendar', 'calendar-heatmap'],
];
const MORE: Array<[string, string]> = [
  ['Alerts by source (horizontal bar)', 'horizontal-bar'],
  ['Status by severity (stacked area)', 'stacked-area'],
  ['Alerts by severity (pie)', 'pie'],
];
const SWITCH_TILE = 'Switch the chart type';
const MITRE_TILE = 'MITRE ATT&CK coverage';

const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[c3-charts ${new Date().toISOString().slice(11, 19)}] ${m}`);

function tileConfig(title: string, chartType: string, extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    wid: randomUUID(), title, chartType, demoMode: true, dataMode: 'aggregate', relatedModule: 'alerts',
    groupByField: / by source/.test(title) ? 'source' : 'severity', hideIfEmpty: false, allowTypeSwitch: false,
    ...(chartType.startsWith('stacked') ? { secondaryGroupByField: 'status' } : {}), ...extra,
  };
}

function row(tiles: Array<Record<string, unknown>>, style: string): Record<string, unknown> {
  return { wid: randomUUID(), columns: tiles.map((config) => ({ style, widgets: [{ type: WIDGET_TYPE, config }] })) };
}

let seeding: Promise<void> | undefined;
function needDashboard(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  seeding ??= (async () => {
    const rows = [
      row(GALLERY.slice(0, 3).map(([t, c]) => tileConfig(t, c)), 'col-lg-4'),
      row(GALLERY.slice(3).map(([t, c]) => tileConfig(t, c)), 'col-lg-4'),
      row([tileConfig(SWITCH_TILE, 'bar', { allowTypeSwitch: true, allowedTypes: ['bar', 'horizontal-bar', 'pie', 'donut'] })], 'col-lg-6'),
      row([tileConfig(MITRE_TILE, 'mitre-heatmap')], 'col-lg-12'),
      row(MORE.map(([t, c]) => tileConfig(t, c)), 'col-lg-4'),
    ];
    const body = {
      displayName: DASHBOARD, type: 'rows', templateType: 'dashboard', isDefault: false, hidden: false,
      config: { wid: randomUUID(), metadata: { customTemplateTitle: DASHBOARD }, rows },
    };
    const made = await soar.api<pyfsr.Dashboard>('POST', '/api/3/dashboard', body);
    ctx.scratch.track({ kind: 'dashboard', id: String(made.uuid) });
    log(`scratch dashboard ${made.uuid} carries ${WIDGET_TYPE}`);
  })().catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

async function openDashboard(ctx: StepCtx): Promise<FortisoarSession> {
  const soar = await ctx.open(fortisoar, 'soar');
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  await w.frame(soar.page);
  return soar;
}

export default chapter('widget-chart-widget-for-dashboards-and-record-views', {
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'c3c01-01-gallery': async (ctx) => {
      const soar = await openDashboard(ctx);
      for (const [t] of GALLERY) await w.waitForChart(soar.page, t);
      await w.scrollTo(soar.page, GALLERY[0][0]);
      await soar.shot('01-gallery', { crop: GALLERY.map(([t]) => w.tile(soar.page, t)), cropPadding: 6 });
    },

    'c3c01-02-type-switch': async (ctx) => {
      const soar = await openDashboard(ctx);
      await w.waitForChart(soar.page, SWITCH_TILE);
      await w.scrollTo(soar.page, SWITCH_TILE);
      await w.switchType(soar.page, SWITCH_TILE, 'donut');
      await soar.shot('02-type-switch', { target: w.tile(soar.page, SWITCH_TILE) });
    },

    'c3c01-03-mitre-heatmap': async (ctx) => {
      const soar = await openDashboard(ctx);
      await w.waitForChart(soar.page, MITRE_TILE);
      await w.scrollTo(soar.page, MITRE_TILE);
      await soar.shot('03-mitre-heatmap', { target: w.tile(soar.page, MITRE_TILE) });
    },

    'c3c01-04-more-types': async (ctx) => {
      const soar = await openDashboard(ctx);
      for (const [t] of MORE) await w.waitForChart(soar.page, t);
      await w.scrollTo(soar.page, MORE[0][0]);
      await soar.shot('04-more-types', { crop: MORE.map(([t]) => w.tile(soar.page, t)), cropPadding: 6 });
    },

    'c3c01-05-settings': async (ctx) => {
      const soar = await openDashboard(ctx);
      await soar.ui.dashboards.enterEditMode();
      await soar.ui.dashboards.openWidgetEditDialog(GALLERY[0][0], w.SETTINGS_HEADER);
      await soar.shot('05-settings', { target: w.dialog(soar.page) });
      await soar.ui.dashboards.closeWidgetEditDialog(w.SETTINGS_HEADER);
      await soar.ui.dashboards.gotoDashboards();   // discards the edit session; nothing was saved
    },

    'c3c01-06-settings-examples': async (ctx) => {
      const soar = await openDashboard(ctx);
      await soar.ui.dashboards.enterEditMode();
      await soar.ui.dashboards.openWidgetEditDialog(GALLERY[0][0], w.SETTINGS_HEADER);
      await w.dialog(soar.page).locator('[data-testid="c3-tab-examples"]').click();
      await w.dialog(soar.page).locator('[data-testid="c3-example"]').first().waitFor({ state: 'visible', timeout: 15_000 });
      await soar.shot('06-settings-examples', { target: w.dialog(soar.page) });
      await soar.ui.dashboards.closeWidgetEditDialog(w.SETTINGS_HEADER);
      await soar.ui.dashboards.gotoDashboards();
    },
  },
});
