// Widget-specific UI for the FortiGuard Threat Map (Demo, Enhanced) pictures (fortiGuardThreatMapDemoEnhanced): the
// widget's markup (the same view shape as the live map) and its arrival proofs. Generic dashboard moves live in the
// kit's fsr-ui library; this file names the widget's markup only.
import type { Locator, Page } from '@playwright/test';

/** The tile that carries the widget (found by its content: the view has no title of its own). */
export const TILE = '.widget-placement:has(.threat-dashboard-container)';

export function widget(page: Page): Locator {
  return page.locator(TILE).first().locator('.threat-dashboard-container').first();
}

/** Give the page enough height to draw the whole widget (see the live map's driver). */
export async function frame(page: Page, h = 1500): Promise<void> {
  const vp = page.viewportSize() ?? { width: 1500, height: 900 };
  if (vp.height < h) await page.setViewportSize({ width: vp.width, height: h });
  await widget(page).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** The demo map draws its arcs as soon as the simulated feed starts: the map paths and the log rows are the proof. */
export async function waitForMap(page: Page): Promise<void> {
  await widget(page).locator('threat-map-demo svg path, threat-map svg path').first().waitFor({ state: 'visible', timeout: 90_000 });
  await widget(page).locator('.attack-row').first().waitFor({ state: 'visible', timeout: 90_000 });
}

export function mapArea(page: Page): Locator {
  return widget(page).locator('.map-viewport').first();
}

export function attackLog(page: Page): Locator {
  return widget(page).locator('.attack-log-container').first();
}

export async function setProjection(page: Page, mode: '2d' | '3d'): Promise<void> {
  await widget(page).locator('.map-controls button', { hasText: new RegExp(`^${mode}$`, 'i') }).click();
  await widget(page).locator('threat-map-demo svg path, threat-map svg path').first().waitFor({ state: 'visible', timeout: 30_000 });
}

export async function setHeat(page: Page, on: boolean): Promise<void> {
  const btn = widget(page).locator('.map-controls button', { hasText: 'Heat Map' }).first();
  const isOn = /btn-primary/.test((await btn.getAttribute('class')) ?? '');
  if (isOn !== on) await btn.click();
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** Choose another outbreak in the picker (a native select): the feed reloads for it. */
export async function pickOutbreak(page: Page, index: number): Promise<void> {
  await widget(page).locator('#selectOutbreak').first().selectOption({ index });
  await waitForMap(page);
}

/** Open the widget's own settings dialog from edit mode: the tile's pencil ("Edit Widget"), then the dialog whose
 *  header is `header` (the view's own title for the dialog; this widget's dialog has no "Settings" word). */
export async function openSettingsDialog(page: Page, header: string): Promise<Locator> {
  const pencil = page.locator('button[id^="edit-widget-"][title="Edit Widget"]').first();   // one widget per scratch dashboard
  await pencil.waitFor({ state: 'attached', timeout: 30_000 });
  await pencil.evaluate((el: HTMLElement) => el.click());   // a raw click: the tile toolbar sits under the dashboard chrome
  const dialog = page.locator('.modal-content').filter({ hasText: header }).last();
  await dialog.waitFor({ state: 'visible', timeout: 30_000 });
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
  return dialog;
}

/** Close the settings dialog without saving (Escape; the dialog's own Cancel if Escape does not close it). */
export async function closeSettingsDialog(page: Page, header: string): Promise<void> {
  await page.keyboard.press('Escape');
  const dialog = page.locator('.modal-content').filter({ hasText: header }).last();
  const hidden = await dialog.waitFor({ state: 'hidden', timeout: 5_000 }).then(() => true).catch(() => false);
  if (!hidden) {
    await dialog.locator('button', { hasText: /^Cancel$/ }).first().click();
    await dialog.waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => undefined);
  }
}
