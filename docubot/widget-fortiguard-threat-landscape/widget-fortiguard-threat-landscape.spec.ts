// FEATURE PICTURES for the FortiGuard Threat Landscape (Enhanced) widget (soarshelf
// content/widgets/fortiguard-threat-landscape, v2.0.1), one step per feature, the settings dialog last:
//   01-overview        the whole widget: filters, the headline activity cards, kill chain, top threats, countries,
//                      industries and the latest outbreak alerts
//   02-filter-applied  a 14-day window chosen in the filter bar, then applied (the cards and lists reload for it)
//   03-activity-cards  the headline: total malicious activity and the IPS, malware, botnet and endpoint cards with trend
//   04-kill-chain      the kill chain stages, with the IPS and AV signal per category
//   05-top-threats     the top exploits and the top malware, ranked with their event counts
//   06-countries-industries  the top targeted countries and industries
//   07-outbreaks       the latest FortiGuard outbreak alerts
//   08-threat-drawer   a top exploit opened: its drill-down drawer (risk, summary, recommended action, CVEs)
//   09-settings        the widget's own settings dialog (dashboard edit mode, the tile's pencil "Edit Widget")
// soarshelf packages all nine (its cap is 12), in name order: the pictures read as one tour.
//
// The feed is the box's live FortiGuard threat-intelligence feed (demo mode off). Run (from soarshelf, through the
// Makefile; never `docubot run`):
//   make widget-pictures W=fortiguard-threat-landscape ENV=/path/to/.env.box [ONLY=ftl01-03-activity-cards]
import { randomUUID } from 'node:crypto';
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const WIDGET_TYPE = 'fortiGuardThreatLandscapeEnhanced-2.0.1';  // the package this spec was written for (name-version)
const TITLE = 'FortiGuard Threat Landscape (Enhanced)';
const DASHBOARD = 'docubot widget capture fortiguard-threat-landscape';

// Content policy for a PUBLIC repo: redaction is on. Threat names and countries are the feed's content; every IPv4
// address and e-mail is masked; dates stay (the feed's as-of stamp is UI content).
const IPV4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[threat-landscape ${new Date().toISOString().slice(11, 19)}] ${m}`);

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
          columns: [{ style: 'col-lg-12', widgets: [{ type: WIDGET_TYPE, config: { wid: randomUUID(), title: TITLE, time_windows: 7, demoMode: false } }] }],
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
  await w.waitForFeed(soar.page);
}

export default chapter('widget-fortiguard-threat-landscape', {  // pictures stage under .docubot/staging/widgets/fortiguard-threat-landscape
  devices: ['soar'],
  scratch: ['dashboard'],
  policy,
  stepTimeoutMs: 300_000,
  steps: {
    'ftl01-01-overview': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('01-overview', { target: w.widget(soar.page) });
    },

    'ftl01-02-filter-applied': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await w.applyFilter(soar.page, 'Last 14 Days');
      await w.frame(soar.page);
      await soar.shot('02-filter-applied', { crop: [w.filterBar(soar.page), w.cards(soar.page)], cropPadding: 8 });
    },

    'ftl01-03-activity-cards': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('03-activity-cards', { target: w.headline(soar.page) });
    },

    'ftl01-04-kill-chain': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('04-kill-chain', { target: w.killChain(soar.page) });
    },

    'ftl01-05-top-threats': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('05-top-threats', { target: w.topThreats(soar.page) });
    },

    'ftl01-06-countries-industries': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('06-countries-industries', { crop: [w.countries(soar.page), w.industries(soar.page)], cropPadding: 8 });
    },

    'ftl01-07-outbreaks': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.shot('07-outbreaks', { crop: [w.outbreaks(soar.page)], cropPadding: 32 });
    },

    'ftl01-08-threat-drawer': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      const drawer = await w.openThreat(soar.page);
      await soar.shot('08-threat-drawer', { crop: [drawer.locator('.tlv-drawer-head').first(), drawer.locator('[data-testid="tlv-drawer-link"]').first()], cropPadding: 16 });
      await w.closeThreat(soar.page);
    },

    'ftl01-09-settings': async (ctx) => {
      const soar = await open(ctx);
      await openWidget(ctx, soar);
      await soar.ui.dashboards.enterEditMode();
      const dialog = await w.openSettingsDialog(soar.page);
      await soar.shot('09-settings', { target: dialog });
      await w.closeSettingsDialog(soar.page);
      await soar.ui.dashboards.gotoDashboards();   // discards the edit session; nothing was saved
    },
  },
});
