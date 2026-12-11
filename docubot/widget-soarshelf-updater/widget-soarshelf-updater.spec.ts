// FEATURE TOUR for Soarshelf Updates (soarshelf content/widgets/soarshelf-updater, soarshelfUpdater 1.0.5): one picture
// per feature, twelve in all (the soarshelf item takes twelve, sorted by file name).
//
//   01-catalogue-overview          the header counts and the table with its Update badges (default types)
//   02-settings-catalog            the widget's settings: Types to show, Also show not installed, Catalog base URL
//   03-solution-packs-and-playbooks two rows from the pack and playbook types, not installed yet
//   04-item-release-notes          the soarshelf item page the row links to: summary, changelog, download
//   05-install-widget              a widget not on the box, installed from its row
//   06-install-connector           a connector not on the box, installed; the row says where to add a configuration
//   07-install-solution-pack       soarshelf-demo-pack installed through the import job; the row after Refresh
//   08-install-playbook-collection a playbook collection installed (clean import, playbook count read back)
//   09-replace-confirm             Replace... on that collection: the confirm line before anything is deleted
//   10-update-widget               ZTPF Template Map updated in one click (sha256 checked, then Updated.)
//   11-update-connector            Send email updated in one click; its configurations kept
//   12-refusal-requires-pack       a playbook whose required solution pack is not on the box: no Install, the reason
//
// Each install or update step first puts its item in the state it needs (absent, or one version older), through
// pyfsr (pyfsr_widget.py), so a single step can be re-taken on its own with ONLY=<step id>.
// The scratch dashboard is created through the API, tracked, and removed at teardown.
//
// Needs a python with pyfsr: DOCUBOT_PYFSR_PYTHON, or the toolkit venv (its env file is the chapter's env file).
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=soarshelf-updater ENV=/path/to/.env.box [ONLY=su01-02-settings]
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'soarshelfUpdater-1.0.5';
const DASHBOARD = 'docubot widget capture soarshelf-updater';
const ROOT = process.env.WIDGET_ROOT || process.cwd();
const HELPER = path.join(ROOT, 'docubot', 'widget-soarshelf-updater', 'pyfsr_widget.py');
// The toolkit's venv carries pyfsr; DOCUBOT_PYFSR_PYTHON overrides it.
const DEFAULT_PYFSR = path.join(homedir(), 'PycharmProjects', 'fsr-agentic-toolkit', '.venv', 'bin', 'python');
const ZTP_NEW_DIR = path.join(ROOT, 'content', 'widgets', 'ztpf-template-map', 'package', 'ztpTemplateMap-1.0.1');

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

