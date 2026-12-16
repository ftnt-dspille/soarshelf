// FEATURE TOUR for the Agentic Assistant (soarshelf content/widgets/agentic-assistant, agenticAssistant 1.4.7), one picture
// per feature. The assistant lives in the playbook designer's drawer. Every answer is a real model reply on the box. Only
// read-only prompts are sent; the one change offer is declined, so nothing is staged on the canvas and nothing is saved.
//
//   01-drawer    (aa01-01)  the drawer open over an open playbook, with a fresh chat
//   02-answer    (aa01-02)  a read-only question answered in the chat
//   03-yaml      (aa01-03)  the PLAYBOOK YAML pane beside the chat
//   04-offer     (aa01-04)  a change offer with its Apply and Decline buttons (declined, not applied)
//   05-settings  (aa01-05)  the widget's settings dialog
//
// Run (from soarshelf, through the Makefile; never `docubot run`):
//   make widget-pictures W=agentic-assistant ENV=/path/to/.env.box [ONLY=aa01-02-answer]
import { chapter, type ContentPolicy, type StepCtx } from 'docubot';
import { fortisoar, type FortisoarSession } from 'docubot/products/fortisoar';
import type { FsrList, pyfsr } from 'docubot/products/fortisoar';
import * as w from './driver';

const IPV4 = /\b(?!(?:192\.0\.2|198\.51\.100|203\.0\.113)\.)\d{1,3}(?:\.\d{1,3}){3}\b/;
const policy: ContentPolicy = {
  name: 'soarshelf-widget',
  redact: true,
  scrubSkip: ['date-or-time'],
  maskText: [IPV4, /[\w.+-]+@[\w.-]+\.\w+/],
};

const log = (m: string): void => console.log(`[agentic-assistant ${new Date().toISOString().slice(11, 19)}] ${m}`);

/** Open the playbook's designer and the drawer, with a fresh chat. */
async function openDrawer(ctx: StepCtx): Promise<FortisoarSession> {
  const soar = await ctx.open(fortisoar, 'soar');
  const r = await soar.api<FsrList<pyfsr.Workflow>>('GET', `/api/3/workflows?name=${encodeURIComponent(w.PLAYBOOK)}`);
  const wf = (r['hydra:member'] || [])[0];
  if (!wf) throw new Error(`no playbook named "${w.PLAYBOOK}" on this box`);
  await soar.page.goto(`${new URL(soar.page.url()).origin}/playbooks/${wf.uuid}`, { waitUntil: 'domcontentloaded' });
  await soar.page.waitForSelector('#designer-container', { timeout: 40_000 });
  const box = w.prompt(soar.page);
  if (!(await box.isVisible())) await soar.page.locator('img[title="Agentic Assistant"]').first().click();
  await box.waitFor({ state: 'visible', timeout: 30_000 });
  const fresh = soar.page.getByRole('button', { name: 'New', exact: true });
  if (await fresh.count()) { await fresh.first().click(); await w.settle(soar.page); }
  log(`designer open on "${w.PLAYBOOK}"`);
  return soar;
}

export default chapter('widget-agentic-assistant', {
  devices: ['soar'],
  policy,
  stepTimeoutMs: 420_000,
  steps: {
    'aa01-01-drawer': async (ctx) => {
      const soar = await openDrawer(ctx);
      await soar.shot('01-drawer', { target: w.drawer(soar.page) });
    },

    'aa01-02-answer': async (ctx) => {
      const soar = await openDrawer(ctx);
      await w.ask(soar.page, 'What does this playbook do? Answer in two sentences.');
      await soar.shot('02-answer', { target: w.drawer(soar.page) });
    },

    'aa01-03-yaml': async (ctx) => {
      const soar = await openDrawer(ctx);
      await w.ask(soar.page, 'Show me this playbook as YAML.');
      const show = soar.page.getByRole('button', { name: 'Show YAML' });
      if (await show.count()) { await show.first().click(); await w.settle(soar.page); }
      await soar.page.getByRole('button', { name: 'Hide YAML' }).first().waitFor({ state: 'visible', timeout: 30_000 });
      await soar.shot('03-yaml', { target: w.drawer(soar.page) });
    },

    'aa01-04-offer': async (ctx) => {
      const soar = await openDrawer(ctx);
      await w.ask(soar.page, 'Add a note step at the start of this playbook.');
      const offer = soar.page.locator('[data-testid^="enhancement-offer-"]').first();
      await offer.waitFor({ state: 'visible', timeout: 120_000 });
      await soar.shot('04-offer', { target: w.drawer(soar.page) });
      // Decline: the offer changes nothing on the box. The canvas is left as it was.
      await soar.page.locator('[data-testid^="enhancement-offer-decline-"]').first().click();
      await w.settle(soar.page);
    },

    'aa01-05-settings': async (ctx) => {
      const soar = await openDrawer(ctx);
      await soar.page.locator('[data-testid="overflow-menu"]').first().click();
      await soar.page.locator('[data-testid="open-settings"]').first().click();
      const dlg = soar.page.locator('[data-testid="cfg-form"]').first();
      await dlg.waitFor({ state: 'visible', timeout: 15_000 });
      await w.settle(soar.page);
      await soar.shot('05-settings', { target: dlg });
      // Close without saving: Escape cancels the dialog; the widget's config is not written.
      await soar.page.keyboard.press('Escape');
      await dlg.waitFor({ state: 'hidden', timeout: 10_000 }).catch(() => undefined);
    },
  },
});
