// FEATURE PICTURES for the Multi-Module Count widget (soarshelf content/widgets/multi-module-count, v1.0.2): one step per
// feature, the settings dialog last:
//   01-overview      the combined count over three modules (alerts, incidents, indicators), with the per-module breakdown
//   02-partial       a module that cannot be counted is shown as failed and the total is marked partial
//   03-settings      the widget's own settings dialog (dashboard edit mode, the tile's pencil "Edit Widget"): title, the
//                    module list, a custom label and the filter criteria per module
// soarshelf packages all three (its cap is 12), in name order: the pictures read as one tour.
//
// The counts are the box's own records: every module counts what is not Closed (the filter lives in each module's
// settings). Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=multi-module-count ENV=/path/to/.env.box [ONLY=mmc01-02-partial]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'multiModuleCount-1.0.2';   // the package this spec was written for (name-version)
const DASH_OVERVIEW = 'docubot widget capture multi-module-count';
const DASH_PARTIAL = 'docubot widget capture multi-module-count partial';

// Content policy for a PUBLIC repo: redaction is on. Module labels and counts are UI content; every IPv4 address and
// e-mail is masked (the widget shows no addresses; the policy covers what a box might show).
const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[multi-module-count ${new Date().toISOString().slice(11, 19)}] ${m}`);

/** A module entry: records whose status is not Closed (indicators keep their status in indicatorStatus). */
function entry(module: string, label: string, statusField = 'status.itemValue') {
  return { module, label, query: { logic: 'AND', filters: [{ field: statusField, operator: 'nin', value: ['Closed'] }] } };
}

function dashboard(name: string, modules: unknown[]) {
  return {
    displayName: name,
    type: 'rows',
    templateType: 'dashboard',
    isDefault: false,
    hidden: false,
    config: {
      wid: randomUUID(),
      metadata: { customTemplateTitle: name },
      rows: [{
        wid: randomUUID(),
        columns: [{ style: 'col-lg-12', widgets: [{ type: WIDGET_TYPE, config: { wid: randomUUID(), title: 'Open records', modules } }] }],
      }],
    },
  };
}

async function open_(ctx: StepCtx): Promise<FortisoarSession> {
  return ctx.open(fortisoar, 'soar');
}

/** The scratch dashboards that carry the widget. Each is built once, tracked the moment it exists, removed at teardown. */
const seeding = new Map<string, Promise<void>>();
function needDashboard(ctx: StepCtx, soar: FortisoarSession, name: string, body: unknown): Promise<void> {
  if (!seeding.has(name)) {
    seeding.set(name, (async () => {
      const made = await soar.api<pyfsr.Dashboard>('POST', '/api/3/dashboard', body);
      ctx.scratch.track({ kind: 'dashboard', id: String(made.uuid) });
      log(`scratch dashboard ${made.uuid} carries ${WIDGET_TYPE}`);
    })().catch((e) => { seeding.delete(name); throw e; }));
  }
  return seeding.get(name)!;
}

async function openWidget(ctx: StepCtx, soar: FortisoarSession, name: string, body: unknown, rows: number): Promise<void> {
  await needDashboard(ctx, soar, name, body);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(name);
  await w.waitForCount(soar.page, rows);
}

const OVERVIEW_MODULES = [
  entry('alerts', 'Alerts'),
  entry('incidents', 'Incidents'),
  entry('indicators', 'Indicators', 'indicatorStatus.itemValue'),
];
// A module the box cannot count (no such module here): the widget keeps the others and marks the total partial.
const PARTIAL_MODULES = [
  entry('alerts', 'Alerts'),
  entry('incidents', 'Incidents'),
  entry('indicators', 'Indicators', 'indicatorStatus.itemValue'),
  entry('vulnerabilities', 'Vulnerabilities'),
];

export default chapter('widget-multi-module-count', {  // pictures stage under .docubot/staging/widgets/multi-module-count
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'mmc01-01-overview': async (ctx) => {
      const soar = await open_(ctx);
      await openWidget(ctx, soar, DASH_OVERVIEW, dashboard(DASH_OVERVIEW, OVERVIEW_MODULES), 3);
      await soar.shot('01-overview', { crop: [w.widget(soar.page)], cropPadding: 8 });
    },

    'mmc01-02-partial': async (ctx) => {
      const soar = await open_(ctx);
      await openWidget(ctx, soar, DASH_PARTIAL, dashboard(DASH_PARTIAL, PARTIAL_MODULES), 4);
      await soar.shot('02-partial', { crop: [w.widget(soar.page)], cropPadding: 8 });
    },

    'mmc01-03-settings': async (ctx) => {
      const soar = await open_(ctx);
      await openWidget(ctx, soar, DASH_OVERVIEW, dashboard(DASH_OVERVIEW, OVERVIEW_MODULES), 3);
      await soar.ui.dashboards.enterEditMode();
      const dialog = await w.openSettingsDialog(soar.page);
      await soar.shot('03-settings', { target: dialog });
      await w.closeSettingsDialog(soar.page);
      await soar.ui.dashboards.gotoDashboards();   // discards the edit session; nothing was saved
    },
  },
});
