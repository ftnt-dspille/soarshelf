// FEATURE PICTURES for the ZTP Automation Step Graph widget (soarshelf content/widgets/ztp-automation-graph), one step per
// picture:
//   01-overview      a running device's step graph, whole widget: header, status legend, six steps (chip nodes, left to right)
//   02-header        the header zoomed: device, live status badge, run group, Refresh
//   03-node-tap      tap a queued step: its step popup (status, run group) over the graph
//   04-card-nodes    the card node style, top to bottom: each step's title drawn inside its rectangle
//   05-zigzag-grid   the zig-zag grid orientation
//   06-completed-run a device whose run completed: the Complete badge and the green steps
//   07-failed-run    a device whose run has a failed step: the Fail Detected badge and the red step
//   08-settings      the widget's own settings dialog (template edit mode, the tile's pencil "Edit Config")
// soarshelf packages all eight (its cap is 12), in name order: the pictures read as one tour.
//
// The widget reads the device record it sits on, so the spec creates three scratch detail templates on ztpf_devices
// (one graph each), tracks them on the run's ledger, selects one on a device's record, and the teardown removes them.
// Device names on the box are placeholders in every picture (shownAs).
//
// Run (from soarshelf, through the Makefile; never `docubot run`). Export the three device names first:
//   DOCUBOT_ZTP_GRAPH_DEVICE_RUNNING=<name> DOCUBOT_ZTP_GRAPH_DEVICE_COMPLETE=<name> DOCUBOT_ZTP_GRAPH_DEVICE_FAILED=<name> \
//   make widget-pictures W=ztp-automation-graph ENV=/path/to/.env.box [ONLY=gag01-03-node-tap]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { FsrList, pyfsr } from 'docubot/products/fortisoar';
import * as g from './driver';

