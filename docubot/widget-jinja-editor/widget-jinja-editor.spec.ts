// FEATURE TOUR for the Jinja Editor widget (soarshelf content/widgets/jinja-editor), one picture per feature, in the
// order the package shows them (the file number is the tour position; the step id is a stable handle for ONLY=):
//   01-overview             (jed01-01)  the Loop example, rendered: input JSON, template, Raw output
//   02-example-picker       (jed01-07)  the Insert example list on the Conditional example, rendered
//   03-format-json          (jed01-08)  an unformatted input JSON after Format JSON
//   04-completion           (jed01-02)  the template completion list over a partial expression (details pane hidden)
//   05-lint-error           (jed01-03)  lint squiggles on a broken template, and the render's error display
//   06-filter-palette       (jed01-04)  the Filters palette open and searched (filter name, return type, "try")
//   07-layout-output-focus  (jed01-09)  the output-focus pane layout preset
//   08-expand-output        (jed01-10)  the output pane's expand modal (larger view of the rendered output)
//   09-html-output          (jed01-05)  the HTML output tab rendering the alert summary table (json2html)
//   10-settings             (jed01-06)  the widget's own settings dialog, last (dashboard edit mode, the tile's pencil)
// soarshelf packages up to twelve pictures by file name. "Load current record" is not pictured: it is a View Panel
// control and needs a record view that carries the widget.
//
// Every picture is taken of the widget element (or its settings dialog or expand modal, or a crop around the widget and
// a popup) and nothing else. The scratch dashboard carrying the widget is created through the API, tracked on the run's
// ledger and removed at teardown.
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=jinja-editor ENV=/path/to/.env.box [ONLY=jed01-07-example-picker]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const DASHBOARD = 'docubot widget capture jinja-editor';
const WIDGET_TYPE = 'jinjaEditorWidget-1.2.4';
const LOOP = 'Loop — render a table of alerts';
const CONDITIONAL = 'Conditional — if / elif / else';
const HTML_EXAMPLE = 'Alert summary — HTML table via json2html';
const MINIFIED_INPUT = '{"vars":{"input":{"records":[{"name":"Port scan","severity":"medium"},{"name":"Suspicious login","severity":"high","assigned_to":"soc"}]}}}';

// Content policy for a PUBLIC repo: redaction is on; every IPv4 address and e-mail is masked; dates stay (UI content).
// The widget's example data uses documentation-range addresses only; the policy masks any address that would show.
const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[jinja-editor ${new Date().toISOString().slice(11, 19)}] ${m}`);

async function open(ctx: StepCtx): Promise<FortisoarSession> {
  return ctx.open(fortisoar, 'soar');
}

/** The scratch dashboard with one full-width tile carrying the widget at the version under test. Built on the first
 *  step that needs it and tracked the moment it exists. */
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
        rows: [{
          wid: randomUUID(),
          columns: [{
            style: 'col-lg-12',
            widgets: [{ type: WIDGET_TYPE, config: { wid: randomUUID(), title: w.TILE } }],
          }],
        }],
      },
    };
    const made = await soar.api<pyfsr.Dashboard>('POST', '/api/3/dashboard', body);
    ctx.scratch.track({ kind: 'dashboard', id: String(made.uuid) });
    log(`scratch dashboard ${made.uuid} carries ${WIDGET_TYPE}`);
  })().catch((e) => { seeding = undefined; throw e; });
  return seeding;
}

/** Land on the scratch dashboard with the widget loaded and its editors drawn, at the wide viewport. */
async function openWidget(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  await w.waitForWidget(soar.page);
  await w.frame(soar.page);
}

export default chapter('widget-jinja-editor', {  // pictures stage under .docubot/staging/widgets/jinja-editor (DOCUBOT_CONTENT_DIR, set by scripts/widget-pictures.sh)
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'jed01-01-overview': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseExample(soar.page, LOOP, 'for alert in');
      await w.render(soar.page);
      await soar.shot('01-overview', { target: w.widget(soar.page) });
    },

    'jed01-07-example-picker': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseExample(soar.page, CONDITIONAL, 'risk_score');
      await w.render(soar.page);
      await soar.shot('02-example-picker', { target: w.widget(soar.page) });
    },

    'jed01-08-format-json': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseExample(soar.page, LOOP, 'for alert in');
      await w.formatInput(soar.page, MINIFIED_INPUT);
      await w.render(soar.page);
      await soar.shot('03-format-json', { target: w.widget(soar.page) });
    },

    'jed01-02-completion': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      const list = await w.openCompletion(soar.page, 'Hello {{ vars.inp');
      await soar.shot('04-completion', { crop: [w.widget(soar.page), list], cropPadding: 8 });
      await soar.page.keyboard.press('Escape');
    },

    'jed01-03-lint-error': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      // An if-block closed by endfor and an unclosed filter: lint squiggles, then the render's error display.
      await w.typeTemplate(soar.page, '{% if vars.input %}\n{{ vars.input.name | upper \n{% endfor %}');
      await w.waitForLintMarkers(soar.page);
      await w.render(soar.page).catch(() => undefined);
      await w.waitForErrorOutput(soar.page);
      const hover = await w.hoverLintError(soar.page);
      // The widget plus the marker hover above the error line: one crop, the hover is part of the picture.
      await soar.shot('05-lint-error', { crop: [w.widget(soar.page), hover], cropPadding: 8 });
    },

    'jed01-04-filter-palette': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseExample(soar.page, LOOP, 'for alert in');
      await w.openFilters(soar.page);
      await w.searchFilters(soar.page, 'upper');
      await soar.shot('06-filter-palette', { target: w.widget(soar.page) });
    },

    'jed01-09-layout-output-focus': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseExample(soar.page, LOOP, 'for alert in');
      await w.render(soar.page);
      await w.setLayout(soar.page, 'outputFocus');
      await soar.shot('07-layout-output-focus', { target: w.widget(soar.page) });
    },

    'jed01-10-expand-output': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseExample(soar.page, LOOP, 'for alert in');
      await w.render(soar.page);
      const modal = await w.openOutputExpand(soar.page);
      await soar.shot('08-expand-output', { target: modal });
      await w.closeExpand(soar.page);
    },

    'jed01-05-output-html': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseExample(soar.page, HTML_EXAMPLE, 'json2html');
      await w.render(soar.page);
      await w.setOutputTab(soar.page, 'HTML');
      await soar.shot('09-html-output', { target: w.widget(soar.page) });
    },

    'jed01-06-settings': async (ctx) => {
      const soar = await open(ctx);
      await needDashboard(ctx, soar);
      await soar.ui.dashboards.gotoDashboards();
      await soar.ui.dashboards.selectDashboard(DASHBOARD);
      await w.waitForWidget(soar.page);
      await soar.ui.dashboards.enterEditMode();
      await w.openSettings(soar.page);
      await soar.shot('10-settings', { target: w.settingsDialog(soar.page) });
      await w.closeSettings(soar.page);
      await soar.ui.dashboards.gotoDashboards();   // discards the edit session; nothing was saved
    },
  },
});
