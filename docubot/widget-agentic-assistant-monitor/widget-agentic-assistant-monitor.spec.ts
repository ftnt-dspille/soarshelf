// FEATURE TOUR for the Agentic Assistant Monitor (soarshelf content/widgets/agentic-assistant-monitor,
// agenticAssistantMonitor 1.1.8), one picture per tab that carries real data. The Monitor reads the box's agent usage,
// turns and audit log, so the pictures show what the assistant has really done on the box. Tabs with no data on the
// box (escalations, live sessions, approvals, scheduled hunts, shift summary, autonomy policy) are not pictured.
// The scratch dashboard is created through the API, tracked, and removed at teardown.
//
//   01-usage    (amm01-01)  the Usage tab: agent turns, tokens and cost over time, pending approvals
//   02-users    (amm01-02)  the Users tab: per-user turns, tokens, cost and share
//   03-audit    (amm01-03)  the Audit Trail: the newest model calls, with model, intent, tokens and status
//   04-settings (amm01-04)  the widget's settings dialog (dashboard edit mode, the tile's pencil)
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=agentic-assistant-monitor ENV=/path/to/.env.box [ONLY=amm01-01-usage]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, openMonitorTab, trimMonitorRows, type FortisoarSession } from 'docubot/products/fortisoar';
import type { pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'agenticAssistantMonitor-1.1.8';
const DASHBOARD = 'docubot widget capture agentic monitor';

const IPV4 = /\b(?!(?:192\.0\.2|198\.51\.100|203\.0\.113)\.)\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[agentic-monitor ${new Date().toISOString().slice(11, 19)}] ${m}`);

let seeding: Promise<void> | undefined;
function needDashboard(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  seeding ??= (async () => {
    const body = {
      displayName: DASHBOARD, type: 'rows', templateType: 'dashboard', isDefault: false, hidden: false,
      config: {
        wid: randomUUID(), metadata: { customTemplateTitle: DASHBOARD },
        rows: [{ wid: randomUUID(), columns: [{ style: 'col-lg-12', widgets: [{ type: WIDGET_TYPE, config: { wid: randomUUID(), title: 'Agentic Assistant Monitor', openInNewTab: true } }] }] }],
      },
    };
    const made = await soar.api<pyfsr.Dashboard>('POST', '/api/3/dashboard', body);
    ctx.scratch.track({ kind: 'dashboard', id: String(made.uuid) });
    log(`scratch dashboard ${made.uuid} carries ${WIDGET_TYPE}`);
  })().catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

async function openMonitor(ctx: StepCtx): Promise<FortisoarSession> {
  const soar = await ctx.open(fortisoar, 'soar');
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  await w.frame(soar.page);
  return soar;
}

export default chapter('widget-agentic-assistant-monitor', {
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'amm01-01-usage': async (ctx) => {
      const soar = await openMonitor(ctx);
      await openMonitorTab(soar.page, 'overview');
      await soar.shot('01-usage', { target: w.root(soar.page) });
    },

    'amm01-02-users': async (ctx) => {
      const soar = await openMonitor(ctx);
      await openMonitorTab(soar.page, 'users');
      await soar.shot('02-users', { target: w.root(soar.page) });
    },

    'amm01-03-audit': async (ctx) => {
      const soar = await openMonitor(ctx);
      await openMonitorTab(soar.page, 'audit');
      await trimMonitorRows(soar.page, 'sm-audit-row', 8);   // keep the picture to the newest eight calls
      await w.settle(soar.page);
      await soar.shot('03-audit', { target: w.root(soar.page) });
    },

    'amm01-04-settings': async (ctx) => {
      const soar = await openMonitor(ctx);
      await soar.ui.dashboards.enterEditMode();
      await soar.ui.dashboards.openWidgetEditDialog('Agentic Assistant Monitor', w.SETTINGS_HEADER);
      await soar.shot('04-settings', { target: w.dialog(soar.page) });
      await soar.ui.dashboards.closeWidgetEditDialog(w.SETTINGS_HEADER);
      await soar.ui.dashboards.gotoDashboards();   // discards the edit session; nothing was saved
    },
  },
});
