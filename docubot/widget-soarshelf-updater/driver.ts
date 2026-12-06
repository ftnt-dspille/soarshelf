// Widget-specific UI for the Soarshelf Updates pictures: the updater table and the connector row. data-testid values
// come from the widget's view.html. Generic dashboard moves (select a dashboard, a tile) live in the kit's fsr-ui library.
import type { Locator, Page } from '@playwright/test';

export function root(page: Page): Locator {
  return page.locator('[data-testid="soarshelf-updater-root"]').first();
}
export function rows(page: Page): Locator {
  return root(page).locator('[data-testid="su-row"]');
}

/** The table is drawn: at least one catalog row with a status. The arrival proof for every picture. */
export async function waitForRows(page: Page): Promise<void> {
  await root(page).waitFor({ state: 'visible', timeout: 90_000 });
  await rows(page).first().waitFor({ state: 'visible', timeout: 90_000 });
  await root(page).locator('[data-testid="su-status"]').first().waitFor({ state: 'visible', timeout: 30_000 });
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

/** The table of rows: the picture of a connector shows the whole table with its link-only row in view. */
export function table(page: Page): Locator {
  return root(page).locator('[data-testid="su-table"]').first();
}

/** A connector row (its catalog title names the FortiFlex connector): the link-only update path. */
export function connectorRow(page: Page): Locator {
  return rows(page).filter({ hasText: /FortiFlex/i }).first();
}
