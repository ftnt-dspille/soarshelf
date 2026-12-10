// FEATURE PICTURES for the Fortinet FortiNDR Cloud v2 connector (ConnectorsV2/fortinet-fortindr-cloudv2, 1.2.5), one
// step per picture, in the order the package's README reads:
//   01-configuration     the connector's Configurations tab: region, API token (write-only), verify SSL; the account UUID field is masked
//   02-operations        the Actions & Playbooks tab: the operations the connector exposes
//   03-ingestion         the Data Ingestion wizard's settings for the FortiNDR detection feed (status, backfill, cap).
//                        Blocked while the connector is missing from the Data Ingestion list (ingestion_sources): the step fails there.
//   04-ingested-alerts   the Alerts list holding the detections the ingestion wrote
//   05-alert-record      one ingested alert: rule name, severity, source IP, MITRE ID, description and indicators
//   06-use-case          the "FortiNDR Cloud > Hunt from Alert (Investigation)" playbook on the canvas (imported to the box)
// The pictures read the box's own data (alert names, rule names and account identifiers stay visible); the kit's
// FortiSOAR policy maps every non-documentation IP to a documentation address in each shot.
//
// Run (from the soarshelf repo, through the wrapper; never `docubot run`):
//   scripts/connector-pictures.sh ENV=/path/to/.env.box [ONLY=fndr01-03-ingestion]
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import * as c from './driver';

const LABEL = 'Fortinet FortiNDR Cloud v2';   // the connector's display label (the Content Hub tile title)
const VERSION = '1.2.5';                     // the release these pictures document
const SOURCE = 'Fortinet FortiNDR Cloud v2'; // the alert source the ingestion mapping writes

// Content policy for a PUBLIC repo: dates are UI content; e-mail addresses and internal 10.x addresses are masked.
const policy: ContentPolicy = {
  name: 'soarshelf-connector',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [/[\w.+-]+@[\w.-]+\.\w+/, /\b10\.99\.\d{1,3}\.\d{1,3}\b/],
};

const log = (m: string): void => console.log(`[fortindr-cloudv2 ${new Date().toISOString().slice(11, 19)}] ${m}`);

async function open_(ctx: StepCtx): Promise<FortisoarSession> {
  return ctx.open(fortisoar, 'soar');
}

export default chapter('connector-fortindr-cloudv2', {   // pictures stage under .docubot/staging/<DOCUBOT_CONTENT_DIR>
  devices: ['soar'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'fndr01-01-configuration': async (ctx) => {
      const soar = await open_(ctx);
      await c.openDetail(soar, LABEL);
      // The account UUID is box data the operator approved masking: only that field is boxed.
      await soar.shot('01-configuration', { maskSelectors: ['input[name="account_uuid"]'] });
    },

    'fndr01-02-operations': async (ctx) => {
      const soar = await open_(ctx);
      await c.openDetail(soar, LABEL);
      await c.openTab(soar, 'Actions & Playbooks');
      await soar.shot('02-operations');
    },

    'fndr01-03-ingestion': async (ctx) => {
      const soar = await open_(ctx);
      await soar.ui.dataIngestion.openWizard({ label: LABEL, version: VERSION });
      await soar.shot('03-ingestion', { target: soar.page.locator('.modal-content, .modal-dialog').first() });
      await c.closeModal(soar.page);
    },

    'fndr01-04-ingested-alerts': async (ctx) => {
      const soar = await open_(ctx);
      await soar.reloadAppRoot();   // a full load clears the connector panel the earlier steps left open
      await soar.ui.modules.openModuleList('alerts');
      await soar.shot('04-ingested-alerts');
    },

    'fndr01-05-alert-record': async (ctx) => {
      const soar = await open_(ctx);
      const id = await c.firstIngestedAlert(soar, SOURCE);
      log(`showing ingested alert ${id}`);
      await soar.reloadAppRoot();
      await soar.ui.modules.openRecord('alerts', id);
      await soar.shot('05-alert-record');
    },
    'fndr01-06-use-case': async (ctx) => {
      const soar = await open_(ctx);
      const id = await c.useCasePlaybook(soar, 'FortiNDR Cloud > Hunt from Alert (Investigation)');
      await soar.go('main.playbookDetail', { params: { id }, reload: true });
      await soar.shot('06-use-case');
    },
  },
});
