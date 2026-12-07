// FEATURE TOUR for Soarshelf Updates (soarshelf content/widgets/soarshelf-updater, soarshelfUpdater 1.0.4), one picture
// per feature. The table reads the box's installed widgets and connectors and the public soarshelf catalog. To show an
// update, the arrange step puts ztpTemplateMap 1.0.0 on the box (pyfsr, from this repo's own history) and the Update
// click leaves it at 1.0.1; the 1.0.1 package is restored at the end of the steps that need it. The scratch dashboard
// is created through the API, tracked, and removed at teardown.
//
//   01-overview         (su01-01)  the header counts and the table: ZTPF Template Map at 1.0.0 with Update available
//   02-updating-done    (su01-02)  the same row after Update: success message and Up to date
//   04-byow-off         (su01-04)  Build Your Own Widget read as off (the settings read is answered by the route, the box is not changed)
//   05-settings         (su01-05)  the widget's settings dialog
//   06-byow-enable      (su01-06)  Build Your Own Widget off: the notice with the Enable button (the flag is set off by pyfsr first)
//   07-byow-confirm     (su01-07)  the confirm step: it turns on a system-wide setting
//   08-byow-on          (su01-08)  after Turn it on: the widget reads the flag on, the notice is gone; the flag is left ON
//   09-connector-update (su01-09)  a connector updated in one click: the Office 365 feed connector goes from 2.0.1 (from this
//                                  repo's history, with a scratch configuration) to the current version, configurations kept
//   10-install-connector (su01-10) Show not installed, then Install: a connector (SMTP) and, in 11-install-widget, a widget
//                                  (Jinja editor) that were not on the box are installed (a one-time step: it needs both absent)
//   12-connectors-off   (su01-12)  custom connectors off (set by pyfsr first): the notice and its Enable button; the
//                                  button turns it back on and the widget reads it back
//
// Needs: DOCUBOT_PYFSR_PYTHON = a python with pyfsr installed (its own env file is the chapter's env file).
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=soarshelf-updater ENV=/path/to/.env.box [ONLY=su01-02-updating-done]
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'soarshelfUpdater-1.0.4';
const DASHBOARD = 'docubot widget capture soarshelf-updater';
const ROOT = process.env.WIDGET_ROOT || process.cwd();
const HELPER = path.join(ROOT, 'docubot', 'widget-soarshelf-updater', 'pyfsr_widget.py');
// ztpTemplateMap 1.0.0 is not in the tree any more: it comes from the repo's history (its last commit before 1.0.1).
const ZTP_OLD_COMMIT = 'fef884e';
const ZTP_OLD_PATH = 'content/widgets/ztpf-template-map/package/ztpTemplateMap-1.0.0';
const ZTP_NEW_DIR = path.join(ROOT, 'content', 'widgets', 'ztpf-template-map', 'package', 'ztpTemplateMap-1.0.1');

