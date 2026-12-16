// FEATURE PICTURES for the Playbook Control Panel widget (soarshelf content/widgets/playbook-control-panel, v1.0.4), one
// picture per feature, in the order the package shows them (the file number is the tour position; the step id is a stable
// handle for ONLY=). The configuration (edit) dialog comes LAST, as the settings of the tour:
//   01-settings        (pcp01-01)  the Settings panel: the collection's Configuration-step variables, read-only until the pencil
//   02-actions         (pcp01-02)  Actions: three manual playbooks' start forms (select, Severity picklist, People lookup, IP);
//                                  one run started from the widget, with its result line
//   03-records         (pcp01-03)  Records: the records the runs touched, two ticked, the bulk run planned (one playbook per
//                                  module, the shared inputs asked once, the per-group inputs under them)
//   04-runs            (pcp01-04)  Runs: the run history of the collection's playbooks
//   05-inputs          (pcp01-05)  Manual inputs: a playbook paused at a Manual Input step, ticked, its answer bar drawn
//   06-configuration   (pcp01-06)  the widget's configuration dialog (dashboard edit mode, the tile's pencil "Edit Widget"):
//                                  the playbook collection picker and the panels to show
// Six pictures, all packaged (soarshelf takes at most six for this item; the sync script takes at most twelve).
//
// Seed and teardown: a scratch collection of realistic SOC endpoint-response playbooks, two scratch alerts, a scratch
// incident, created through the app's REST (the kit's apiViaApp) and tracked on the run's ledger the
// moment each exists. Teardown deletes them newest first and reads each back. The runs the seed starts are the box's
// own execution log: they stay in the log after the playbooks go (the kit has no run-delete).
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=playbook-control-panel ENV=/path/to/.env.box [ONLY=pcp01-03-records]
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { FsrList } from 'docubot/products/fortisoar';
import * as w from './driver';
import { seed, seedSettings, type Seeded, DASHBOARD, COLLECTION, ATTACKER_IP, HOST_IP } from './seed';

// Content policy for a PUBLIC repo: redaction is on; every IPv4 address that is not a documentation address and every
// e-mail is masked (none is expected). Dates stay (UI content).
const IPV4 = /\b(?!(?:192\.0\.2|198\.51\.100|203\.0\.113)\.)\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[playbook-control-panel ${new Date().toISOString().slice(11, 19)}] ${m}`);

/** The seed, created once per spec run (memoised) and tracked on the run's ledger. */
let seeding: Promise<Seeded> | undefined;
function needSeed(ctx: StepCtx, soar: FortisoarSession): Promise<Seeded> {
  seeding ??= seed(soar, (kind, id, label) => ctx.scratch.track({ kind, id, ...(label ? { label } : {}) }))
    .catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

// ----------------------------------------------------------------------------------------------------- steps helpers
async function open(ctx: StepCtx): Promise<FortisoarSession> {
  return ctx.open(fortisoar, 'soar');
}

/**
 * Land on the scratch dashboard with the widget drawn for the collection (view mode). The widget reads the collection's
 * playbooks once, when it is drawn; a read that answers before the box has them is retried with the widget's own Reload.
 */
async function openView(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  await needSeed(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  for (let attempt = 1; ; attempt++) {
    try {
      await w.waitForCollection(soar.page, COLLECTION, 3);
      return;
    } catch (e) {
      const scope = await soar.page.evaluate(() => {
        const el = document.querySelector('[data-testid="pcp-root"]') as HTMLElement | null;
        const sc = el ? window.angular?.element(el).scope() : null;
        if (!sc) return 'no scope';
        return JSON.stringify({ collection: sc.collection, playbooks: Array.isArray(sc.playbooks) ? sc.playbooks.length : 0, loading: sc.loading, error: sc.error, cfg: sc.cfg });
      }).catch((x) => `scope read failed: ${x}`);
      log(`DIAG widget scope: ${scope}`);
      const cidUuid = (JSON.parse(scope as string) as { collection?: { uuid?: string } } | null)?.collection?.uuid;
      if (cidUuid) {
        const probe = await soar.page.evaluate(async (uuid: string) => {
          const inj = window.angular.element(document.body).injector();
          const $http = inj.get('$http');
          const url = '/api/3/workflows?collection=' + encodeURIComponent('/api/3/workflow_collections/' + uuid) + '&$limit=500';
          const r = await $http.get<Partial<FsrList<unknown>> | null>(url);
          const d = r.data;
          return JSON.stringify({ status: r.status, keys: Object.keys(d || {}).slice(0, 8), members: (d && d['hydra:member'] || []).length, total: d && d['hydra:totalItems'] });
        }, cidUuid).catch((x: unknown) => `probe failed: ${x}`);
        log(`DIAG in-page GET for ${cidUuid}: ${probe}`);
      }
      if (attempt >= 3) throw e;
      log(`view attempt ${attempt} did not list the playbooks yet; the widget's Reload`);
      await w.reload(soar.page);
    }
  }
}

