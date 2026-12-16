// FEATURE TOUR for the Action Renderer widget (soarshelf content/widgets/action-renderer, v1.0.11), one picture per
// feature, in the order the package shows them (the file number is the tour position; the step id is a stable handle for
// ONLY=). The settings wizard (the widget's own edit form) comes LAST, as the settings of the tour:
//   01-overview            (arr01-01)  the table of a real operation's output: a FortiSOAR API call, Run button, version
//   02-card-style          (arr01-02)  the "Card" table preset (each row as a panel)
//   03-raw-json            (arr01-03)  Raw JSON output: a real utility operation's result (a CIDR check)
//   04-jinja-output        (arr01-04)  Jinja output: an inline template rendered to HTML over the executed sample
//   05-compact-sticky      (arr01-05)  "Compact" preset with a sticky header
//   06-source-connector    (arr01-06)  settings step 1: the connector picker open (search and choices)
//   07-source-operation    (arr01-07)  settings step 1: the operation picker open over the chosen connector
//   08-params              (arr01-08)  settings step 2: a playbook source's input variables (textareas) and the resolve preview
//   09-run-sample          (arr01-09)  settings step 3: Run with current record, the sample output
//   10-output-path         (arr01-10)  settings step 4: Table mode, the path into the result with its status line
//   11-output-columns      (arr01-11)  settings step 4: the explicit columns editor (path, header, align)
//   12-jinja-editor        (arr01-12)  settings step 4: the Jinja editor (executed sample, template, rendered HTML output)
// soarshelf packages up to twelve pictures by file name. The Params picture uses a playbook source because the connector
// Params step's text inputs do not bind on the reference box (see the report of the widget's docubot work).
//
// Every picture is taken of the widget element (or its wizard dialog, or a crop around the wizard and its popup) and
// nothing else. The scratch dashboard carrying the five tiles is created through the API and tracked on the run's ledger,
// removed at teardown. Nothing is saved from the wizard: each wizard is closed without Save and the dashboard is left in
// view mode.
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=action-renderer ENV=/path/to/.env.box [ONLY=arr01-06-source-connector]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const DASHBOARD = 'docubot widget capture action-renderer';
const WIDGET_TYPE = 'actionRendererWidget-1.0.13';
/** The Utilities connector's Default configuration on the reference box (the connector config the tiles run with). */
const UTIL_CONFIG = 'e25ce199-ab4b-4f99-a6a4-6c3c19345564';
const UTIL = { kind: 'connector', name: 'cyops_utilities', version: '3.7.3', label: 'Utilities', config: UTIL_CONFIG, configRequired: true };
const MAKE_CALL = { operation: 'make_cyops_request', operationTitle: 'FSR: Make FortiSOAR API Call' };
// The playbook list: real FortiSOAR data with no IP-like text (an alert record carries IPs, which the picture policy masks
// across a whole sample block).
const PLAYBOOKS = '/api/3/workflows?$limit=5&$orderby=-createDate';
const COLUMNS = [
  { path: 'name', header: 'Playbook' },
  { path: 'isActive', header: 'Active' },
  { path: 'synchronous', header: 'Synchronous' },
  { path: 'singleRecordExecution', header: 'Single record' },
];
const JINJA_TEMPLATE = "<h4>Latest playbooks</h4><table><tr><th>Playbook</th><th>Status</th><th>Description</th></tr>{% for p in vars.input.result['hydra:member'] %}<tr><td><b>{{ p.name }}</b></td><td>{{ 'active' if p.isActive else 'inactive' }}</td><td>{{ p.description or '' }}</td></tr>{% endfor %}</table><p>{{ vars.input.result['hydra:member'] | length }} playbooks shown.</p>";