const IPV4 = /\b(?!(?:192\.0\.2|198\.51\.100|203\.0\.113)\.)\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[soarshelf-updater ${new Date().toISOString().slice(11, 19)}] ${m}`);

/** Run the pyfsr helper on the box; its last stdout line is JSON. Values of the env file are never printed. */
function py(args: string[]): any {
  const python = process.env.DOCUBOT_PYFSR_PYTHON;
  if (!python) throw new Error('DOCUBOT_PYFSR_PYTHON must name a python with pyfsr installed');
  const out = execFileSync(python, ['-I', HELPER, ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
  return JSON.parse(out.trim().split('\n').pop() || 'null');
}

/** Put ztpTemplateMap at `version` (live, not a draft), and confirm it. */
function ensureZtp(version: '1.0.0' | '1.0.1'): void {
  const liveVersions = (): string[] => py(['state', 'ztpTemplateMap']).filter((r: any) => !r.draft).map((r: any) => r.version);
  const before = liveVersions();
  if (before.length === 1 && before[0] === version) return;
  if (version === '1.0.1') {
    // pyfsr packs a folder into a .tgz beside it, so the tree is copied to a temp folder first.
    const dir = mkdtempSync(path.join(tmpdir(), 'su-ztp-'));
    try {
      const target = path.join(dir, 'ztpTemplateMap-1.0.1');
      execFileSync('sh', ['-c', `mkdir -p "${target}" && tar -c -C "${ZTP_NEW_DIR}" . | tar -x -C "${target}"`]);
      py(['deploy', target]);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  } else {
    const dir = mkdtempSync(path.join(tmpdir(), 'su-ztp-'));
    try {
      const target = path.join(dir, 'ztpTemplateMap-1.0.0');
      execFileSync('sh', ['-c', `git -C "${ROOT}" archive ${ZTP_OLD_COMMIT}:${ZTP_OLD_PATH} | (mkdir -p "${target}" && tar -x -C "${target}")`]);
      py(['deploy', target]);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  }
  const after = liveVersions();
  if (!(after.length === 1 && after[0] === version)) throw new Error(`ztpTemplateMap is ${after.join(',') || 'missing'} after arranging ${version}`);
  log(`ztpTemplateMap is ${version} (live)`);
}

// A connector at an older version: the Office 365 endpoint feed at 2.0.1, from this repo's history.
const CONN = 'microsoft-office-365-feed-v2';
const CONN_OLD = { commit: '6d58231', version: '2.0.1',
  path: 'content/connectors/pull-office-365-endpoint-ips-and-urls-as-indicators/package/microsoft-office-365-feed-v2' };
const CONN_CONFIG = 'docubot update proof';

/** Put the connector at its old version with a scratch configuration; returns its state. */
function ensureOldConnector(): any {
  const dir = mkdtempSync(path.join(tmpdir(), 'su-conn-'));
  try {
    const tgz = path.join(dir, `${CONN}.tgz`);
    execFileSync('sh', ['-c', `mkdir -p "${dir}/${CONN}" && git -C "${ROOT}" archive ${CONN_OLD.commit}:${CONN_OLD.path} | tar -x -C "${dir}/${CONN}" && COPYFILE_DISABLE=1 tar -czf "${tgz}" -C "${dir}" ${CONN}`]);
    return py(['conn-arrange', tgz, CONN, CONN_OLD.version, CONN_CONFIG]);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

let seeding: Promise<void> | undefined;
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
    ctx.scratch.track({ kind: 'dashboard', id: String(made.uuid) });
    log(`scratch dashboard ${made.uuid} carries ${WIDGET_TYPE}`);
  })().catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

async function openUpdater(ctx: StepCtx): Promise<FortisoarSession> {
  const soar = await ctx.open(fortisoar, 'soar');
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  await w.frame(soar.page);
  await w.waitForRows(soar.page);
  return soar;
}

export default chapter('widget-soarshelf-updater', {
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 360_000,
  steps: {
    'su01-01-overview': async (ctx) => {
      ensureZtp('1.0.0');
      const soar = await openUpdater(ctx);
      await w.rowFor(soar.page, /ZTPF Template Map/).locator('[data-testid="su-update"]').waitFor({ timeout: 60_000 });
      await soar.shot('01-overview', { target: w.root(soar.page) });
    },

    'su01-02-updating-done': async (ctx) => {
      ensureZtp('1.0.0');
      const soar = await openUpdater(ctx);
      const row = w.rowFor(soar.page, /ZTPF Template Map/);
      await row.locator('[data-testid="su-update"]').click();
      await row.locator('[data-testid="su-progress"]').filter({ hasText: 'Updated.' }).waitFor({ timeout: 180_000 });
      await row.locator('[data-testid="su-status"]').filter({ hasText: 'Up to date' }).waitFor({ timeout: 30_000 });
      await w.settle(soar.page);
      await soar.shot('02-updating-done', { target: w.table(soar.page) });
      ensureZtp('1.0.1');
    },

    'su01-04-byow-off': async (ctx) => {
      ensureZtp('1.0.0');
      const soar = await openUpdater(ctx);
      const page = soar.page;
      // Answer the settings read with the Build Your Own Widget flag off: the box keeps its own setting.
      await page.route(/\/api\/3\/system_settings/, async (route) => {
        const res = await route.fetch();
        const body: any = await res.json();
        for (const m of body['hydra:member'] || body.member || []) {
          const v = m?.privateValues?.values?.[0];
          if (m?.name === 'Advanced Development Settings' && v) v.allowCustomWidget = false;
        }
        await route.fulfill({ response: res, json: body });
      });
      try {
        await page.reload();
        await soar.ui.dashboards.gotoDashboards();
        await soar.ui.dashboards.selectDashboard(DASHBOARD);
        await w.frame(page);
        await w.waitForRows(page);
        await page.locator('[data-testid="su-byow-off"]').first().waitFor({ timeout: 60_000 });
        await w.settle(page);
        await soar.shot('04-byow-off', { target: w.root(page) });
      } finally {
        await page.unroute(/\/api\/3\/system_settings/);
        ensureZtp('1.0.1');
      }
    },

    'su01-06-byow-enable': async (ctx) => {
      // Arrange: Build Your Own Widget off (pyfsr system_settings, only the widgets flag changes).
      py(['byow', 'off']);
      try {
        const soar = await openUpdater(ctx);
        const root = w.root(soar.page);
        await root.locator('[data-testid="su-byow-enable"]').waitFor({ state: 'visible', timeout: 60_000 });
        await w.settle(soar.page);
        await soar.shot('06-byow-enable', { target: root });
        await root.locator('[data-testid="su-byow-enable"]').click();
        await root.locator('[data-testid="su-byow-confirm"]').waitFor({ state: 'visible', timeout: 30_000 });
        await w.settle(soar.page);
        await soar.shot('07-byow-confirm', { target: root });
        await root.locator('[data-testid="su-byow-confirm-yes"]').click();
        // The write is read back by the widget: the confirm step closes and the notice goes.
        await root.locator('[data-testid="su-byow-confirm"]').waitFor({ state: 'detached', timeout: 60_000 });
        await root.locator('[data-testid="su-byow-notice"]').waitFor({ state: 'detached', timeout: 60_000 });
        // A fresh load reads the flag from the box, not from the page's memory.
        await soar.ui.dashboards.gotoDashboards();
        await soar.ui.dashboards.selectDashboard(DASHBOARD);
        await w.frame(soar.page);
        await w.waitForRows(soar.page);
        await w.settle(soar.page);
        await soar.shot('08-byow-on', { target: w.root(soar.page) });
      } finally {
        // Leave it ON, as the proof requires, even when a step above failed.
        py(['byow', 'on']);
      }
    },

    'su01-09-connector-update': async (ctx) => {
      const before = ensureOldConnector();
      log(`${CONN} at ${before.version} with ${before.configs.length} configuration(s)`);
      const soar = await openUpdater(ctx);
      const row = w.rowFor(soar.page, /Office 365 endpoint/);
      await row.locator('[data-testid="su-connector-update-btn"]').click();
      await row.locator('[data-testid="su-progress"]').filter({ hasText: /Configurations kept: \d+/ }).waitFor({ timeout: 300_000 });
      await w.settle(soar.page);
      await soar.shot('09-connector-update', { target: w.table(soar.page) });
      // The box is the proof: a newer version, and every configuration id from before is still there.
      const after = py(['conn-state', CONN]);
      const ids = new Set(after.configs.map((c: any) => c.config_id));
      const lost = before.configs.filter((c: any) => !ids.has(c.config_id));
      if (after.version === before.version || lost.length) {
        throw new Error(`after Update: ${CONN} ${after.version}, lost configurations: ${lost.map((c: any) => c.name).join(', ') || 'none'}`);
      }
      log(`${CONN} now ${after.version}, configurations kept: ${before.configs.length}`);
    },

    'su01-10-install-new': async (ctx) => {
      // One-time on a box: both items must be absent (each run that retakes it needs two items the box lacks).
      const NEW_CONN = 'smtp_ng';
      const NEW_WIDGET = 'jinjaEditorWidget';
      if (py(['conn-state', NEW_CONN]) || py(['state', NEW_WIDGET]).length) {
        throw new Error(`${NEW_CONN} or ${NEW_WIDGET} is already on the box: this step needs both absent`);
      }
      const soar = await openUpdater(ctx);
      await w.root(soar.page).locator('[data-testid="su-toggle-available"]').click();
      const conn = w.rowFor(soar.page, /Send email with templates and attachments/);
      await conn.locator('[data-testid="su-connector-install"]').click();
      await conn.locator('[data-testid="su-progress"]').filter({ hasText: /^Installed \d/ }).waitFor({ timeout: 300_000 });
      await conn.scrollIntoViewIfNeeded();
      await w.settle(soar.page);
      await soar.shot('10-install-connector', { crop: [conn], cropPadding: 110 });
      const widget = w.rowFor(soar.page, /Write and test Jinja templates in the browser/);
      await widget.locator('[data-testid="su-install"]').click();
      await widget.locator('[data-testid="su-progress"]').filter({ hasText: /^Installed\./ }).waitFor({ timeout: 300_000 });
      await widget.scrollIntoViewIfNeeded();
      await w.settle(soar.page);
      await soar.shot('11-install-widget', { crop: [widget], cropPadding: 110 });
      const c = py(['conn-state', NEW_CONN]);
      const live = py(['state', NEW_WIDGET]).filter((r: any) => !r.draft);
      if (!c || !live.length) throw new Error(`after Install: ${NEW_CONN} ${c ? c.version : 'missing'}, ${NEW_WIDGET} live ${live.length}`);
      log(`installed ${NEW_CONN} ${c.version} and ${NEW_WIDGET} ${live[0].version} (live)`);
    },

    'su01-12-connectors-off': async (ctx) => {
      py(['connectors', 'off']);
      try {
        const soar = await openUpdater(ctx);
        const root = w.root(soar.page);
        await root.locator('[data-testid="su-byow-enable"]').filter({ hasText: 'custom connectors' }).waitFor({ state: 'visible', timeout: 60_000 });
        await w.settle(soar.page);
        await soar.shot('12-connectors-off', { target: root });
        await root.locator('[data-testid="su-byow-enable"]').click();
        await root.locator('[data-testid="su-byow-confirm-yes"]').click();
        await root.locator('[data-testid="su-byow-notice"]').waitFor({ state: 'detached', timeout: 60_000 });
        const flags = py(['connectors', 'on']);   // idempotent: reads back what the widget wrote
        if (!flags.connectors || !flags.widgets) throw new Error(`flags after Enable: ${JSON.stringify(flags)}`);
      } finally {
        py(['connectors', 'on']);
      }
    },

    'su01-05-settings': async (ctx) => {
      const soar = await openUpdater(ctx);
      await soar.ui.dashboards.enterEditMode();
      await soar.ui.dashboards.openWidgetEditDialog('Soarshelf Updates', w.SETTINGS_HEADER);
      await soar.shot('05-settings', { target: w.dialog(soar.page) });
      await soar.ui.dashboards.closeWidgetEditDialog(w.SETTINGS_HEADER);
      await soar.ui.dashboards.gotoDashboards();   // discards the edit session; nothing was saved
    },
  },
});
