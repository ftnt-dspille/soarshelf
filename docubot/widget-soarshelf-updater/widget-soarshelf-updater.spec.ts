// FEATURE TOUR for Soarshelf Updates (soarshelf content/widgets/soarshelf-updater, soarshelfUpdater 1.0.8): one picture
// per feature, twelve in all (the soarshelf item takes twelve, sorted by file name).
//
//   01-catalogue-table             the header counts and the catalogue table with its status badges
//   02-search-and-filters          a search in use, with the type and status chips set
//   03-card-view                   the same catalogue as cards
//   04-detail-drawer               one row's drawer: summary, release notes, dependencies and its action
//   05-gallery-lightbox            the drawer's pictures opened full size
//   06-install-widget              a widget not on the box, installed from its drawer
//   07-install-connector           a connector not on the box, installed; the drawer says where to add a configuration
//   08-install-solution-pack       soarshelf-demo-pack installed through the import job; Replace... offered after it
//   09-install-playbook-collection a playbook collection installed (clean import, playbook count read back)
//   10-replace-confirm             Replace... on that collection: the confirm line before anything is deleted
//   11-update-connector            Send email updated in one click from its drawer; its configurations reported
//   12-settings-catalog            the widget's settings: Types to show, Also show not installed, Catalog base URL
//
// Each install or update step first puts its item in the state it needs (absent, or one version older), through
// pyfsr (pyfsr_widget.py), so a single step can be re-taken on its own with ONLY=<step id>.
// The scratch dashboard is created through the API, tracked, and removed at teardown.
//
// Not in the twelve: a refusal (fortiedr-detection-demo needs its pack absent and sOARFramework missing; box 92 has the
// pack installed, so it cannot refuse without an uninstall, which waits for the owner's decision).
//
// Needs a python with pyfsr: DOCUBOT_PYFSR_PYTHON, or the toolkit venv (its env file is the chapter's env file).
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=soarshelf-updater ENV=/path/to/.env.box [ONLY=su01-02-search-and-filters]
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'soarshelfUpdater-1.0.8';
const DASHBOARD = 'docubot widget capture soarshelf-updater';
const ROOT = process.env.WIDGET_ROOT || process.cwd();
const HELPER = path.join(ROOT, 'docubot', 'widget-soarshelf-updater', 'pyfsr_widget.py');
// The toolkit's venv carries pyfsr; DOCUBOT_PYFSR_PYTHON overrides it.
const DEFAULT_PYFSR = path.join(homedir(), 'PycharmProjects', 'fsr-agentic-toolkit', '.venv', 'bin', 'python');

// The catalogue's Send email connector is installed on the box as smtp_ng. Its 1.0.0 package is in this repo's history.
const SMTP = { box: 'smtp_ng', commit: '9d7eb0f', path: 'content/connectors/smtp-ng/package/smtp_ng', version: '1.0.0' };
const SMTP_CONFIG = '-';   // no configuration: the connector needs its HOST parameter, so the update reports none to keep

// Policy: the lab range is the only address masked; dates are UI content; UUIDs stay visible.
const LAB_IPV4 = /\b10\.99\.\d{1,3}\.\d{1,3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [LAB_IPV4],
};

const ALL_TYPES = ['widget', 'connector', 'solution-pack', 'playbook'] as const;
const TYPE_LABEL: Record<string, string> = { widget: 'Widgets', connector: 'Connectors', 'solution-pack': 'Solution packs', playbook: 'Playbooks' };

const log = (m: string): void => console.log(`[soarshelf-updater ${new Date().toISOString().slice(11, 19)}] ${m}`);

