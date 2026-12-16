// FEATURE TOUR for the FortiEDR Command Timeline widget (soarshelf content/widgets/fortiedr-command-timeline, v1.2.0), one
// picture per feature, in the order the package shows them. The widget is a View Panel widget: the pictures are taken on
// an alert's detail view, where it is placed in the alert's default detail template for the run and removed again at
// teardown (the template is restored to its saved layout, verified by read-back).
//
// The alert is the one whose sourcedata carries a FortiEDR command timeline (the solution pack's detection demo alert on
// the reference box), found by name. Nothing about the box is written into this file.
//
//   01-overview            (fct01-01)  the whole timeline: the event header, the process chain, the signals per step
//   02-event-header        (fct01-02)  the narrative line, the summary facts (processes, activity, span, OS, ASN, events)
//   03-lead-expanded       (fct01-03)  the folded lead-in expanded ("Show the earlier N"): the chain from its first process
//   04-step-signals        (fct01-04)  one step, zoomed: the command line's tokens and the signal chips (socket, elevation, temp path)
//   05-step-details        (fct01-05)  one step opened: its stages (certificate, bits, child PID, time) and module frames
//   06-graph               (fct01-06)  the Graph tab: nodes with ancestry, activity and internet-host edges, and the legend
//   07-graph-node          (fct01-07)  a graph node tapped: its node detail (its process stages and command lines)
//   08-settings            (fct01-08)  the widget's own settings dialog, last (the template's edit mode, the tile's pencil)
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=fortiedr-command-timeline ENV=/path/to/.env.box [ONLY=fct01-04-step-signals]
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { FsrList, pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'fortiedrCommandTimeline-1.2.1';
const ALERT_NAME = 'bash - Suspicious Application on unknown device';   // the FortiEDR detection demo pack's alert (its record name)
const SETTINGS_HEADER = 'FortiEDR Command Timeline';

// Content policy for a PUBLIC repo: redaction is on; every IPv4 address and e-mail is masked; dates stay (UI content).
const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[fortiedr-command-timeline ${new Date().toISOString().slice(11, 19)}] ${m}`);

async function open(ctx: StepCtx): Promise<FortisoarSession> {
  return ctx.open(fortisoar, 'soar');
}

// The view-template layout this spec reads: rows of columns of widgets, and the Alert Details tabs holding rows of their own.
interface TemplateLayout { wid?: string; columns?: { style?: string; widgets?: TemplateWidget[] }[] }
interface TemplateWidget { type?: string; config?: { tabs?: { widget: { config: { rows: TemplateLayout[] } } }[] } & Record<string, unknown> }
interface DetailTemplate extends pyfsr.SystemViewTemplate { config?: { rows?: TemplateLayout[] } }

/** The alert's detail template for alerts: the default detail layout (the one the alert page renders). */
async function defaultDetailTemplate(soar: FortisoarSession): Promise<DetailTemplate> {
  const all = await soar.api<FsrList<pyfsr.SystemViewTemplate>>('GET', '/api/3/system_view_templates?module=alerts&viewOptions=detail&$limit=50');
  const rows = all?.['hydra:member'] ?? [];
  const row = rows.find((r) => String(r.isDefault).toLowerCase() === 'true') ?? rows[0];
  if (!row) throw new Error('no default detail template for alerts on this box');
  return soar.api<DetailTemplate>('GET', `/api/3/system_view_templates/${row.uuid}`);
}

/** The alert the timeline is pictured on: the demo alert by name (the one whose sourcedata carries the timeline). */
async function demoAlertUuid(soar: FortisoarSession): Promise<string> {
  const res = await soar.api<FsrList<pyfsr.Alert>>('GET', '/api/3/alerts?$limit=500');
  const hit = (res?.['hydra:member'] ?? []).find((a) => a.name === ALERT_NAME);
  if (!hit) throw new Error(`no alert named "${ALERT_NAME}" on this box (the solution pack's detection demo alert)`);
  return String(hit.uuid);
}

/** The rows of the Alert Details tab (the first tab of the template's tabs widget). */
function alertDetailsRows(tpl: DetailTemplate): TemplateLayout[] {
  for (const row of tpl.config?.rows ?? []) for (const col of row.columns ?? []) for (const w of col.widgets ?? []) {
    const tabs = w?.config?.tabs;
    if (Array.isArray(tabs) && tabs.length) return tabs[0].widget.config.rows;
  }
  throw new Error('the alert detail template has no tabs');
}

/**
 * Place the widget in the alert's default detail template for the duration of `body`, then restore the template exactly
 * as it was. The restore is read back and compared (a restore that does not take fails the step, with the evidence).
 * The template is an installation setting shared by every analyst, so this runs only for the picture steps.
 */
async function withTimelineOnAlert<T>(soar: FortisoarSession, body: () => Promise<T>): Promise<T> {
  const original = await defaultDetailTemplate(soar);
  const placed: DetailTemplate = JSON.parse(JSON.stringify(original));
  // The default layout shows its rows inside the tabs: the timeline goes into the Alert Details tab (the first tab), not
  // the top level, where the view panel never mounts it.
  alertDetailsRows(placed).unshift({
    wid: 'fctl-pic-row',
    columns: [{ style: 'col-lg-12', widgets: [{ type: WIDGET_TYPE, config: { wid: 'fctl-pic-widget', title: 'FortiEDR Command Timeline', graphHeight: 340, showModules: true } }] }],
  });
  await soar.api('PUT', `/api/3/system_view_templates/${original.uuid}`, placed);
  log(`timeline placed in the default alert detail template (${original.uuid})`);
  try {
    return await body();
  } finally {
    await w.reopenCollabPanel(soar.page);
    await soar.api('PUT', `/api/3/system_view_templates/${original.uuid}`, original);
    const back = await defaultDetailTemplate(soar);
    const same = JSON.stringify(back.config?.rows ?? null) === JSON.stringify(original.config?.rows ?? null);
    if (!same) throw new Error(`alert detail template ${original.uuid} was not restored to its saved layout (read-back differs)`);
    log('alert detail template restored (read back equal)');
  }
}

/** Open the demo alert's detail view with the timeline drawn. */
async function openAlert(soar: FortisoarSession): Promise<void> {
  const id = await demoAlertUuid(soar);
  // A full page load after the template PUT: the open SPA keeps the template it loaded before the change.
  await soar.page.reload({ waitUntil: 'domcontentloaded' });
  await soar.page.waitForFunction(() => !!document.querySelector('.widget-placement'), undefined, { timeout: 60_000 });
  await soar.ui.viewTemplateEditor.openRecordDetail('alerts', id);
  await w.closeCollabPanel(soar.page);
  await w.frame(soar.page);
  await w.waitForTimeline(soar.page);
}

export default chapter('widget-fortiedr-command-timeline', {  // pictures stage under .docubot/staging/widgets/fortiedr-command-timeline (DOCUBOT_CONTENT_DIR, set by scripts/widget-pictures.sh)
  devices: ['soar'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'fct01-01-overview': async (ctx) => {
      const soar = await open(ctx);
      await withTimelineOnAlert(soar, async () => {
        await openAlert(soar);
        await soar.shot('01-overview', { target: w.widget(soar.page) });
      });
    },

    'fct01-02-event-header': async (ctx) => {
      const soar = await open(ctx);
      await withTimelineOnAlert(soar, async () => {
        await openAlert(soar);
        await soar.shot('02-event-header', { crop: [w.header(soar.page)], cropPadding: 90 });
      });
    },

    'fct01-03-lead-expanded': async (ctx) => {
      const soar = await open(ctx);
      await withTimelineOnAlert(soar, async () => {
        await openAlert(soar);
        await w.showLead(soar.page);
        await soar.shot('03-lead-expanded', { target: w.widget(soar.page) });
      });
    },

    'fct01-04-step-signals': async (ctx) => {
      const soar = await open(ctx);
      await withTimelineOnAlert(soar, async () => {
        await openAlert(soar);
        await soar.shot('04-step-signals', { crop: [w.stepWithSignals(soar.page)], cropPadding: 60 });
      });
    },

    'fct01-05-step-details': async (ctx) => {
      const soar = await open(ctx);
      await withTimelineOnAlert(soar, async () => {
        await openAlert(soar);
        const step = w.stepWithSignals(soar.page);
        await w.openStep(soar.page, step);
        await soar.shot('05-step-details', { crop: [step], cropPadding: 40 });
      });
    },

    'fct01-06-graph': async (ctx) => {
      const soar = await open(ctx);
      await withTimelineOnAlert(soar, async () => {
        await openAlert(soar);
        await w.openGraph(soar.page);
        await w.assertUncovered(soar.page);
        await soar.shot('06-graph', { target: w.widget(soar.page) });
      });
    },

    'fct01-07-graph-node': async (ctx) => {
      const soar = await open(ctx);
      await withTimelineOnAlert(soar, async () => {
        await openAlert(soar);
        await w.openGraph(soar.page);
        await w.assertUncovered(soar.page);
        const detail = await w.tapNode(soar.page);
        await soar.shot('07-graph-node', { crop: [w.widget(soar.page), detail], cropPadding: 8 });
      });
    },
    'fct01-08-settings': async (ctx) => {
      const soar = await open(ctx);
      await withTimelineOnAlert(soar, async () => {
        await openAlert(soar);
        // The tile's own pencil in template edit mode: the widget's settings dialog, not the visibility one.
        await soar.ui.viewTemplateEditor.enterDetailEditMode();
        await soar.page.locator('button[id^="edit-widget-"]').first().click();
        const dialog = soar.page.locator('.modal-content').filter({ has: soar.page.locator('h4.modal-title', { hasText: SETTINGS_HEADER }) }).last();
        await dialog.waitFor({ state: 'visible', timeout: 30_000 });
        await soar.shot('08-settings', { target: dialog });
        await soar.page.locator('[data-testid="fortiedr-command-timeline-cfg-cancel"]').click();
        await soar.ui.viewTemplateEditor.discardTemplateEdits();
      });
    },
  },
});
