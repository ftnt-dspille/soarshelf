// Widget-specific UI for the FortiGuard Threat Analytics (Demo, Enhanced) pictures
// (fortiGuardThreatAnalyticsDemoEnhanced): the widget's own markup (classes from view.html) and the arrival proofs each
// picture waits on. Generic dashboard moves (select a dashboard, edit mode, the tile's settings dialog) live in the
// kit's fsr-ui library; this file is the one place the widget's markup is named.
import type { Locator, Page } from '@playwright/test';

/** The tile that carries the widget (found by its content: the view has no title of its own). */
export const TILE = '.widget-placement:has(.tad)';

export function widget(page: Page): Locator {
  return page.locator(TILE).first().locator('.tad').first();
}

/** Give the page enough height to draw the whole dashboard (the drawer and the cards are long). */
export async function frame(page: Page, h = 2000): Promise<void> {
  const vp = page.viewportSize() ?? { width: 1500, height: 900 };
  if (vp.height < h) await page.setViewportSize({ width: vp.width, height: h });
  await widget(page).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** The KPI tiles, the map and the cards are drawn: the arrival proof for every picture. */
export async function waitForData(page: Page): Promise<void> {
  await widget(page).locator('.tad-kpi-value').first().waitFor({ state: 'visible', timeout: 90_000 });
  await widget(page).locator('.tad-map-host svg path, .tad-map-host path').first().waitFor({ state: 'visible', timeout: 90_000 });
  await widget(page).locator('.tad-section .tad-row').first().waitFor({ state: 'visible', timeout: 90_000 });
}

export function filters(page: Page): Locator {
  return widget(page).locator('.tad-filters').first();
}

export function kpis(page: Page): Locator {
  return widget(page).locator('.tad-kpis').first();
}

export function mapPanel(page: Page): Locator {
  return widget(page).locator('.tad-map-panel').first();
}

/** The drawn map alone (the panel stretches to the card column's height, so it is mostly empty space). */
export function mapDrawing(page: Page): Locator {
  return widget(page).locator('.tad-map-host svg > g').first();
}

export function sections(page: Page): Locator {
  return widget(page).locator('.tad-sections').first();
}

export function drawer(page: Page): Locator {
  return widget(page).locator('.tad-drawer').first();
}

/** Choose a date window in the range picker (by its label). */
export async function chooseRange(page: Page, label: string): Promise<void> {
  await widget(page).locator('#tadDateRange').first().selectOption({ label });
  await waitForData(page);
}

/** Apply the filters the pickers hold (Apply Filter), then wait for the cards to reload. */
export async function applyFilters(page: Page): Promise<void> {
  await widget(page).locator('button', { hasText: 'Apply Filter' }).first().click();
  await waitForData(page);
}

/** Switch the map between the malware and the exploit view. */
export async function setMapView(page: Page, view: 'Malware' | 'Exploits'): Promise<void> {
  await widget(page).locator('.tad-toggle button', { hasText: view }).first().click();
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** Click a country in the map's top list: the cards filter to it (the chip shows the filter). */
export async function pickTopCountry(page: Page, index: number): Promise<void> {
  await widget(page).locator('.tad-map-top-item').nth(index).click();
  await waitForData(page);
}

/** Open the drill-down drawer of the first threat row (the Top Threats card of the malware section). */
export async function openThreat(page: Page, index = 0): Promise<void> {
  await widget(page).locator('.tad-section .tad-card').first().locator('.tad-row.tad-clickable').nth(index).click();
  await drawer(page).waitFor({ state: 'visible', timeout: 30_000 });
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** Close the drawer (its close control). */
export async function closeThreat(page: Page): Promise<void> {
  await drawer(page).locator('.close').first().click();
  await drawer(page).waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => undefined);
}

/** Choose a country in the Country picker (by its label). */
export async function pickCountry(page: Page, label: string): Promise<void> {
  await widget(page).locator('#tadCountry').first().selectOption({ label });
}

/** Open the widget's own settings dialog from edit mode: the tile's pencil ("Edit Widget"), then the dialog whose
 *  header is `header` (the view's own title for the dialog; this widget's dialog has no "Settings" word). */
export async function openSettingsDialog(page: Page, header: string): Promise<Locator> {
  const pencil = page.locator('button[id^="edit-widget-"][title="Edit Widget"]').first();   // one widget per scratch dashboard
  await pencil.waitFor({ state: 'attached', timeout: 30_000 });
  await pencil.evaluate((el: HTMLElement) => el.click());   // a raw click: the tile toolbar sits under the dashboard chrome
  // The dialog is found by its own Save button (#edit-widget-save): its header is a translated string.
  const dialog = page.locator('.modal-content').filter({ has: page.locator('#edit-widget-save') }).last();
  await dialog.waitFor({ state: 'visible', timeout: 30_000 });
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
  return dialog;
}

/** Close the settings dialog without saving (Escape; the dialog's own Cancel if Escape does not close it). */
export async function closeSettingsDialog(page: Page, header: string): Promise<void> {
  await page.keyboard.press('Escape');
  // The dialog is found by its own Save button (#edit-widget-save): its header is a translated string.
  const dialog = page.locator('.modal-content').filter({ has: page.locator('#edit-widget-save') }).last();
  const hidden = await dialog.waitFor({ state: 'hidden', timeout: 5_000 }).then(() => true).catch(() => false);
  if (!hidden) {
    await dialog.locator('button', { hasText: /^Cancel$/ }).first().click();
    await dialog.waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => undefined);
  }
}
