// FEATURE PICTURES for the ZTP Run Report widget (soarshelf content/widgets/ztp-run-report), one step per picture:
//   01-overview         the run-group view: narrative headline, summary tiles, time scale
//   02-run-expanded     a run group expanded: its step rows, and the rendered report of a finished step
//   03-date-range       the custom Date range popup: a from-date and time applied, then reopened to show them
//   04-all-charts       the Charts layout, every chart visible together
//   05-one-chart        one chart of the Charts layout (steps over time), zoomed to its frame
//   06-device-grid     the Devices layout: one row per device, expandable to its steps
//   09-settings         the widget's own settings dialog (dashboard edit mode, the tile's pencil "Edit Widget")
//   07-filters          the Filters panel open over the run list
//   08-export-menu      the Export menu (Run Groups, Devices, Steps)
// soarshelf packages all nine (its cap is 12), in name order: the pictures read as one tour.
//
// Every picture is taken of the widget element (or its settings dialog) and nothing else. The scratch dashboard that
// carries the widget is created through the API, tracked on the run's ledger, and removed at teardown.
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=ztp-run-report ENV=/path/to/.env.box [ONLY=zrr01-03-date-range]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { FsrList, pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const TILE = 'Automation run report';                  // the tile's title, as the dashboard shows it
const DASHBOARD = 'docubot widget capture ztp-run-report';
const WIDGET_VERSION = '1.0.60';
const RUN = 'ztpf-1790006405';                           // a finished run group on the reference box: 10 steps, all Complete, with step records
const SETTINGS_TITLE = 'ZTP Run Report -- Settings';

// Content policy for a PUBLIC repo: redaction is on. Device names are placeholders (shownAs, set at run time from the
// box's device list); every IPv4 address is masked; e-mail addresses are masked; dates stay (they are UI content).
const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[ztp-run-report ${new Date().toISOString().slice(11, 19)}] ${m}`);

async function open(ctx: StepCtx): Promise<FortisoarSession> {
  return ctx.open(fortisoar, 'soar');
}

/**
 * The scratch dashboard that carries the widget (one tile, the widget at the version under test). Built once, on the
 * first step that needs it; tracked the moment it exists. Device names on the box are swapped for placeholders here,
 * so no picture shows a lab device name.
 */
let seeding: Promise<void> | undefined;
function needDashboard(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  seeding ??= (async () => {
    const widgetId = randomUUID();
    const rowId = randomUUID();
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
          wid: rowId,
          columns: [{
            style: 'col-lg-12',
            widgets: [{
              type: `ztpRunReport-${WIDGET_VERSION}`,
              config: {
                wid: widgetId, title: TILE, scope: 'latest', layout: 'groups', runGroupLimit: 25, stepPage: 1000,
                groupPage: 500, refreshSecs: 0, showTrend: true, showRunGroups: true, openInNewTab: true,
                autoExpandGroups: 1, prefetchDevices: 4, range: '7d', showTags: true, showRunAutomation: true,
              },
            }],
          }],
        }],
      },
    };
    const made = await soar.api<pyfsr.Dashboard>('POST', '/api/3/dashboard', body);
    ctx.scratch.track({ kind: 'dashboard', id: String(made.uuid) });
    log(`scratch dashboard ${made.uuid} carries ztpRunReport-${WIDGET_VERSION}`);
    const devices = await soar.api<FsrList<pyfsr.BaseRecord>>('GET', '/api/3/ztpf_devices?$limit=200');
    (devices?.['hydra:member'] ?? []).forEach((d, i: number) => {
      if (d?.name) ctx.shownAs(String(d.name), `device-${i + 1}`);
    });
  })().catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

/** Land on the scratch dashboard with the widget loaded, the time scale on All time (7 days holds no runs). */
async function openWidget(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  await w.chooseAllTime(soar.page, TILE);
}

export default chapter('widget-ztp-run-report', {  // pictures stage under .docubot/staging/widgets/ztp-run-report (DOCUBOT_CONTENT_DIR, set by scripts/widget-pictures.sh)
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'zrr01-01-overview': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.frame(soar.page, TILE);
      // The summary and the first 13 run groups: the list is capped, the rest of the page is not drawn.
      await soar.shot('01-overview', { crop: w.band(soar.page, TILE, w.runRows(soar.page, TILE).nth(12)), cropPadding: 8 });
    },

    'zrr01-02-run-expanded': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.expandRun(soar.page, TILE, RUN);
      await w.openStepReport(soar.page, TILE, RUN);   // one finished step's rendered report, opened in the run
      // The expanded run group itself: a bounded element (its 15 steps and the open report), not the whole widget.
      await soar.shot('02-run-expanded', { target: w.runRow(soar.page, TILE, RUN) });
    },

    'zrr01-03-date-range': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      // A window whose run groups HAVE step records on the reference box: five groups created 2026-09-21, 70 steps.
      await w.setCustomRange(soar.page, TILE, { from: { date: '2026-09-21', time: '00:00' }, to: { date: '2026-09-21', time: '23:59' } }, true);
      await w.reopenCustomRange(soar.page, TILE);
      await w.frame(soar.page, TILE);
      await soar.shot('03-date-range', { crop: w.band(soar.page, TILE, w.customRangePopup(soar.page, TILE), w.runRows(soar.page, TILE).nth(4)), cropPadding: 8 });
    },

    'zrr01-04-all-charts': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseLayout(soar.page, TILE, 'charts');
      await w.waitForLineChart(soar.page, TILE);
      await w.frame(soar.page, TILE);
      // Every chart of the Charts layout, together: the layout's body is the frame.
      await soar.shot('04-all-charts', { crop: w.band(soar.page, TILE, w.chartsBody(soar.page, TILE)), cropPadding: 8 });
    },

    'zrr01-05-one-chart': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseLayout(soar.page, TILE, 'charts');
      await w.waitForLineChart(soar.page, TILE);
      await w.frame(soar.page, TILE);
      // One chart, zoomed: its frame only (steps over time).
      await soar.shot('05-one-chart', { crop: w.band(soar.page, TILE, w.widget(soar.page, TILE).locator('[data-testid="rr-chart-line-mount"]').first()), cropPadding: 8 });
    },

    'zrr01-06-device-grid': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseLayout(soar.page, TILE, 'grid');
      await w.frame(soar.page, TILE);
      // The first 15 device rows: a list view is capped, not drawn to its 42nd device.
      await soar.shot('06-device-grid', { crop: w.band(soar.page, TILE, w.deviceRows(soar.page, TILE).nth(14)), cropPadding: 8 });
    },

    'zrr01-09-settings': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.ui.dashboards.enterEditMode();
      await soar.ui.dashboards.openWidgetEditDialog(TILE);
      const dialog = soar.page.locator('.modal-content').filter({ hasText: SETTINGS_TITLE }).last();
      await soar.shot('09-settings', { target: dialog });
      await soar.ui.dashboards.closeWidgetEditDialog();
      await soar.ui.dashboards.gotoDashboards();   // discards the edit session; nothing was saved
    },

    'zrr01-07-filters': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.openFilters(soar.page, TILE);
      await w.frame(soar.page, TILE);
      await soar.shot('07-filters', { crop: w.band(soar.page, TILE, w.runRows(soar.page, TILE).nth(5)), cropPadding: 8 });
    },

    'zrr01-08-export-menu': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.openExportMenu(soar.page, TILE);
      await w.frame(soar.page, TILE);
      await soar.shot('08-export-menu', { crop: w.band(soar.page, TILE, w.runRows(soar.page, TILE).nth(5)), cropPadding: 8 });
      await w.closeExportMenu(soar.page);
    },
  },
});