/** The scratch dashboard's tiles: one per output feature, each a saved wizard configuration (no typing needed to show it). */
const TILES: Array<{ title: string; config: Record<string, unknown> }> = [
  { title: w.TILE_TABLE, config: { source: { ...UTIL, ...MAKE_CALL }, params: { iri: PLAYBOOKS, method: 'GET', body: '' },
    output: { mode: 'table', table: { rootPath: 'hydra:member', mode: 'columns', style: 'striped', stickyHeader: false, emptyMessage: 'No playbooks', columns: COLUMNS } } } },
  { title: w.TILE_CARDS, config: { source: { ...UTIL, ...MAKE_CALL }, params: { iri: PLAYBOOKS, method: 'GET', body: '' },
    output: { mode: 'table', table: { rootPath: 'hydra:member', mode: 'columns', style: 'card', stickyHeader: false, emptyMessage: 'No playbooks', columns: COLUMNS.slice(0, 3) } } } },
  { title: w.TILE_COMPACT, config: { source: { ...UTIL, ...MAKE_CALL }, params: { iri: PLAYBOOKS, method: 'GET', body: '' },
    output: { mode: 'table', table: { rootPath: 'hydra:member', mode: 'columns', style: 'compact', stickyHeader: true, emptyMessage: 'No playbooks', columns: COLUMNS } } } },
  { title: w.TILE_RAW, config: { source: { ...UTIL, operation: 'ip_cidr_check', operationTitle: 'Utils: Is IP in CIDR' },
    params: { ip_address: '198.51.100.7', cidr: '198.51.100.0/24' }, output: { mode: 'raw', table: { rootPath: '', mode: 'auto', columns: [] } } } },
  { title: w.TILE_JINJA, config: { source: { ...UTIL, ...MAKE_CALL }, params: { iri: '/api/3/workflows?$limit=6&$orderby=-createDate', method: 'GET', body: '' },
    output: { mode: 'jinja', jinjaTemplate: JINJA_TEMPLATE } } },
];

