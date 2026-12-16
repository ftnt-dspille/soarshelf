// FEATURE TOUR for the ZTPF Template Map (soarshelf content/widgets/ztpf-template-map, ztpTemplateMap 1.0.1), one
// picture per feature. The board reads the box's ZTPF records (data sources, templates, actions, profiles) and their
// links; the pictures need a box with ZTPF content. The scratch dashboard is created through the API, tracked, and
// removed at teardown. Per-browser preferences the steps change (column order, card layout) are put back.
//
//   01-overview        (tpm01-01)  the board: Profile, Action, Template, Data Source columns and the links between them
//   02-focus           (tpm01-02)  a profile card clicked: the board narrows to that profile's chain
//   03-details         (tpm01-03)  a card's Details button: its fields, runs and related records
//   04-move-columns    (tpm01-04)  a column moved with its header arrows (drag works too)
//   05-health-layout   (tpm01-05)  the Health card layout: each card's last run outcome on its rail
//   06-info            (tpm01-06)  the Info panel (Dock placement): what the cards, colours and bars mean, and how to use the board
//   07-settings        (tpm01-07)  the widget's settings dialog
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=ztpf-template-map ENV=/path/to/.env.box [ONLY=tpm01-02-focus]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'ztpTemplateMap-1.0.1';
const DASHBOARD = 'docubot widget capture ztpf-template-map';

const IPV4 = /\b(?!(?:192\.0\.2|198\.51\.100|203\.0\.113)\.)\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[ztpf-template-map ${new Date().toISOString().slice(11, 19)}] ${m}`);

let seeding: Promise<void> | undefined;
function needDashboard(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  seeding ??= (async () => {
    const body = {
      displayName: DASHBOARD, type: 'rows', templateType: 'dashboard', isDefault: false, hidden: false,
      config: {
        wid: randomUUID(), metadata: { customTemplateTitle: DASHBOARD },
        rows: [{ wid: randomUUID(), columns: [{ style: 'col-lg-12', widgets: [{ type: WIDGET_TYPE, config: { wid: randomUUID(), title: 'ZTPF Template Map', openInNewTab: true } }] }] }],
      },
    };
    const made = await soar.api<pyfsr.Dashboard>('POST', '/api/3/dashboard', body);
    ctx.scratch.track({ kind: 'dashboard', id: String(made.uuid) });
    log(`scratch dashboard ${made.uuid} carries ${WIDGET_TYPE}`);
  })().catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

async function openBoard(ctx: StepCtx): Promise<FortisoarSession> {
  const soar = await ctx.open(fortisoar, 'soar');
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await w.resetColumns(soar.page);
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  await w.frame(soar.page);
  await w.waitForBoard(soar.page);
  return soar;
}

export default chapter('widget-ztpf-template-map', {
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'tpm01-01-overview': async (ctx) => {
      const soar = await openBoard(ctx);
      await soar.shot('01-overview', { target: w.root(soar.page) });
    },

    'tpm01-02-focus': async (ctx) => {
      const soar = await openBoard(ctx);
      await w.focusCard(soar.page, w.usedCard(soar.page, 'profile'));
      await soar.shot('02-focus', { target: w.root(soar.page) });
    },

    'tpm01-03-details': async (ctx) => {
      const soar = await openBoard(ctx);
      await w.openDetails(soar.page, w.usedCard(soar.page, 'action'));
      await soar.shot('03-details', { target: w.root(soar.page) });
    },

    'tpm01-04-move-columns': async (ctx) => {
      const soar = await openBoard(ctx);
      try {
        await w.moveColumn(soar.page, 'source', 'left');
        await w.header(soar.page, 'source').hover();       // the moved column's arrows stay in view
        await soar.shot('04-move-columns', { target: w.root(soar.page) });
      } finally {
        await w.resetColumns(soar.page);
      }
    },

    'tpm01-05-health-layout': async (ctx) => {
      const soar = await openBoard(ctx);
      try {
        await w.root(soar.page).locator('[data-testid="tpm-layout-health"]').click();
        await w.root(soar.page).locator('[data-testid="tpm-health-status"]').first().waitFor({ timeout: 15_000 });
        await w.settle(soar.page);
        await soar.shot('05-health-layout', { target: w.root(soar.page) });
      } finally {
        await w.root(soar.page).locator('[data-testid="tpm-layout-pulse"]').click();
      }
    },

    'tpm01-06-info': async (ctx) => {
      const soar = await openBoard(ctx);
      // Dock placement lays the panel out wide under the board, so the whole legend reads in one picture.
      await w.root(soar.page).locator('[data-testid="tpm-place-dock"]').click();
      try {
        await w.root(soar.page).locator('[data-testid="tpm-info-btn"]').click();
        const info = w.root(soar.page).locator('[data-testid="tpm-info"]').first();
        await info.locator('[data-testid="tpm-info-using"]').waitFor({ timeout: 15_000 });
        await w.settle(soar.page);
        await soar.shot('06-info', { target: info });
      } finally {
        await w.root(soar.page).locator('[data-testid="tpm-place-anchored"]').click();
      }
    },

    'tpm01-07-settings': async (ctx) => {
      const soar = await openBoard(ctx);
      await soar.ui.dashboards.enterEditMode();
      await soar.ui.dashboards.openWidgetEditDialog('ZTPF Template Map', w.SETTINGS_HEADER);
      await soar.shot('07-settings', { target: w.dialog(soar.page) });
      await soar.ui.dashboards.closeWidgetEditDialog(w.SETTINGS_HEADER);
      await soar.ui.dashboards.gotoDashboards();   // discards the edit session; nothing was saved
    },
  },
});
