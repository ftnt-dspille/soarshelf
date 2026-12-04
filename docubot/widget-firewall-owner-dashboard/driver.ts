// Widget-specific UI for the Firewall Owner Dashboard (firewallOwnerDashboard) pictures: the widget's own markup
// (classes and ng-model names from view.html) and the arrival proofs each picture waits on. Generic dashboard moves
// live in the kit's fsr-ui library; this file names the widget's markup only.
import type { Locator, Page } from '@playwright/test';

/** The tile that carries the widget (found by its content: the header names the dashboard). */
export const TILE = '.widget-placement:has(.firewall-owner-dashboard)';

export function widget(page: Page): Locator {
  return page.locator(TILE).first().locator('.firewall-owner-dashboard').first();
}

/** Give the page enough height to draw the whole dashboard (the cards and the policy table run long). */
export async function frame(page: Page, h = 1700): Promise<void> {
  const vp = page.viewportSize() ?? { width: 1500, height: 900 };
  if (vp.height < h) await page.setViewportSize({ width: vp.width, height: h });
  await widget(page).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** The device cards and the selected device's policies are drawn: the arrival proof for every picture. */
export async function waitForDevices(page: Page): Promise<void> {
  await widget(page).locator('.firewall-card').first().waitFor({ state: 'visible', timeout: 90_000 });
  await widget(page).locator('.policy-table tbody tr').first().waitFor({ state: 'visible', timeout: 90_000 });
}

/** The announcements section (its cards), a bounded band of the widget's top. */
export function announcements(page: Page): Locator {
  return widget(page).locator('.announcements-section').first();
}

/** The device cards column (the left column: every device card). */
export function deviceCards(page: Page): Locator {
  return widget(page).locator('.firewall-cards-section').first();
}

/** The selected device's detail panel (its header, the serial and management address, the tabs and the policy table). */
export function detail(page: Page): Locator {
  return widget(page).locator('.firewall-details-section').first();
}

/** The at-a-glance sidebar (uptime, last sync, CPU, memory). */
export function atAGlance(page: Page): Locator {
  return widget(page).locator('.card-title', { hasText: 'At-a-glance' }).locator('xpath=ancestor::div[contains(@class,"details-card") or contains(@class,"card")][1]');
}

/** Choose the ADOM filter (the ADOM options come from the devices: "All" first). */
export async function chooseAdom(page: Page, label: string): Promise<void> {
  const sel = widget(page).locator('select[data-ng-model="filters.adom"]').first();
  await sel.selectOption({ label });
  await waitForDevices(page);
}

/** Select a device card by its name (the detail panel follows). */
export async function selectDevice(page: Page, name: string): Promise<void> {
  await widget(page).locator('.firewall-card', { hasText: name }).first().click();
  await widget(page).locator('.details-card .fw-name', { hasText: name }).first().waitFor({ state: 'visible', timeout: 30_000 });
}

/** The settings dialog header (the view's own title for it). */
export const SETTINGS_HEADER = 'Edit Firewall Owner Dashboard';

/** Open the widget's own settings dialog from edit mode: the tile's pencil ("Edit Widget"), then the dialog. */
export async function openSettingsDialog(page: Page, header: string): Promise<Locator> {
  const pencil = page.locator('button[id^="edit-widget-"][title="Edit Widget"]').first();   // one widget per scratch dashboard
  await pencil.waitFor({ state: 'attached', timeout: 30_000 });
  await pencil.evaluate((el: HTMLElement) => el.click());
  const dialog = page.locator('.modal-content').filter({ hasText: header }).last();
  await dialog.waitFor({ state: 'visible', timeout: 30_000 });
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
  return dialog;
}

/** Close the settings dialog without saving. */
export async function closeSettingsDialog(page: Page, header: string): Promise<void> {
  await page.keyboard.press('Escape');
  const dialog = page.locator('.modal-content').filter({ hasText: header }).last();
  const hidden = await dialog.waitFor({ state: 'hidden', timeout: 5_000 }).then(() => true).catch(() => false);
  if (!hidden) {
    await dialog.locator('button', { hasText: /^Cancel$/ }).first().click();
    await dialog.waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => undefined);
  }
}