// Content policy for a PUBLIC repo: redaction is on; every IPv4 address and e-mail is masked; dates stay (UI content).
// The tiles' example data uses documentation-range addresses only; the policy masks any address that would show.
// Every IPv4 is masked except the documentation ranges (RFC 5737), which the CIDR sample uses on purpose.
const IPV4 = /\b(?!(?:192\.0\.2|198\.51\.100|203\.0\.113)\.)\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[action-renderer ${new Date().toISOString().slice(11, 19)}] ${m}`);

async function open(ctx: StepCtx): Promise<FortisoarSession> {
  return ctx.open(fortisoar, 'soar');
}

/** The scratch dashboard with the five tiles, built on the first step that needs it and tracked the moment it exists. */
let seeding: Promise<void> | undefined;
function needDashboard(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  seeding ??= (async () => {
    const body = {
      displayName: DASHBOARD,
      type: 'rows',
      templateType: 'dashboard',
      isDefault: false,
      hidden: false,
      config: {
        wid: randomUUID(),
        metadata: { customTemplateTitle: DASHBOARD },
        rows: TILES.map((t) => ({
          wid: randomUUID(),
          columns: [{ style: 'col-lg-12', widgets: [{ type: WIDGET_TYPE, config: { wid: randomUUID(), title: t.title, ...t.config } }] }],
        })),
      },
    };
    const made = await soar.api<pyfsr.Dashboard>('POST', '/api/3/dashboard', body);
    ctx.scratch.track({ kind: 'dashboard', id: String(made.uuid) });
    log(`scratch dashboard ${made.uuid} carries ${TILES.length} tiles of ${WIDGET_TYPE}`);
  })().catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

/** Land on the scratch dashboard with every tile's result drawn (view mode). */
async function openView(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  for (const t of TILES) await w.waitForResult(soar.page, t.title);
}

/** Open a tile's wizard in dashboard edit mode. Wizard steps never save: the dashboard is left by discarding the edit. */
async function openWizard(ctx: StepCtx, soar: FortisoarSession, title: string): Promise<ReturnType<typeof w.wizard>> {
  await openView(ctx, soar);
  await soar.ui.dashboards.enterEditMode();
  return w.openWizard(soar.page, title);
}

async function closeWizard(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  await w.closeWizard(soar.page);
  await soar.ui.dashboards.gotoDashboards();   // discards the edit session; nothing was saved
}

export default chapter('widget-action-renderer', {  // pictures stage under .docubot/staging/widgets/action-renderer (DOCUBOT_CONTENT_DIR, set by scripts/widget-pictures.sh)
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'arr01-01-overview': async (ctx) => {
      const soar = await open(ctx);
      await openView(ctx, soar);
      await w.frame(soar.page, w.TILE_TABLE);
      await soar.shot('01-overview', { crop: w.band(soar.page, w.TILE_TABLE, w.widget(soar.page, w.TILE_TABLE).locator('.action-renderer-table-wrap').first()), cropPadding: 8 });
    },

    'arr01-02-card-style': async (ctx) => {
      const soar = await open(ctx);
      await openView(ctx, soar);
      await w.frame(soar.page, w.TILE_CARDS);
      await soar.shot('02-card-style', { crop: w.band(soar.page, w.TILE_CARDS, w.widget(soar.page, w.TILE_CARDS).locator('.action-renderer-table-wrap').first()), cropPadding: 8 });
    },

    'arr01-03-raw-json': async (ctx) => {
      const soar = await open(ctx);
      await openView(ctx, soar);
      await w.frame(soar.page, w.TILE_RAW);
      await soar.shot('03-raw-json', { crop: w.band(soar.page, w.TILE_RAW, w.widget(soar.page, w.TILE_RAW).locator('.action-renderer-result-raw').first()), cropPadding: 8 });
    },

    'arr01-04-jinja-output': async (ctx) => {
      const soar = await open(ctx);
      await openView(ctx, soar);
      await w.frame(soar.page, w.TILE_JINJA);
      await soar.shot('04-jinja-output', { crop: w.band(soar.page, w.TILE_JINJA, w.widget(soar.page, w.TILE_JINJA).locator('.action-renderer-jinja-rendered').first()), cropPadding: 8 });
    },

    'arr01-05-compact-sticky': async (ctx) => {
      const soar = await open(ctx);
      await openView(ctx, soar);
      await w.frame(soar.page, w.TILE_COMPACT);
      await soar.shot('05-compact-sticky', { crop: w.band(soar.page, w.TILE_COMPACT, w.widget(soar.page, w.TILE_COMPACT).locator('.action-renderer-table-wrap').first()), cropPadding: 8 });
    },

    'arr01-06-source-connector': async (ctx) => {
      const soar = await open(ctx);
      const dlg = await openWizard(ctx, soar, w.TILE_TABLE);
      const list = await w.openPicker(soar.page, 'Connector', 'Utilities');
      await soar.shot('06-source-connector', { crop: [dlg, list], cropPadding: 8 });
      await soar.page.keyboard.press('Escape');
      await closeWizard(ctx, soar);
    },

    'arr01-07-source-operation': async (ctx) => {
      const soar = await open(ctx);
      const dlg = await openWizard(ctx, soar, w.TILE_TABLE);
      const list = await w.openPicker(soar.page, 'Operation', 'FSR: Make');
      await soar.shot('07-source-operation', { target: dlg });
      await soar.page.keyboard.press('Escape');
      await closeWizard(ctx, soar);
    },

    'arr01-08-params': async (ctx) => {
      const soar = await open(ctx);
      const dlg = await openWizard(ctx, soar, w.TILE_TABLE);
      // A playbook source's input variables are plain textareas (the connector form's text inputs do not bind here).
      await dlg.locator('button', { hasText: 'Playbook' }).first().click();
      await w.pickFirst(soar.page, 'Action playbook', 'Specified by User');
      await w.gotoStep(soar.page, 2);
      await w.fillPlaybookParam(soar.page, 'domain', 'example.com');
      await w.resolvePreview(soar.page);
      await soar.shot('08-params', { target: dlg });
      await closeWizard(ctx, soar);
    },

    'arr01-09-run-sample': async (ctx) => {
      const soar = await open(ctx);
      const dlg = await openWizard(ctx, soar, w.TILE_TABLE);
      await w.gotoStep(soar.page, 3);
      await w.runSample(soar.page);
      await soar.shot('09-run-sample', { target: dlg });
      await closeWizard(ctx, soar);
    },

    'arr01-10-output-path': async (ctx) => {
      const soar = await open(ctx);
      const dlg = await openWizard(ctx, soar, w.TILE_TABLE);
      await w.gotoStep(soar.page, 3);
      await w.runSample(soar.page);
      await w.gotoStep(soar.page, 4);
      await w.outputTab(soar.page, 'Table');
      const pills = dlg.locator('ul.nav-pills').first();
      await soar.shot('10-output-path', { crop: [pills, w.pathStatusLine(soar.page), w.pathSample(soar.page)], cropPadding: 8 });
      await closeWizard(ctx, soar);
    },

    'arr01-11-output-columns': async (ctx) => {
      const soar = await open(ctx);
      const dlg = await openWizard(ctx, soar, w.TILE_TABLE);
      await w.gotoStep(soar.page, 4);
      await w.outputTab(soar.page, 'Table');
      await w.columnsEditor(soar.page).scrollIntoViewIfNeeded();
      await soar.shot('11-output-columns', { crop: [w.tableModeBlock(soar.page), w.columnsEditor(soar.page)], cropPadding: 8 });
      await closeWizard(ctx, soar);
    },

    'arr01-12-jinja-editor': async (ctx) => {
      const soar = await open(ctx);
      const dlg = await openWizard(ctx, soar, w.TILE_JINJA);
      await w.gotoStep(soar.page, 3);
      await w.runSample(soar.page);
      await w.gotoStep(soar.page, 4);
      await w.outputTab(soar.page, 'Jinja template');
      await w.typeJinjaTemplate(soar.page, JINJA_TEMPLATE);
      await w.renderJinja(soar.page);
      await soar.shot('12-jinja-editor', { target: dlg });
      await closeWizard(ctx, soar);
    },
  },
});