/** Put ztpTemplateMap at 1.0.1 (live, the only live version): the package from this repo's tree. */
function ensureZtp101(): void {
  const live = () => py(['state', 'ztpTemplateMap']).filter((r: any) => !r.draft).map((r: any) => r.version);
  const before = live();
  if (before.length === 1 && before[0] === '1.0.1') return;
  const dir = mkdtempSync(path.join(tmpdir(), 'su-ztp-'));
  try {
    const target = path.join(dir, 'ztpTemplateMap-1.0.1');
    execFileSync('sh', ['-c', `mkdir -p "${target}" && tar -c -C "${ZTP_NEW_DIR}" . | tar -x -C "${target}"`]);
    py(['deploy', target]);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
  const after = live();
  if (!(after.length === 1 && after[0] === '1.0.1')) throw new Error(`ztpTemplateMap is ${after.join(',') || 'missing'} after arranging 1.0.1`);
  log('ztpTemplateMap is 1.0.1 (live)');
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

/** The catalogue as the demo script leaves it: packs, playbooks, and the not-installed items shown. */
const ALL = { types: ALL_TYPES, notInstalled: true };

export default chapter('widget-soarshelf-updater', {
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 360_000,
  steps: {
    'su01-01-overview': async (ctx) => {
      const soar = await openUpdater(ctx);
      await w.rowFor(soar.page, /ZTPF Template Map/).locator('[data-testid="su-update"]').waitFor({ timeout: 60_000 });
      await soar.shot('01-catalogue-overview', { crop: [w.root(soar.page).locator('.su-head'), w.table(soar.page)], cropPadding: 16 });
    },

    'su01-02-settings': async (ctx) => {
      await openUpdater(ctx, { ...ALL, shotId: '02-settings-catalog' });
    },

    'su01-03-types': async (ctx) => {
      // The pack and the collection must be absent, so their rows read Install.
      py(['pack-uninstall', 'Soarshelf Demo Pack']);
      py(['collection-delete', 'Route By Severity']);
      const soar = await openUpdater(ctx, ALL);
      const pack = w.rowFor(soar.page, /Soarshelf demo pack/);
      const route = w.rowFor(soar.page, /Route alerts by severity/);
      await pack.locator('[data-testid="su-item-install"]').waitFor({ timeout: 60_000 });
      await route.locator('[data-testid="su-item-install"]').waitFor({ timeout: 60_000 });
      await w.settle(soar.page);
      await soar.shot('03-solution-packs-and-playbooks', { crop: [pack, route], cropPadding: 40 });
    },

    'su01-04-item': async (ctx) => {
      const soar = await openUpdater(ctx, ALL);
      const link = w.rowFor(soar.page, /Soarshelf Updates/).locator('a').first();
      const [item] = await Promise.all([soar.page.context().waitForEvent('page'), link.click()]);
      try {
        await item.waitForLoadState('networkidle', { timeout: 60_000 }).catch(() => undefined);
        await item.getByText(/Install solution packs and playbook collections/).first().waitFor({ timeout: 60_000 });
        await ctx.capture.shot(item, '04-item-release-notes', { scrubSkip: ['date-or-time'] });
      } finally {
        await item.close();
      }
    },

    'su01-05-install-widget': async (ctx) => {
      // The widget must be absent: removed first when a run before this one left it on the box.
      py(['remove-widget', 'actionRendererWidget']);
      const soar = await openUpdater(ctx, ALL);
      const row = w.rowFor(soar.page, /Render playbook actions on a record view/);
      await row.locator('[data-testid="su-install"]').click();
      await row.locator('[data-testid="su-progress"]').filter({ hasText: /^Installed\./ }).waitFor({ timeout: 300_000 });
      await w.settle(soar.page);
      await soar.shot('05-install-widget', { crop: [row], cropPadding: 110 });
    },

    'su01-06-install-connector': async (ctx) => {
      py(['conn-uninstall', 'generic-http']);
      const soar = await openUpdater(ctx, ALL);
      const row = w.rowFor(soar.page, /Call any HTTP API with shared auth and paging/);
      await row.locator('[data-testid="su-connector-install"]').click();
      await row.locator('[data-testid="su-progress"]').filter({ hasText: /^Installed \d/ }).waitFor({ timeout: 300_000 });
      await w.settle(soar.page);
      await soar.shot('06-install-connector', { crop: [row], cropPadding: 110 });
    },

    'su01-07-install-pack': async (ctx) => {
      py(['pack-uninstall', 'Soarshelf Demo Pack']);
      const soar = await openUpdater(ctx, ALL);
      const row = w.rowFor(soar.page, /Soarshelf demo pack/);
      await row.locator('[data-testid="su-item-install"]').click();
      // Completion is the box's read-back: the row then offers Replace... (the progress line can clear before a wait sees it).
      await row.locator('[data-testid="su-item-replace"]').waitFor({ state: 'visible', timeout: 300_000 });
      // The row reads the box back on Refresh: the status cell then shows the installed pack as Up to date.
      await soar.page.locator('[data-testid="su-refresh"]').click();
      await row.locator('[data-testid="su-status"]').filter({ hasText: 'Up to date' }).waitFor({ timeout: 120_000 });
      await w.settle(soar.page);
      await soar.shot('07-install-solution-pack', { crop: [row], cropPadding: 110 });
    },

    'su01-08-install-playbook': async (ctx) => {
      py(['collection-delete', 'Route By Severity']);
      const soar = await openUpdater(ctx, ALL);
      const row = w.rowFor(soar.page, /Route alerts by severity/);
      await row.locator('[data-testid="su-item-install"]').click();
      await row.locator('[data-testid="su-item-replace"]').waitFor({ state: 'visible', timeout: 300_000 });
      await w.settle(soar.page);
      await soar.shot('08-install-playbook-collection', { crop: [row], cropPadding: 110 });
    },

    'su01-09-replace': async (ctx) => {
      // Needs the collection installed (a re-take after a reset installs it first, as step 08 does).
      py(['collection-delete', 'Route By Severity']);
      const soar = await openUpdater(ctx, ALL);
      const row = w.rowFor(soar.page, /Route alerts by severity/);
      await row.locator('[data-testid="su-item-install"]').click();
      await row.locator('[data-testid="su-item-replace"]').waitFor({ state: 'visible', timeout: 300_000 });
      await row.locator('[data-testid="su-item-replace"]').click();
      await row.locator('[data-testid="su-item-replace-confirm"]').waitFor({ state: 'visible', timeout: 30_000 });
      await w.settle(soar.page);
      await soar.shot('09-replace-confirm', { crop: [row], cropPadding: 110 });
      await row.locator('[data-testid="su-item-replace-yes"]').click();
      await row.locator('[data-testid="su-item-replace-confirm"]').waitFor({ state: 'detached', timeout: 300_000 });
      await row.locator('[data-testid="su-item-replace"]').waitFor({ state: 'visible', timeout: 300_000 });
      log('collection replaced');
    },

    'su01-10-update-widget': async (ctx) => {
      ensureZtp101();
      const soar = await openUpdater(ctx, ALL);
      const row = w.rowFor(soar.page, /ZTPF Template Map/);
      await row.locator('[data-testid="su-update"]').click();
      await row.locator('[data-testid="su-progress"]').filter({ hasText: 'Updated.' }).waitFor({ timeout: 300_000 });
      await row.locator('[data-testid="su-status"]').filter({ hasText: 'Up to date' }).waitFor({ timeout: 30_000 });
      await w.settle(soar.page);
      await soar.shot('10-update-widget', { crop: [row], cropPadding: 110 });
    },

    'su01-11-update-connector': async (ctx) => {
      ensureSmtpOld();
      const soar = await openUpdater(ctx, ALL);
      const row = w.rowFor(soar.page, /Send email with templates and attachments/);
      await row.locator('[data-testid="su-connector-update-btn"]').click();
      await row.locator('[data-testid="su-progress"]').filter({ hasText: /^Updated to 1\.0\.4\./ }).waitFor({ timeout: 300_000 });
      await w.settle(soar.page);
      await soar.shot('11-update-connector', { crop: [row], cropPadding: 110 });
      const after = py(['conn-state', SMTP.box]);
      if (!after || after.version === SMTP.version) throw new Error(`after Update: ${SMTP.box} is ${after && after.version}`);
      log(`${SMTP.box} now ${after.version}`);
    },

    'su01-12-refusal': async (ctx) => {
      const soar = await openUpdater(ctx, ALL);
      const row = w.rowFor(soar.page, /Policy request automation/);
      const deps = row.locator('[data-testid="su-item-deps"]');
      await deps.waitFor({ state: 'visible', timeout: 60_000 });
      if (await row.locator('[data-testid="su-item-install"]').count()) throw new Error('the refused playbook shows Install');
      await w.settle(soar.page);
      await soar.shot('12-refusal-requires-pack', { crop: [row], cropPadding: 110 });
    },
  },
});

