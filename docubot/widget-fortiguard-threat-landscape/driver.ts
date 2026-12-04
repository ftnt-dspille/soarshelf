// Widget-specific UI for the FortiGuard Threat Landscape (Enhanced) pictures (fortiGuardThreatLandscapeEnhanced): the
// widget's own markup (classes and data-testid values from view.html) and the arrival proofs each picture waits on.
// Generic dashboard moves (select a dashboard, edit mode, the tile's pencil) live in the kit's fsr-ui library; this file
// is the one place the widget's markup is named.
import type { Locator, Page } from '@playwright/test';

/** The tile that carries the widget (found by its content: the view has no title of its own). */
export const TILE = '.widget-placement:has(.threat-landscape-view-container)';

export function widget(page: Page): Locator {
  return page.locator(TILE).first().locator('.threat-landscape-view-container').first();
}

/** Give the page enough height to draw the whole widget (the kill chain, the lists and the outbreaks are long). */
export async function frame(page: Page, h = 2600): Promise<void> {
  const vp = page.viewportSize() ?? { width: 1500, height: 900 };
  if (vp.height < h) await page.setViewportSize({ width: vp.width, height: h });
  await widget(page).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** The cards, the kill chain, the threat lists and the country list are drawn (no section still loading): the arrival proof. */
export async function waitForFeed(page: Page): Promise<void> {
  const root = widget(page);
  await root.locator('[data-testid="tlv-card-count"]').first().waitFor({ state: 'visible', timeout: 120_000 });
  await root.locator('[data-testid="tlv-kc-phase"]').first().waitFor({ state: 'visible', timeout: 120_000 });
  await root.locator('[data-testid="tlv-threat-row"]').first().waitFor({ state: 'visible', timeout: 120_000 });
  await root.locator('[data-testid="tlv-country-row"]').first().waitFor({ state: 'visible', timeout: 120_000 });
  await page.waitForFunction(() => {
    const busy = document.querySelector('.threat-landscape-view-container cs-spinner.state-wait:not(.ng-hide)');
    return !busy;
  }, undefined, { timeout: 120_000 }).catch(() => undefined);
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

export function filterBar(page: Page): Locator {
  return widget(page).locator('.threat-landscape-view-filter-bar').first();
}

/** The headline row: the section title and the four activity cards (the first card is the total). */
export function headline(page: Page): Locator {
  return widget(page).locator('.threat-landscape-row-container').first();
}

export function cards(page: Page): Locator {
  return widget(page).locator('.threat-landscape-cards').first();
}

/** The kill chain panel: the panel that holds the phase rows. */
export function killChain(page: Page): Locator {
  return widget(page).locator('.tlv-panel:has([data-testid="tlv-kc-phase"])').first();
}

/** The top exploits and top malware columns. */
export function topThreats(page: Page): Locator {
  return widget(page).locator('.tlv-panel:has(.tlv-threat-cols)').first();
}

export function countries(page: Page): Locator {
  return widget(page).locator('.tlv-panel:has([data-testid="tlv-country-row"])').first();
}

export function industries(page: Page): Locator {
  return widget(page).locator('.tlv-panel:has([data-testid="tlv-industry-row"])').first();
}

export function outbreaks(page: Page): Locator {
  return widget(page).locator('[data-testid="tlv-outbreaks"]').first();
}

/** Choose a window in the filter bar's date picker, then Apply Filter; wait for the cards and the threat lists to reload.
 *  (A country filter is not used: the feed answers the kill chain with "Could not be loaded" for a country.) */
export async function applyFilter(page: Page, range: string): Promise<void> {
  const bar = filterBar(page);
  await bar.locator('select').first().selectOption({ label: range });
  await bar.locator('button[ng-click="applyFilters()"]').first().click();
  await widget(page).locator('[data-testid="tlv-card-count"]').first().waitFor({ state: 'visible', timeout: 120_000 });
  await widget(page).locator('[data-testid="tlv-threat-row"]').first().waitFor({ state: 'visible', timeout: 120_000 });
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** Open a top threat's drill-down (the first exploit row): the drawer loads its encyclopedia entry. */
export async function openThreat(page: Page): Promise<Locator> {
  await topThreats(page).locator('[data-testid="tlv-threat-row"]').first().click();
  const drawer = widget(page).locator('[data-testid="tlv-drawer"]').first();
  await drawer.locator('[data-testid="tlv-drawer-title"]').first().waitFor({ state: 'visible', timeout: 30_000 });
  await drawer.locator('[data-testid="tlv-drawer-link"]').first().waitFor({ state: 'visible', timeout: 60_000 });
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
  return drawer;
}

export async function closeThreat(page: Page): Promise<void> {
  await widget(page).locator('[data-testid="tlv-drawer"] .close').first().click();
  await widget(page).locator('[data-testid="tlv-drawer"]').first().waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => undefined);
}

/** The widget's own settings dialog from dashboard edit mode (the tile's pencil "Edit Widget"), found by its Save button. */
export async function openSettingsDialog(page: Page): Promise<Locator> {
  const pencil = page.locator('button[id^="edit-widget-"][title="Edit Widget"]').first();
  await pencil.waitFor({ state: 'attached', timeout: 30_000 });
  await pencil.evaluate((el: HTMLElement) => el.click());   // a raw click: the tile toolbar sits under the dashboard chrome
  const dialog = page.locator('.modal-content').filter({ has: page.locator('#edit-widget-save') }).last();
  await dialog.waitFor({ state: 'visible', timeout: 30_000 });
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
  return dialog;
}

export async function closeSettingsDialog(page: Page): Promise<void> {
  await page.locator('#edit-widget-cancel').first().click();
  await page.locator('#edit-widget-save').first().waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => undefined);
}
