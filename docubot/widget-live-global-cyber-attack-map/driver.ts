// Widget-specific UI for the FortiGuard Threat Map (Enhanced) pictures (fortiGuardThreatMapEnhanced): the widget's own
// markup (classes from view.html) and the arrival proofs each picture waits on. Generic dashboard moves (select a
// dashboard, edit mode, the tile's settings dialog) live in the kit's fsr-ui library; this file is the one place the
// widget's markup is named.
import type { Locator, Page } from '@playwright/test';

/** The tile that carries the widget (the view has no title of its own: the tile is found by its content). */
export const TILE = '.widget-placement:has(.threat-dashboard-container)';

/** The widget root: every picture of the widget is taken of this element (or a band inside it). */
export function widget(page: Page): Locator {
  return page.locator(TILE).first().locator('.threat-dashboard-container').first();
}

/** Give the page enough height to draw the whole widget: the viewport is only as tall as the browser window, so a taller
 *  widget is cut at its bottom edge. Brings the widget's top into view and lets layout settle. */
export async function frame(page: Page, h = 1500): Promise<void> {
  const vp = page.viewportSize() ?? { width: 1500, height: 900 };
  if (vp.height < h) await page.setViewportSize({ width: vp.width, height: h });
  await widget(page).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** The map is drawn (its svg paths) and the attack log has rows: the arrival proof for every picture. */
export async function waitForMap(page: Page): Promise<void> {
  await widget(page).locator('threat-map svg path').first().waitFor({ state: 'visible', timeout: 90_000 });
  await widget(page).locator('.attack-row').first().waitFor({ state: 'visible', timeout: 90_000 });
}

/** The map area (the globe or flat map, its legend included): a bounded band of the widget. */
export function mapArea(page: Page): Locator {
  return widget(page).locator('.map-viewport').first();
}

/** The attack log under the map: the bounded table of attacks. */
export function attackLog(page: Page): Locator {
  return widget(page).locator('.attack-log-container').first();
}

/** Switch the projection: '2d' (flat) or '3d' (globe). */
export async function setProjection(page: Page, mode: '2d' | '3d'): Promise<void> {
  await widget(page).locator('.map-controls button', { hasText: new RegExp(`^${mode}$`, 'i') }).click();
  await widget(page).locator('threat-map svg path').first().waitFor({ state: 'visible', timeout: 30_000 });
}

/** Turn the heat layer on or off (the Heat Map button is primary while the layer is on). */
export async function setHeat(page: Page, on: boolean): Promise<void> {
  const btn = widget(page).locator('.map-controls button', { hasText: 'Heat Map' }).first();
  const isOn = /btn-primary/.test((await btn.getAttribute('class')) ?? '');
  if (isOn !== on) await btn.click();
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** Choose another outbreak in the picker (a native select): the map and the log reload for it. */
export async function pickOutbreak(page: Page, index: number): Promise<string> {
  const sel = widget(page).locator('#selectOutbreak').first();
  await sel.selectOption({ index });
  await waitForMap(page);
  return (await sel.locator('option:checked').textContent())?.trim() ?? '';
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
