// Widget-specific UI for the Multi-Module Count pictures (multiModuleCount): the widget's own markup (data-testid values
// from view.html and edit.html) and the arrival proofs each picture waits on. Generic dashboard moves (select a
// dashboard, edit mode) live in the kit's fsr-ui library; this file is the one place the widget's markup is named.
import type { Locator, Page } from '@playwright/test';

/** The tile that carries the widget (the view has no title of its own: the tile is found by its content). */
export const TILE = '.widget-placement:has([data-testid="multi-module-count-root"])';

/** The widget root: every picture is taken of this element (or of the settings dialog). */
export function widget(page: Page): Locator {
  return page.locator(TILE).first().locator('[data-testid="multi-module-count-root"]').first();
}

/** The count is drawn: the total shows a number and every configured module has its row, none still counting. */
export async function waitForCount(page: Page, rows: number): Promise<void> {
  const root = widget(page);
  await root.locator('[data-testid="multi-module-count-total"]').first().waitFor({ state: 'visible', timeout: 90_000 });
  await root.locator('[data-testid="multi-module-count-row"]').nth(rows - 1).waitFor({ state: 'visible', timeout: 90_000 });
  await page.waitForFunction((n) => {
    const r = document.querySelectorAll('[data-testid="multi-module-count-row"]');
    const busy = document.querySelector('[data-testid="multi-module-count-loading"], [data-testid="multi-module-count-updating"]');
    return r.length >= n && !busy;
  }, rows, { timeout: 90_000 });
}

/** Open the widget's settings dialog from dashboard edit mode: the tile's pencil ("Edit Widget"), then the dialog whose
 *  form is the widget's own (its Save button is #widget-edit-save, its form carries the widget's testid). */
export async function openSettingsDialog(page: Page): Promise<Locator> {
  const pencil = page.locator('button[id^="edit-widget-"][title="Edit Widget"]').first();   // one widget per scratch dashboard
  await pencil.waitFor({ state: 'attached', timeout: 30_000 });
  await pencil.evaluate((el: HTMLElement) => el.click());   // a raw click: the tile toolbar sits under the dashboard chrome
  const dialog = page.locator('.modal-content').filter({ has: page.locator('[data-testid="multi-module-count-cfg-form"]') }).last();
  await dialog.waitFor({ state: 'visible', timeout: 30_000 });
  // The module field loads its module list and each module's fields: wait until no loading hint is left.
  await page.waitForFunction(() => !document.querySelector('[data-testid="multi-module-count-cfg-modules-loading"], [data-testid="multi-module-count-cfg-fields-loading"]'), undefined, { timeout: 60_000 });
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
  return dialog;
}

/** Close the settings dialog without saving (its own Close button). */
export async function closeSettingsDialog(page: Page): Promise<void> {
  await page.locator('[data-testid="multi-module-count-cfg-cancel"]').first().click();
  await page.locator('[data-testid="multi-module-count-cfg-form"]').first().waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => undefined);
}