export default chapter('widget-playbook-control-panel', {  // pictures stage under .docubot/staging/widgets/playbook-control-panel
  devices: ['soar'],
  scratch: ['dashboard', 'alerts', 'incidents', 'collections', 'workflows'],
  policy,
  stepTimeoutMs: 600_000,
  steps: {
    'pcp01-01-settings': async (ctx) => {
      const soar = await open(ctx);
      await openView(ctx, soar);
      await w.openPanel(soar.page, 'settings');
      await w.waitForSettings(soar.page, seedSettings.map((s) => s.name));
      await soar.shot('01-settings', { crop: [w.widget(soar.page)], cropPadding: 8 });
    },

    'pcp01-02-actions': async (ctx) => {
      const soar = await open(ctx);
      const s = await needSeed(ctx, soar);
      await openView(ctx, soar);
      await w.openPanel(soar.page, 'actions');
      await w.waitForActions(soar.page, [s.playbooks.block, s.playbooks.assign, s.playbooks.contain]);
      const b = s.playbooks.block;
      await w.fillStartField(soar.page, b, 'attacker_ip', ATTACKER_IP, 'text');
      await w.fillStartField(soar.page, b, 'severity', 'High', 'select');
      await w.fillStartField(soar.page, b, 'block_for', '24 hours', 'select');
      await w.fillStartField(soar.page, b, 'owner', s.owner, 'lookup');
      // The other two cards are filled too (no "Required." line on a card that was never run).
      await w.fillStartField(soar.page, s.playbooks.assign, 'owner', s.owner, 'lookup');
      await w.fillStartField(soar.page, s.playbooks.assign, 'priority', 'P1 - Critical', 'select');
      await w.fillStartField(soar.page, s.playbooks.contain, 'host_ip', HOST_IP, 'text');
      await w.runAction(soar.page, b);
      await soar.shot('02-actions', { crop: [w.widget(soar.page)], cropPadding: 8 });
    },

    'pcp01-03-records': async (ctx) => {
      const soar = await open(ctx);
      const s = await needSeed(ctx, soar);
      await openView(ctx, soar);
      await w.openPanel(soar.page, 'records');
      await w.waitForRecords(soar.page, [s.alerts.triage, s.alerts.beacon, s.incident]);
      await w.selectRecordsForBulk(soar.page, [s.alerts.triage, s.incident]);
      // The bulk-run form runs below the window and the dashboard scrolls inside its own frame, so any shot stops at the
      // window edge: make the window tall enough for the whole widget for this one picture, then put it back.
      const size = soar.page.viewportSize();
      await soar.page.setViewportSize({ width: size?.width ?? 1500, height: 1800 });
      try {
        await soar.shot('03-records', { crop: [w.widget(soar.page)], cropPadding: 8 });
      } finally {
        if (size) await soar.page.setViewportSize(size);
      }
    },

    'pcp01-04-runs': async (ctx) => {
      const soar = await open(ctx);
      await needSeed(ctx, soar);
      await openView(ctx, soar);
      await w.openPanel(soar.page, 'runs');
      await w.waitForRuns(soar.page, 3);
      await soar.shot('04-runs', { crop: [w.widget(soar.page)], cropPadding: 8 });
    },

    'pcp01-05-inputs': async (ctx) => {
      const soar = await open(ctx);
      await needSeed(ctx, soar);
      await openView(ctx, soar);
      await w.openPanel(soar.page, 'inputs');
      const id = await w.waitForPendingInput(soar.page);
      await w.selectPendingInput(soar.page, id);
      await soar.shot('05-inputs', { crop: [w.widget(soar.page)], cropPadding: 8 });
      // Answer it through the widget's own button, so the containment run finishes and leaves nothing pending.
      await w.answerPendingInput(soar.page, 'Keep monitoring');
    },

    'pcp01-06-configuration': async (ctx) => {
      const soar = await open(ctx);
      await needSeed(ctx, soar);
      await openView(ctx, soar);
      await soar.ui.dashboards.enterEditMode();
      const dialog = await w.openConfigDialog(soar.page, COLLECTION);
      await soar.shot('06-configuration', { target: dialog });
      await w.closeConfigDialog(soar.page);
      await soar.ui.dashboards.gotoDashboards();   // discards the edit session; nothing was saved
    },
  },
});