// Content policy for a PUBLIC repo: redaction is on. Every IPv4 address and e-mail address is masked; dates stay.
const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[ztp-automation-graph ${new Date().toISOString().slice(11, 19)}] ${m}`);

/** The version under test: the tile type names it (name-version). */
const WIDGET_TYPE = 'ztpAutomationGraph-1.0.47';
const BASE = {
  title: 'ZTP Automation Step Graph', pollSeconds: 6, idlePollSeconds: 20, openInNewTab: true,
  graphWidth: 0, align: 'center', blinkCurrent: true,
};
/** One graph per template: its settings. The card layout is taller (six steps stacked), so it gets more height. */
const CONFIG: Record<keyof typeof g.TEMPLATES, Record<string, unknown>> = {
  overview: { ...BASE, graphHeight: 380, orientation: 'LR', nodeStyle: 'chip' },
  card: { ...BASE, title: 'Card nodes, top to bottom', graphHeight: 700, orientation: 'TB', nodeStyle: 'card' },
  grid: { ...BASE, title: 'Zig-zag grid', graphHeight: 380, orientation: 'GRID', nodeStyle: 'chip' },
};

/** Device names on the box, by role, as placeholders in every picture. */
const DEVICES = { running: 'device-a', complete: 'device-b', failed: 'device-c' };
// The three lab devices come from the environment, never from tracked source: a running device, a completed run and a
// run with a failed step. Export them before `make widget-pictures` (the device names stay out of the repo).
function labDevice(env: string): string {
  const v = process.env[env];
  if (!v) throw new Error(`set ${env} to a device name on the box (kept out of the tracked spec)`);
  return v;
}
const NAMES = {
  running: labDevice('DOCUBOT_ZTP_GRAPH_DEVICE_RUNNING'),
  complete: labDevice('DOCUBOT_ZTP_GRAPH_DEVICE_COMPLETE'),
  failed: labDevice('DOCUBOT_ZTP_GRAPH_DEVICE_FAILED'),
};

/** The scratch templates: one graph each, created once per run and tracked at once. */
let templating: Promise<void> | undefined;
function needTemplates(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  templating ??= (async () => {
    for (const key of Object.keys(g.TEMPLATES) as Array<keyof typeof g.TEMPLATES>) {
      const name = g.TEMPLATES[key];
      const body = {
        name, module: 'ztpf_devices', viewOptions: 'detail', type: 'rows', isDefault: false, visible: true, filters: [],
        config: { wid: randomUUID(), metadata: {}, actionButtons: [], rows: [{ wid: randomUUID(), _collapsed: false,
          columns: [{ style: 'col-lg-12', wid: randomUUID(), widgets: [{ type: WIDGET_TYPE, config: { wid: randomUUID(), ...CONFIG[key] } }] }] }] },
      };
      // Re-runs replace the template of the same name, so the layout always matches this file.
      const old = await soar.api<FsrList<pyfsr.BaseRecord>>('GET', `/api/3/system_view_templates?module=ztpf_devices&viewOptions=detail&name=${encodeURIComponent(name)}&$limit=5`);
      for (const o of old?.['hydra:member'] ?? []) await soar.api('DELETE', `/api/3/system_view_templates/${o.uuid}`);
      const made = await soar.api<pyfsr.SystemViewTemplate>('POST', '/api/3/system_view_templates', body);
      ctx.scratch.track({ kind: 'system_view_templates', id: String(made.uuid), label: name });
      log(`scratch template ${made.uuid} (${key}) draws ${WIDGET_TYPE}`);
    }
    // Device names are masked in every picture, so the placeholders are set before any picture is taken.
    const devs = await soar.api<FsrList<ZtpfDevice>>('GET', '/api/3/ztpf_devices?$limit=200');
    const byName = new Map<string, ZtpfDevice>((devs?.['hydra:member'] ?? []).map((d): [string, ZtpfDevice] => [String(d.name), d]));
    for (const role of Object.keys(NAMES) as Array<keyof typeof NAMES>) {
      const d = byName.get(NAMES[role]);
      if (!d) throw new Error(`device ${role} is not on the box`);
      ctx.shownAs(NAMES[role], DEVICES[role]);
    }
  })().catch((e) => { templating = undefined; throw e; });
  return templating;
}

// ZTPF records are not pyfsr models: the field this spec reads, on the BaseRecord shape.
interface ZtpfDevice extends pyfsr.BaseRecord { name?: string | null }

/** The device on the box with this role (by name). */
async function device(soar: FortisoarSession, role: keyof typeof NAMES): Promise<ZtpfDevice> {
  const devs = await soar.api<FsrList<ZtpfDevice>>('GET', `/api/3/ztpf_devices?name=${encodeURIComponent(NAMES[role])}&$limit=5`);
  const d = (devs?.['hydra:member'] ?? []).find((x) => x.name === NAMES[role]);
  if (!d) throw new Error(`device ${role} is not on the box`);
  return d;
}

/** Open the device's record with the template selected and the graph drawn. */
async function openDevice(ctx: StepCtx, soar: FortisoarSession, role: keyof typeof NAMES, tpl: keyof typeof g.TEMPLATES): Promise<void> {
  await needTemplates(ctx, soar);
  const d = await device(soar, role);
  await soar.ui.viewTemplateEditor.openRecordDetail('ztpf_devices', String(d.uuid), { editor: true });
  await soar.ui.viewTemplateEditor.selectTemplate(g.TEMPLATES[tpl]);
  await g.waitForGraph(soar.page);
}

export default chapter('widget-ztp-automation-graph', {  // pictures stage under .docubot/staging/widgets/ztp-automation-graph (DOCUBOT_CONTENT_DIR, set by scripts/widget-pictures.sh)
  devices: ['soar'],
  scratch: ['system_view_templates'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'gag01-01-overview': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openDevice(ctx, soar, 'running', 'overview');
      await soar.shot('01-overview', { target: g.graph(soar.page) });
    },

    'gag01-02-header': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openDevice(ctx, soar, 'running', 'overview');
      // The header alone is a sliver (under the sync's minimum), so it is framed with the top of the graph it labels.
      await soar.shot('02-header', { crop: g.headerAndGraph(soar.page), cropPadding: 8 });
    },

    'gag01-03-node-tap': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openDevice(ctx, soar, 'running', 'overview');
      await g.tapNode(soar.page, 1);   // step 2, queued behind the running step 1
      await soar.shot('03-node-tap', { target: g.graph(soar.page) });
    },

    'gag01-04-card-nodes': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openDevice(ctx, soar, 'running', 'card');
      await soar.shot('04-card-nodes', { target: g.graph(soar.page) });
    },

    'gag01-05-zigzag-grid': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openDevice(ctx, soar, 'running', 'grid');
      await soar.shot('05-zigzag-grid', { target: g.graph(soar.page) });
    },

    'gag01-06-completed-run': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openDevice(ctx, soar, 'complete', 'overview');
      await soar.shot('06-completed-run', { target: g.graph(soar.page) });
    },

    'gag01-07-failed-run': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openDevice(ctx, soar, 'failed', 'overview');
      await soar.shot('07-failed-run', { target: g.graph(soar.page) });
    },

    'gag01-08-settings': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openDevice(ctx, soar, 'running', 'overview');
      // The tile's own pencil ("Edit Config") in template edit mode: the widget's settings dialog, not the visibility one.
      await soar.ui.viewTemplateEditor.enterDetailEditMode();
      await soar.page.locator('button[id^="edit-widget-"]').first().click();
      const dialog = soar.page.locator('.modal-content').filter({ hasText: g.SETTINGS_TITLE }).last();
      await dialog.waitFor({ state: 'visible', timeout: 30_000 });
      await soar.shot('08-settings', { target: dialog });
      await soar.page.locator('[data-testid="ztp-ag-edit-cancel"]').first().click();
      await soar.ui.viewTemplateEditor.discardTemplateEdits();   // leaves edit mode without saving: the template is unchanged
    },
  },
});