/** Run the pyfsr helper on the box; its last stdout line is JSON. Values of the env file are never printed. */
function py(args: string[]): any {
  const python = process.env.DOCUBOT_PYFSR_PYTHON || DEFAULT_PYFSR;
  const out = execFileSync(python, ['-I', HELPER, ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
  return JSON.parse(out.trim().split('\n').pop() || 'null');
}

/** Put the Send email connector at SMTP.version with one configuration (the update then reports it kept). */
function ensureSmtpOld(): void {
  const dir = mkdtempSync(path.join(tmpdir(), 'su-conn-'));
  try {
    const tgz = path.join(dir, `${SMTP.box}.tgz`);
    execFileSync('sh', ['-c', `mkdir -p "${dir}/${SMTP.box}" && git -C "${ROOT}" archive ${SMTP.commit}:${SMTP.path} | tar -x -C "${dir}/${SMTP.box}" && COPYFILE_DISABLE=1 tar -czf "${tgz}" -C "${dir}" ${SMTP.box}`]);
    const st = py(['conn-arrange', tgz, SMTP.box, SMTP.version, SMTP_CONFIG]);
    log(`${SMTP.box} at ${st.version} with ${st.configs.length} configuration(s)`);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

let seeding: Promise<void> | undefined;
let dashboardUuid = '';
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
    dashboardUuid = String(made.uuid);
    ctx.scratch.track({ kind: 'dashboard', id: dashboardUuid });
    log('scratch dashboard carries ' + WIDGET_TYPE);
  })().catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

/**
 * Open the updater on the scratch dashboard. With `want`, first set its settings (Types to show, Also show not installed)
 * through the widget's own settings dialog, Save, then Apply Changes on the dashboard. `shotId` shoots the dialog after
 * the boxes are set and before Save.
 */
async function openUpdater(ctx: StepCtx, want?: { types: readonly string[]; notInstalled: boolean; shotId?: string }): Promise<FortisoarSession> {
  const soar = await ctx.open(fortisoar, 'soar');
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  await w.frame(soar.page);
  await w.waitForRows(soar.page);
  if (want) {
    const page = soar.page;
    await soar.ui.dashboards.enterEditMode();
    await soar.ui.dashboards.openWidgetEditDialog('Soarshelf Updates', w.SETTINGS_HEADER);
    const dlg = w.dialog(page);
    for (const t of ALL_TYPES) {
      const cb = dlg.locator('label', { hasText: TYPE_LABEL[t]! }).locator('input[type=checkbox]');
      if ((await cb.isChecked()) !== want.types.includes(t)) await cb.click();
    }
    const notInstalled = dlg.locator('[data-testid="su-cfg-notinstalled"]');
    if ((await notInstalled.isChecked()) !== want.notInstalled) await notInstalled.click();
    await w.settle(page);
    if (want.shotId) await soar.shot(want.shotId, { target: dlg });
    await dlg.locator('[data-testid="su-cfg-save"]').click();
    await dlg.waitFor({ state: 'hidden', timeout: 30_000 });
    await soar.ui.dashboards.saveDashboard(page);
    await w.waitForRows(page);
  }
  return soar;
}

/** The catalogue with every type on and not-installed items shown, as the browse steps leave it. */
const ALL = { types: ALL_TYPES, notInstalled: true };

/** Set the browse controls in the widget: chips on, status chosen. */
async function setStatus(page: import('@playwright/test').Page, name: 'all' | 'installed' | 'update' | 'notinstalled'): Promise<void> {
  await page.getByTestId(`su-status-${name}`).click();
  await w.settle(page);
}

export default chapter('widget-soarshelf-updater', {
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 360_000,
  steps: {
    'su01-01-catalogue-table': async (ctx) => {
      const soar = await openUpdater(ctx, ALL);
      await w.rowFor(soar.page, /ZTPF Template Map/).waitFor({ state: 'visible', timeout: 60_000 });
      await soar.shot('01-catalogue-table', { crop: [w.root(soar.page).locator('[data-testid="su-kpis"]'), w.table(soar.page)], cropPadding: 16 });
    },

    'su01-02-search-and-filters': async (ctx) => {
      const soar = await openUpdater(ctx, ALL);
      const page = soar.page;
      await page.getByTestId('su-search').fill('ztpf');
      await w.settle(page);
      await page.getByTestId('su-search').fill('');
      await w.settle(page);
      await page.getByTestId('su-chip-connector').click();
      await page.getByTestId('su-chip-playbook').click();
      await setStatus(page, 'notinstalled');
      await page.getByTestId('su-search').fill('ztpf');
      await w.settle(page);
      await soar.shot('02-search-and-filters', { crop: [w.toolbar(page), w.table(page)], cropPadding: 16 });
      await page.getByTestId('su-search').fill('');
      await page.getByTestId('su-clear-filters').click();
      await w.settle(page);
    },

    'su01-03-card-view': async (ctx) => {
      const soar = await openUpdater(ctx, ALL);
      await soar.page.getByTestId('su-view-cards').click();
      await w.settle(soar.page);
      await soar.shot('03-card-view', { crop: [w.root(soar.page)], cropPadding: 8 });
      await soar.page.getByTestId('su-view-table').click();
      await w.settle(soar.page);
    },

    'su01-04-detail-drawer': async (ctx) => {
      const soar = await openUpdater(ctx, ALL);
      const drawer = await w.openDrawer(soar.page, /ZTPF Template Map/);
      await soar.shot('04-detail-drawer', { crop: [w.root(soar.page)], cropPadding: 8 });
      await soar.page.getByTestId('su-drawer-close').click();
    },

    'su01-05-gallery-lightbox': async (ctx) => {
      const soar = await openUpdater(ctx, ALL);
      const drawer = await w.openDrawer(soar.page, /ZTPF Template Map/);
      await w.frame(soar.page);
      await drawer.getByTestId('su-shot').nth(1).click();
      await soar.page.getByTestId('su-lightbox').waitFor({ state: 'visible', timeout: 10_000 });
      await soar.page.getByTestId('su-lightbox-img').waitFor({ state: 'visible', timeout: 30_000 });
      await soar.page.waitForTimeout(1200);
      await w.settle(soar.page);
      await soar.shot('05-gallery-lightbox', { target: soar.page.getByTestId('su-lightbox') });
    },

    'su01-06-install-widget': async (ctx) => {
      // The widget must be absent: removed first when a run before this one left it on the box.
      py(['remove-widget', 'actionRendererWidget']);
      const soar = await openUpdater(ctx, ALL);
      await soar.page.getByTestId('su-refresh').click();
      await w.settle(soar.page);
      const drawer = await w.openDrawer(soar.page, /Render playbook actions on a record view/);
      await drawer.getByTestId('su-install').click();
      await w.waitProgress(drawer, /^Installed\./);
      await w.settle(soar.page);
      await soar.shot('06-install-widget', { crop: [w.root(soar.page)], cropPadding: 8 });
      await soar.page.getByTestId('su-drawer-close').click();
    },

    'su01-07-install-connector': async (ctx) => {
      py(['conn-uninstall', 'generic-http']);
      const soar = await openUpdater(ctx, ALL);
      await soar.page.getByTestId('su-refresh').click();
      await w.settle(soar.page);
      const drawer = await w.openDrawer(soar.page, /Call any HTTP API with shared auth and paging/);
      await drawer.getByTestId('su-connector-install').click();
      await w.waitProgress(drawer, /^Installed \d/);
      await w.settle(soar.page);
      await soar.shot('07-install-connector', { crop: [w.root(soar.page)], cropPadding: 8 });
      await soar.page.getByTestId('su-drawer-close').click();
    },

    'su01-08-install-solution-pack': async (ctx) => {
      py(['pack-uninstall', 'Soarshelf Demo Pack']);
      const soar = await openUpdater(ctx, ALL);
      await soar.page.getByTestId('su-refresh').click();
      await w.settle(soar.page);
      const drawer = await w.openDrawer(soar.page, /Soarshelf demo pack/);
      await drawer.getByTestId('su-item-install').click();
      // Completion is the box's read-back: the drawer then offers Replace... (the progress line can clear first).
      await drawer.getByTestId('su-item-replace').waitFor({ state: 'visible', timeout: 300_000 });
      await w.settle(soar.page);
      await soar.shot('08-install-solution-pack', { crop: [w.root(soar.page)], cropPadding: 8 });
      await soar.page.getByTestId('su-drawer-close').click();
    },

    'su01-09-install-playbook-collection': async (ctx) => {
      py(['collection-delete', 'Route By Severity']);
      const soar = await openUpdater(ctx, ALL);
      await soar.page.getByTestId('su-refresh').click();
      await w.settle(soar.page);
      const drawer = await w.openDrawer(soar.page, /Route alerts by severity/);
      await drawer.getByTestId('su-item-install').click();
      await drawer.getByTestId('su-item-replace').waitFor({ state: 'visible', timeout: 300_000 });
      await w.settle(soar.page);
      await soar.shot('09-install-playbook-collection', { crop: [w.root(soar.page)], cropPadding: 8 });
      await soar.page.getByTestId('su-drawer-close').click();
    },

    'su01-10-replace-confirm': async (ctx) => {
      // Needs the collection installed: a re-take after a reset installs it first, as step 09 does.
      py(['collection-delete', 'Route By Severity']);
      const soar = await openUpdater(ctx, ALL);
      await soar.page.getByTestId('su-refresh').click();
      await w.settle(soar.page);
      const drawer = await w.openDrawer(soar.page, /Route alerts by severity/);
      await drawer.getByTestId('su-item-install').click();
      await drawer.getByTestId('su-item-replace').waitFor({ state: 'visible', timeout: 300_000 });
      await drawer.getByTestId('su-item-replace').click();
      await drawer.getByTestId('su-item-replace-confirm').waitFor({ state: 'visible', timeout: 30_000 });
      await w.settle(soar.page);
      await soar.shot('10-replace-confirm', { crop: [w.root(soar.page)], cropPadding: 8 });
      await drawer.getByTestId('su-item-replace-no').click();
      await soar.page.getByTestId('su-drawer-close').click();
    },

    'su01-11-update-connector': async (ctx) => {
      ensureSmtpOld();
      const soar = await openUpdater(ctx, ALL);
      await soar.page.getByTestId('su-refresh').click();
      await w.settle(soar.page);
      const drawer = await w.openDrawer(soar.page, /Send email with templates and attachments/);
      await drawer.getByTestId('su-connector-update-btn').click();
      await w.waitProgress(drawer, /^Updated to 1\.0\.4\./);
      await w.settle(soar.page);
      await soar.shot('11-update-connector', { crop: [w.root(soar.page)], cropPadding: 8 });
      const after = py(['conn-state', SMTP.box]);
      if (!after || after.version === SMTP.version) throw new Error(`after Update: ${SMTP.box} is ${after && after.version}`);
      log(`${SMTP.box} now ${after.version}`);
      await soar.page.getByTestId('su-drawer-close').click();
    },

    'su01-12-settings-catalog': async (ctx) => {
      await openUpdater(ctx, { ...ALL, shotId: '12-settings-catalog' });
    },
  },
});
