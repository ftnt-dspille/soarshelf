// FEATURE PICTURES for the Firewall Owner Dashboard widget (soarshelf content/widgets/firewall-owner-dashboard, package
// firewallOwnerDashboard), one step per feature, the settings dialog last:
//   01-overview         the whole dashboard: announcements, device cards, the selected device's policies, at-a-glance
//   02-announcements    the announcements section (severity, scope, the window each one runs in)
//   03-device-cards     the device cards: role (primary, secondary), ADOM, serial, management address, uptime, CPU, memory
//   04-policies         the selected device's policies (24h): hits, action, enabled, section
//   05-device-select    another device chosen from its card: the detail panel follows it
//   06-at-a-glance      the at-a-glance sidebar of the selected device (uptime, last sync, CPU, memory)
//   07-adom-filter      the ADOM filter set to one ADOM: the device list narrows to it
//   08-settings         the widget's own settings dialog (dashboard edit mode, the tile's pencil "Edit Widget")
// soarshelf packages all eight (its cap is 12), in name order: the pictures read as one tour.
//
// The devices are the firewall_devices module's records (a lab fixture on the reference box: three devices in two
// ADOMs with their policies). The announcements are the widget's own demo list (mockDataService).
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=firewall-owner-dashboard ENV=/path/to/.env.box [ONLY=fw01-04-policies]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'firewallOwnerDashboard-1.0.1';            // the package this spec was written for (name-version)
const DASHBOARD = 'docubot widget capture firewall-owner-dashboard';

const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[firewall-owner ${new Date().toISOString().slice(11, 19)}] ${m}`);

async function open(ctx: StepCtx): Promise<FortisoarSession> {
  return ctx.open(fortisoar, 'soar');
}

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
            widgets: [{ type: WIDGET_TYPE, config: { wid: randomUUID(), title: 'Firewall Owner Dashboard', showAnnouncements: true, useLiveData: true } }],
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

async function openWidget(ctx: StepCtx, soar: FortisoarSession): Promise<void> {
  await needDashboard(ctx, soar);
  await soar.ui.dashboards.gotoDashboards();
  await soar.ui.dashboards.selectDashboard(DASHBOARD);
  await w.frame(soar.page);
  await w.waitForDevices(soar.page);
}

export default chapter('widget-firewall-owner-dashboard', {  // pictures stage under .docubot/staging/widgets/firewall-owner-dashboard
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'fw01-01-overview': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('01-overview', { target: w.widget(soar.page) });
    },

    'fw01-02-announcements': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('02-announcements', { target: w.announcements(soar.page) });
    },

    'fw01-03-device-cards': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('03-device-cards', { target: w.deviceCards(soar.page) });
    },

    'fw01-04-policies': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('04-policies', { target: w.detail(soar.page) });
    },

    'fw01-05-device-select': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.selectDevice(soar.page, 'fw-dc-edge-01');
      await soar.shot('05-device-select', { target: w.detail(soar.page) });
    },

    'fw01-06-at-a-glance': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('06-at-a-glance', { crop: [w.atAGlance(soar.page)], cropPadding: 40 });
    },

    'fw01-07-adom-filter': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.chooseAdom(soar.page, 'ADOM2');
      await soar.shot('07-adom-filter', { target: w.deviceCards(soar.page) });
    },

    'fw01-08-settings': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.ui.dashboards.enterEditMode();
      const dialog = await w.openSettingsDialog(soar.page, w.SETTINGS_HEADER);
      await soar.shot('08-settings', { target: dialog });
      await w.closeSettingsDialog(soar.page, w.SETTINGS_HEADER);
      await soar.ui.dashboards.gotoDashboards();
    },
  },
});
