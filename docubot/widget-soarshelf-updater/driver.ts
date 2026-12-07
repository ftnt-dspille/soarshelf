// Widget-specific UI for the Soarshelf Updates pictures: the updater table, its rows, status badges and action buttons,
// and the settings dialog. data-testid values come from the widget's view.html. Generic dashboard moves (select a
// dashboard, edit mode, a tile's settings dialog) live in the kit's fsr-ui library.
import type { Locator, Page } from '@playwright/test';

// The edit dialog's own heading (edit.html), which the widget settings modal shows.
export const SETTINGS_HEADER = 'Soarshelf Updates settings';

export function root(page: Page): Locator {
  return page.locator('[data-testid="soarshelf-updater-root"]').first();
}
export function table(page: Page): Locator {
  return root(page).locator('[data-testid="su-table"]').first();
}
export function rows(page: Page): Locator {
  return root(page).locator('[data-testid="su-row"]');
}
/** The row for one catalog item, by its title text. */
export function rowFor(page: Page, title: RegExp): Locator {
  return rows(page).filter({ hasText: title }).first();
}
/** Every connector row (the Type column reads "connector"). */
export function connectorRows(page: Page): Locator {
  return rows(page).filter({ has: page.locator('td').filter({ hasText: /^connector$/ }) });
}

/** The table is drawn with a status badge: the arrival proof for every picture. */
export async function waitForRows(page: Page): Promise<void> {
  await root(page).waitFor({ state: 'visible', timeout: 90_000 });
  await rows(page).first().waitFor({ state: 'visible', timeout: 90_000 });
  await root(page).locator('[data-testid="su-status"]').first().waitFor({ state: 'visible', timeout: 30_000 });
  await root(page).locator('[data-testid="su-summary"]').waitFor({ state: 'visible', timeout: 30_000 });
  await settle(page);
}

/** Two animation frames: the table is laid out. */
export async function settle(page: Page): Promise<void> {
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** A wide viewport with the widget brought to the top. */
export async function frame(page: Page, width = 1600, height = 1150): Promise<void> {
  await page.setViewportSize({ width, height });
  await root(page).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await settle(page);
}

export function dialog(page: Page): Locator {
  return page.locator('.modal-content').filter({ hasText: SETTINGS_HEADER }).last();
}
