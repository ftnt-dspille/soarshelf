// Widget-specific UI for the C3 chart widget (c3ChartsV2) pictures: its tiles on the scratch dashboard, the arrival
// proof each picture waits on (the chart's SVG drawn), and its own controls (data-testid values from view/edit.html).
// Generic dashboard moves (select a dashboard, edit mode, a tile's settings dialog) live in the kit's fsr-ui library.
import type { Locator, Page } from '@playwright/test';

export const SETTINGS_HEADER = 'Edit Chart';

/** A dashboard tile by its title. */
export function tile(page: Page, title: string): Locator {
  return page.locator('.widget-wrapper-element').filter({ has: page.locator('h5', { hasText: title }) }).first();
}

/** Wait until a tile has drawn its chart (an SVG with marks inside it, not the loading spinner). */
export async function waitForChart(page: Page, title: string): Promise<void> {
  const t = tile(page, title);
  await t.waitFor({ state: 'visible', timeout: 60_000 });
  // marks outside <defs> (a clipPath rect is never visible)
  await t.locator('svg > g path, svg > g rect, svg > g circle').first().waitFor({ state: 'visible', timeout: 60_000 });
}

/** A wide viewport and layout settled: two animation frames after the resize, then the chart transitions finish. */
export async function frame(page: Page, width = 1500, height = 1300): Promise<void> {
  await page.setViewportSize({ width, height });
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
  await page.waitForFunction(() => !document.querySelector('.c3 .c3-chart-arcs path[style*="opacity: 0"]'), null, { timeout: 10_000 }).catch(() => undefined);
}

/** Bring a tile to the top of the view. */
export async function scrollTo(page: Page, title: string): Promise<void> {
  await tile(page, title).evaluate((el) => el.scrollIntoView({ block: 'start' }));
}

/** Press the tile's chart-type switch for one type and wait until that button is the active one. */
export async function switchType(page: Page, title: string, type: string): Promise<void> {
  const btn = tile(page, title).locator('[data-testid="c3-type-switch"]').filter({ hasText: new RegExp(`^\\s*${type}\\s*$`) }).first();
  await btn.click();
  await tile(page, title).locator('[data-testid="c3-type-switch"].active').filter({ hasText: new RegExp(`^\\s*${type}\\s*$`) }).waitFor({ timeout: 15_000 });
  await waitForChart(page, title);
}

/** The settings dialog (the widget's own edit form). */
export function dialog(page: Page): Locator {
  return page.locator('.modal-content').filter({ hasText: SETTINGS_HEADER }).last();
}
