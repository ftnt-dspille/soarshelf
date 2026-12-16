// FEATURE PICTURES for the SOC Report widget (soarshelf content/widgets/soc-report, package socreport), one step per
// feature, the settings dialog last:
//   01-overview         the whole report: header, stats, device summary, matching revisions
//   02-header-stats     the header (title, query badge, source and filter line) and the stat tiles, incl. change numbers
//   03-device-summary   the device summary: revisions and change matches per device, with the match rate bars
//   04-revisions        the matching revision cards: device, revision, status tag, change numbers, comments, who installed
//   05-settings         the widget's own settings dialog (dashboard edit mode, the tile's pencil "Edit Widget")
// soarshelf packages all five (its cap is 12), in name order: the pictures read as one tour.
//
// The report reads the incidents module through a query: the incident "FMG SOC report sample - CHG1048213" carries the
// revisions (its description holds the JSON), and the query filter is "name contains CHG1048213".
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=soc-report ENV=/path/to/.env.box [ONLY=soc01-03-device-summary]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'socreport-1.0.2';                         // the package this spec was written for (name-version)
const DASHBOARD = 'docubot widget capture soc-report';
const CHANGE_FILTER = 'CHG1048213';                            // the sample incident's change number (a box record)

const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[soc-report ${new Date().toISOString().slice(11, 19)}] ${m}`);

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
          columns: [{
            style: 'col-lg-12',
            widgets: [{
              type: WIDGET_TYPE,
              config: {
                wid: randomUUID(), title: 'SOC Report', module: 'incidents', selectedField: 'description',
                changeNumberField: 'name', usageMode: 'query',
                query: { logic: 'AND', filters: [{ field: 'name', operator: 'like', value: CHANGE_FILTER }] },
              },
            }],
          }],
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
  await w.waitForReport(soar.page);
}

export default chapter('widget-soc-report', {  // pictures stage under .docubot/staging/widgets/soc-report
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'soc01-01-overview': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('01-overview', { target: w.widget(soar.page) });
    },

    'soc01-02-header-stats': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('02-header-stats', { crop: w.topBand(soar.page), cropPadding: 12 });
    },

    'soc01-03-device-summary': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('03-device-summary', { crop: [w.summary(soar.page)], cropPadding: 40 });
    },

    'soc01-04-revisions': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('04-revisions', { crop: w.firstRevisions(soar.page), cropPadding: 8 });
    },

    'soc01-05-settings': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.ui.dashboards.enterEditMode();
      const dialog = await w.openSettingsDialog(soar.page, w.SETTINGS_HEADER);
      await soar.shot('05-settings', { target: dialog });
      await w.closeSettingsDialog(soar.page, w.SETTINGS_HEADER);
      await soar.ui.dashboards.gotoDashboards();
    },
  },
});
