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
/** The detail drawer that opens from a row (release notes, pictures, dependencies, the action). */
export function drawer(page: Page): Locator {
  return root(page).locator('[data-testid="su-drawer"]').first();
}
/** The toolbar (search, type and status chips, view switch) above the table or cards. */
export function toolbar(page: Page): Locator {
  return root(page).locator('.su-toolbar').first();
}
/** Open a row's detail drawer by its title, and wait for it. */
export async function openDrawer(page: Page, title: RegExp): Promise<Locator> {
  await rowFor(page, title).click();
  const panel = drawer(page);
  await panel.waitFor({ state: 'visible', timeout: 30_000 });
  // The panel slides in and its content loads: wait for its release notes, then bring it into view.
  await panel.locator('[data-testid="su-drawer-title"]').waitFor({ state: 'visible', timeout: 30_000 });
  await page.waitForTimeout(1200);
  await root(page).evaluate((el: Element) => el.scrollIntoView({ block: 'start' }));
  await panel.evaluate((el: Element) => { el.scrollTop = 0; el.scrollIntoView({ block: 'start' }); });
  await settle(page);
  return panel;
}
/** Progress lines the drawer or the row show while an action runs. */
export async function waitProgress(scope: Locator, done: RegExp, timeout = 300_000): Promise<void> {
  await scope.locator('[data-testid="su-progress"]').filter({ hasText: done }).first().waitFor({ state: 'visible', timeout });
}

/** The table is drawn with a status badge: the arrival proof for every picture. */
export async function waitForRows(page: Page): Promise<void> {
  await root(page).waitFor({ state: 'visible', timeout: 90_000 });
  await rows(page).first().waitFor({ state: 'visible', timeout: 90_000 });
  await root(page).locator('[data-testid="su-status"]').first().waitFor({ state: 'visible', timeout: 30_000 });
  await root(page).locator('[data-testid="su-kpis"]').first().waitFor({ state: 'visible', timeout: 30_000 });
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

/** The install control on a row (table or card): one click asks for confirmation on that row. */
export function rowAction(page: Page, title: RegExp): Locator {
  return rowFor(page, title).getByTestId('su-row-action');
}
/** The confirmation line that a row shows after its Install or Update is clicked. */
export function rowConfirm(page: Page): Locator {
  return root(page).locator('[data-testid="su-row-confirm"]').first();
}
/** The inline progress line under a row while its install runs, and the next-step link once it has succeeded. */
export function rowProgress(page: Page): Locator {
  return root(page).locator('[data-testid="su-row-progress"]').first();
}
export function rowNext(page: Page): Locator {
  return rowProgress(page).locator('[data-testid="su-row-next"]');
}
