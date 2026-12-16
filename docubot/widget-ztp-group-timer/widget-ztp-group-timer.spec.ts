// FEATURE PICTURES for the ZTP Group Timer widget (soarshelf content/widgets/ztp-group-timer), one step per picture:
//   01-overview      a running run group: all five themes (digital LCD, flip digits, minimal text, spinner ring,
//                    compact badge) drawn live from the same run
//   02-finished      a finished run group: the digital and flip themes, the clock frozen at the run's total
//   03-flip          the flip-digits theme (HRS / MIN / SEC tiles) with the minimal text theme under it
//   04-minimal       the minimal text theme with the spinner ring under it
//   05-ring-badge    the spinner ring theme and the compact badge pill
//   06-settings      the widget's own settings dialog (template edit mode, the tile's pencil "Edit Config")
// soarshelf packages all six (its cap is 12), in name order: the pictures read as one tour. A single timer tile is
// about 130 px tall, below the sync's 320x200 minimum, so each picture frames a run of adjacent tiles.
//
// The widget reads the run group record it sits on, so the spec creates a scratch detail template on ztpf_run_groups
// (five timer tiles, one per theme), tracks it on the run's ledger, selects it on a run group's record, and the
// teardown removes it. Nothing on the box's own layouts changes.
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=ztp-group-timer ENV=/path/to/.env.box [ONLY=gtm01-03-flip]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { FsrList, pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

// Content policy for a PUBLIC repo: redaction is on. Every IPv4 address and e-mail address is masked; dates stay.
const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[ztp-group-timer ${new Date().toISOString().slice(11, 19)}] ${m}`);

/** The version under test: the tile type names it (name-version), so a stale box version shows up as no tile. */
const WIDGET_TYPE = 'ztpGroupTimer-1.0.6';

/** The scratch template: one timer tile per theme, drawn in TILES order. Created once per run, tracked at once. */
let templating: Promise<void> | undefined;
function needTemplate(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  templating ??= (async () => {
    const rows = w.TILES.map((t) => ({
      wid: randomUUID(), _collapsed: false,
      columns: [{ style: 'col-lg-12', wid: randomUUID(), widgets: [{
        type: WIDGET_TYPE,
        config: { wid: randomUUID(), title: t.title, theme: t.theme, refreshSecs: 5 },
      }] }],
    }));
    const body = {
      name: w.TEMPLATE, module: 'ztpf_run_groups', viewOptions: 'detail', type: 'rows', isDefault: false, visible: true, filters: [],
      config: { wid: randomUUID(), metadata: {}, actionButtons: [], rows },
    };
    // Re-runs find the same template by name and replace it, so the tile list always matches this file.
    const old = await soar.api<FsrList<pyfsr.BaseRecord>>('GET',`/api/3/system_view_templates?module=ztpf_run_groups&viewOptions=detail&name=${encodeURIComponent(w.TEMPLATE)}&$limit=5`);
    for (const o of old?.['hydra:member'] ?? []) await soar.api('DELETE', `/api/3/system_view_templates/${o.uuid}`);
    const made = await soar.api<pyfsr.SystemViewTemplate>('POST', '/api/3/system_view_templates', body);
    ctx.scratch.track({ kind: 'system_view_templates', id: String(made.uuid), label: w.TEMPLATE });
    log(`scratch template ${made.uuid} draws ${WIDGET_TYPE} x${w.TILES.length}`);
  })().catch((e) => { templating = undefined; throw e; });
  return templating;
}

// ZTPF records are not pyfsr models: these are the fields this spec reads, on the BaseRecord shape.
interface RunGroup extends pyfsr.BaseRecord { name?: string | null; ztpfRunning?: boolean | null; totalRunningTimeSeconds?: number | null }
interface RunStep extends pyfsr.BaseRecord { stepDone?: boolean | null; stepStartTimestamp?: string | null; stepStopTimestamp?: string | null }

/** Run groups, newest first, from the box. */
async function groups(soar: FortisoarSession): Promise<RunGroup[]> {
  const r = await soar.api<FsrList<RunGroup>>('GET', '/api/3/ztpf_run_groups?$limit=12&$orderby=-id');
  return r?.['hydra:member'] ?? [];
}

/** A run group that is still running on the box (the live clock). */
async function runningGroup(soar: FortisoarSession): Promise<RunGroup> {
  const g = (await groups(soar)).find((x) => x.ztpfRunning);
  if (!g) throw new Error('no running run group on the box: the live clock needs one');
  return g;
}

/** A finished run group whose step records the widget can read (every step done, with timestamps): the frozen clock.
 *  Steps are read the way the widget reads them: the steps query filtered by the group's name. */
async function finishedGroup(soar: FortisoarSession): Promise<RunGroup> {
  const r0 = await soar.api<FsrList<RunGroup>>('GET', '/api/3/ztpf_run_groups?$limit=300&$orderby=-id');
  for (const g of r0?.['hydra:member'] ?? []) {
    if (g.ztpfRunning || !((g.totalRunningTimeSeconds ?? 0) > 60)) continue;
    const r = await soar.api<FsrList<RunStep>>('POST', '/api/query/ztpf_device_automation_steps?$limit=2000', {
      logic: 'AND', filters: [{ field: 'ztpfRunGroups.name', operator: 'in', value: [g.name] }],
      __selectFields: ['stepStartTimestamp', 'stepStopTimestamp', 'stepDone'],
    });
    const steps: RunStep[] = r?.['hydra:member'] ?? [];
    if (steps.length && steps.every((x) => x.stepDone && x.stepStartTimestamp && x.stepStopTimestamp)) return g;
  }
  throw new Error('no finished run group with completed step records on the box: the frozen clock needs one');
}

/** Open the run group's detail page with the scratch template selected, and wait until tile `i` shows its clock. */
async function openGroup(ctx: StepCtx, soar: FortisoarSession, group: RunGroup, i: number): Promise<void> {
  await needTemplate(ctx, soar);
  await soar.ui.viewTemplateEditor.openRecordDetail('ztpf_run_groups', String(group.uuid), { editor: true });
  await soar.ui.viewTemplateEditor.selectTemplate(w.TEMPLATE);
  await w.waitForTile(soar.page, i);
}

export default chapter('widget-ztp-group-timer', {  // pictures stage under .docubot/staging/widgets/ztp-group-timer (DOCUBOT_CONTENT_DIR, set by scripts/widget-pictures.sh)
  devices: ['soar'],
  scratch: ['system_view_templates'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'gtm01-01-overview': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openGroup(ctx, soar, await runningGroup(soar), 0);
      await soar.shot('01-overview', { crop: w.span(soar.page, 0, 4), cropPadding: 8 });
    },

    'gtm01-02-finished': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openGroup(ctx, soar, await finishedGroup(soar), 0);
      await soar.shot('02-finished', { crop: w.span(soar.page, 0, 1), cropPadding: 8 });
    },

    'gtm01-03-flip': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openGroup(ctx, soar, await runningGroup(soar), 1);
      await soar.shot('03-flip', { crop: w.span(soar.page, 1, 2), cropPadding: 8 });
    },

    'gtm01-04-minimal': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openGroup(ctx, soar, await runningGroup(soar), 2);
      await soar.shot('04-minimal', { crop: w.span(soar.page, 2, 3), cropPadding: 8 });
    },

    'gtm01-05-ring-badge': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openGroup(ctx, soar, await runningGroup(soar), 3);
      await soar.shot('05-ring-badge', { crop: w.span(soar.page, 3, 4), cropPadding: 8 });
    },

    'gtm01-06-settings': async (ctx) => {
      const soar = await ctx.open(fortisoar, 'soar');
      await openGroup(ctx, soar, await runningGroup(soar), 0);
      // The tile's own pencil ("Edit Config") in template edit mode: the widget's settings dialog, not the visibility one.
      await soar.ui.viewTemplateEditor.enterDetailEditMode();
      await soar.page.locator('button[id^="edit-widget-"]').first().click();
      const dialog = soar.page.locator('.modal-content').filter({ hasText: w.SETTINGS_TITLE }).last();
      await dialog.waitFor({ state: 'visible', timeout: 30_000 });
      await soar.shot('06-settings', { target: dialog });
      await soar.page.locator('#cfg-cancel, [data-testid="cfg-cancel"]').first().click();
      await soar.ui.viewTemplateEditor.discardTemplateEdits();   // leaves edit mode without saving: the template is unchanged
    },
  },
});
